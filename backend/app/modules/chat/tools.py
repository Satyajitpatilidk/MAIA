"""Strict, owner-authorized and bounded chat tools."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
from dataclasses import dataclass
from time import monotonic
from typing import Any, Callable
import uuid

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from app.db.revision13.models import (
    ChatConversation,
    CompanyContext,
    CompanyDocument,
    CompanyOffering,
    CompanyWebsiteSource,
    FileAsset,
)
from app.db.session import get_sessionmaker


class ToolFailure(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class StrictInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EmptyInput(StrictInput):
    pass


class ToolCitation(BaseModel):
    source_type: str
    source_id: uuid.UUID
    title: str = Field(max_length=500)
    source_url: str | None = Field(default=None, max_length=2000)


class CompanyContextOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: dict[str, Any]
    citations: list[ToolCitation] = Field(max_length=50)


@dataclass(frozen=True)
class ToolDefinition:
    name: str
    description: str
    input_schema: type[BaseModel]
    output_schema: type[BaseModel]
    timeout_seconds: int
    handler: Callable[[dict[str, Any], uuid.UUID, uuid.UUID], dict[str, Any]]


def _read_company_context(
    args: dict[str, Any],
    owner_user_id: uuid.UUID,
    context_id: uuid.UUID,
) -> dict[str, Any]:
    # Each tool gets its own short-lived session; no model-provided IDs become query authority.
    with get_sessionmaker()() as db:
        context = db.scalar(
            select(CompanyContext).where(
                CompanyContext.id == context_id,
                CompanyContext.owner_user_id == owner_user_id,
            )
        )
        if context is None:
            raise ToolFailure("TOOL_FORBIDDEN", "Selected Company Context is not available.")

        offerings = db.scalars(
            select(CompanyOffering)
            .where(
                CompanyOffering.owner_user_id == owner_user_id,
                CompanyOffering.company_context_id == context.id,
            )
            .order_by(CompanyOffering.name)
            .limit(50)
        ).all()
        websites = db.scalars(
            select(CompanyWebsiteSource)
            .where(
                CompanyWebsiteSource.owner_user_id == owner_user_id,
                CompanyWebsiteSource.company_context_id == context.id,
            )
            .order_by(CompanyWebsiteSource.created_at.desc())
            .limit(20)
        ).all()
        docs = db.execute(
            select(CompanyDocument, FileAsset)
            .join(FileAsset, FileAsset.id == CompanyDocument.file_asset_id)
            .where(
                CompanyDocument.owner_user_id == owner_user_id,
                CompanyDocument.company_context_id == context.id,
            )
            .order_by(CompanyDocument.created_at.desc())
            .limit(20)
        ).all()

        citations = [
            {
                "source_type": "COMPANY_CONTEXT",
                "source_id": context.id,
                "title": f"Company Context: {context.name}",
                "source_url": None,
            },
            *[
                {
                    "source_type": "COMPANY_WEBSITE",
                    "source_id": website.id,
                    "title": website.source_url,
                    "source_url": website.source_url,
                }
                for website in websites
            ],
            *[
                {
                    "source_type": "COMPANY_DOCUMENT",
                    "source_id": doc.id,
                    "title": asset.original_filename,
                    "source_url": None,
                }
                for doc, asset in docs
            ],
        ]
        return {
            "summary": {
                "name": context.name,
                "website": context.website,
                "industry": context.industry,
                "description": context.description,
                "profile": context.profile or {},
                "offerings": [
                    {
                        "offering_type": item.offering_type,
                        "name": item.name,
                        "description": item.description,
                    }
                    for item in offerings
                ],
            },
            "citations": citations,
        }


class ChatToolRegistry:
    """Only application-authored, read-only tools are executable."""

    def __init__(self, timeout_seconds: int = 3) -> None:
        self._tools = {
            "get_company_context": ToolDefinition(
                name="get_company_context",
                description="Read the Company Context selected when this conversation was created.",
                input_schema=EmptyInput,
                output_schema=CompanyContextOutput,
                timeout_seconds=timeout_seconds,
                handler=_read_company_context,
            )
        }

    def available(self, context_id: uuid.UUID | None) -> tuple[str, ...]:
        return ("get_company_context",) if context_id is not None else ()

    def execute(
        self,
        *,
        name: str,
        arguments: dict[str, Any],
        owner_user_id: uuid.UUID,
        context_id: uuid.UUID | None,
    ) -> tuple[dict[str, Any], int]:
        definition = self._tools.get(name)
        if definition is None:
            raise ToolFailure("TOOL_NOT_ALLOWED", "This tool is not registered.")
        if context_id is None:
            raise ToolFailure("TOOL_FORBIDDEN", "This tool requires a conversation-bound Company Context.")
        try:
            validated_input = definition.input_schema.model_validate(arguments).model_dump()
        except ValidationError as exc:
            raise ToolFailure("TOOL_INVALID_INPUT", "Tool arguments did not match the registered schema.") from exc

        executor = ThreadPoolExecutor(max_workers=1)
        started = monotonic()
        future = executor.submit(definition.handler, validated_input, owner_user_id, context_id)
        try:
            raw_output = future.result(timeout=definition.timeout_seconds)
            output = definition.output_schema.model_validate(raw_output).model_dump(mode="json")
            return output, int((monotonic() - started) * 1000)
        except FutureTimeoutError as exc:
            future.cancel()
            raise ToolFailure("TOOL_TIMEOUT", "The registered tool exceeded its execution limit.") from exc
        except ToolFailure:
            raise
        except SQLAlchemyError as exc:
            raise ToolFailure("TOOL_FAILED", "The registered tool could not complete its read.") from exc
        finally:
            executor.shutdown(wait=False, cancel_futures=True)


def verify_citation_access(
    *,
    owner_user_id: uuid.UUID,
    conversation: ChatConversation,
    citation_type: str,
    source_id: uuid.UUID,
) -> bool:
    with get_sessionmaker()() as db:
        if citation_type == "COMPANY_CONTEXT":
            return db.scalar(
                select(CompanyContext.id).where(
                    CompanyContext.id == source_id,
                    CompanyContext.owner_user_id == owner_user_id,
                    CompanyContext.id == conversation.company_context_id,
                )
            ) is not None
        if citation_type == "COMPANY_WEBSITE":
            return db.scalar(
                select(CompanyWebsiteSource.id).where(
                    CompanyWebsiteSource.id == source_id,
                    CompanyWebsiteSource.owner_user_id == owner_user_id,
                    CompanyWebsiteSource.company_context_id == conversation.company_context_id,
                )
            ) is not None
        if citation_type == "COMPANY_DOCUMENT":
            return db.scalar(
                select(CompanyDocument.id).where(
                    CompanyDocument.id == source_id,
                    CompanyDocument.owner_user_id == owner_user_id,
                    CompanyDocument.company_context_id == conversation.company_context_id,
                )
            ) is not None
    return False
