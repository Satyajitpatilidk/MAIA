"""Provider-neutral embedding validation and vector-store contracts.

No live embedding provider or production vector backend is selected here.
"""

from __future__ import annotations

import math
import uuid
from dataclasses import dataclass
from typing import Protocol, Sequence

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.revision13.base import utc_now
from app.db.revision13.models import (
    ResearchEmbedding,
    ResearchEvidence,
    ResearchIteration,
    ResearchJob,
)


class EmbeddingVector(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model_provider: str = Field(min_length=1, max_length=100)
    model_name: str = Field(min_length=1, max_length=160)
    model_version: str = Field(min_length=1, max_length=160)
    vector_dimensions: int = Field(gt=0, le=8192)
    vector: list[float] = Field(min_length=1, max_length=8192)

    @field_validator("vector", mode="before")
    @classmethod
    def validate_numeric_values(cls, value: object) -> object:
        if not isinstance(value, list) or any(
            isinstance(item, bool) or not isinstance(item, (int, float))
            for item in value
        ):
            raise ValueError("Embedding vector must be a list of numeric values.")
        if any(not math.isfinite(float(item)) for item in value):
            raise ValueError("Embedding vector values must be finite.")
        return value

    @model_validator(mode="after")
    def dimensions_match_vector(self) -> "EmbeddingVector":
        if self.vector_dimensions != len(self.vector):
            raise ValueError("Embedding vector length does not match vector_dimensions.")
        return self


class EmbeddingProvider(Protocol):
    provider_name: str
    model_name: str
    model_version: str

    def embed(self, text: str) -> Sequence[float]:
        """Return the provider's actual numeric vector for this source text."""
        ...


@dataclass(frozen=True)
class VectorMatch:
    embedding_id: uuid.UUID
    source_ref: str
    score: float


class VectorStore(Protocol):
    def upsert(self, embedding: ResearchEmbedding) -> None:
        """Persist a validated vector in the configured vector backend."""

    def search(
        self,
        *,
        owner_id: uuid.UUID,
        query_vector: Sequence[float],
        research_job_id: uuid.UUID | None = None,
        limit: int = 10,
    ) -> list[VectorMatch]:
        """Search vectors only within the requested owner's authorized scope."""
        ...


class EmbeddingManager:
    def create_for_evidence(
        self,
        db: Session,
        *,
        owner_id: uuid.UUID,
        research_job_id: uuid.UUID,
        iteration_id: uuid.UUID,
        evidence_id: uuid.UUID,
        provider: EmbeddingProvider,
        vector_store: VectorStore | None = None,
    ) -> ResearchEmbedding:
        job = db.scalar(
            select(ResearchJob).where(
                ResearchJob.id == research_job_id,
                ResearchJob.owner_user_id == owner_id,
            )
        )
        iteration = db.scalar(
            select(ResearchIteration).where(
                ResearchIteration.id == iteration_id,
                ResearchIteration.owner_user_id == owner_id,
                ResearchIteration.research_job_id == research_job_id,
            )
        )
        evidence = db.scalar(
            select(ResearchEvidence).where(
                ResearchEvidence.id == evidence_id,
                ResearchEvidence.owner_user_id == owner_id,
                ResearchEvidence.research_job_id == research_job_id,
                ResearchEvidence.iteration_id == iteration_id,
            )
        )
        if job is None or iteration is None or evidence is None:
            raise HTTPException(status_code=404, detail="Owned research evidence was not found.")
        if not evidence.relevant_excerpt:
            raise HTTPException(
                status_code=422,
                detail="Evidence without source text cannot be embedded.",
            )

        existing = db.scalar(
            select(ResearchEmbedding).where(
                ResearchEmbedding.owner_user_id == owner_id,
                ResearchEmbedding.research_job_id == research_job_id,
                ResearchEmbedding.iteration_id == iteration_id,
                ResearchEmbedding.evidence_id == evidence.id,
                ResearchEmbedding.model_provider == provider.provider_name,
                ResearchEmbedding.model_name == provider.model_name,
                ResearchEmbedding.model_version == provider.model_version,
                ResearchEmbedding.status == "READY",
            )
        )
        if existing is not None:
            if vector_store is not None:
                vector_store.upsert(existing)
            return existing

        vector = list(provider.embed(evidence.relevant_excerpt))
        payload = EmbeddingVector(
            model_provider=provider.provider_name,
            model_name=provider.model_name,
            model_version=provider.model_version,
            vector=vector,
            vector_dimensions=len(vector),
        )
        record = ResearchEmbedding(
            id=uuid.uuid4(),
            owner_user_id=owner_id,
            research_job_id=research_job_id,
            iteration_id=iteration_id,
            evidence_id=evidence.id,
            source_ref=evidence.source_ref,
            model_provider=payload.model_provider,
            model_name=payload.model_name,
            model_version=payload.model_version,
            vector_dimensions=payload.vector_dimensions,
            vector=payload.vector,
            content_hash=evidence.content_hash,
            status="READY",
            created_at=utc_now(),
        )
        db.add(record)
        db.flush()
        if vector_store is not None:
            vector_store.upsert(record)
        return record
