"""Validated Pydantic schemas for Phase 3 Competitor Directory, Profile, Discovery, and Crawl URL Approvals."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


CompetitorStatus = Literal["candidate", "confirmed", "archived"]
ApprovalStatus = Literal["APPROVED", "PENDING", "REJECTED"]
ClassificationType = Literal["DIRECT", "INDIRECT", "POTENTIAL"]
GeographicTierType = Literal["LOCAL", "CITY", "STATE", "NATIONAL", "GLOBAL"]
OfferingType = Literal["PRODUCT", "SERVICE"]
DecisionType = Literal["APPROVED", "REJECTED"]


class StrictSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CompetitorCreate(StrictSchema):
    name: str = Field(min_length=1, max_length=240)
    website: str | None = Field(default=None, max_length=1000)
    description: str | None = Field(default=None, max_length=10000)
    status: CompetitorStatus = "candidate"
    company_context_id: uuid.UUID | None = None
    classification: ClassificationType | None = "POTENTIAL"
    geographic_tier: GeographicTierType | None = None
    location: dict[str, Any] | None = None
    industry: str | None = Field(default=None, max_length=200)
    product_service_overlap: list[str] = Field(default_factory=list, max_length=30)
    classification_reason: str | None = Field(default=None, max_length=5000)
    profile: dict[str, Any] = Field(default_factory=dict)

    @field_validator("name")
    @classmethod
    def trim_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Competitor name is required")
        return value


class CompetitorPatch(StrictSchema):
    name: str | None = Field(default=None, min_length=1, max_length=240)
    website: str | None = Field(default=None, max_length=1000)
    description: str | None = Field(default=None, max_length=10000)
    status: CompetitorStatus | None = None
    company_context_id: uuid.UUID | None = None
    classification: ClassificationType | None = None
    geographic_tier: GeographicTierType | None = None
    location: dict[str, Any] | None = None
    industry: str | None = Field(default=None, max_length=200)
    product_service_overlap: list[str] | None = Field(default=None, max_length=30)
    classification_reason: str | None = Field(default=None, max_length=5000)
    profile: dict[str, Any] | None = None

    @field_validator("name")
    @classmethod
    def trim_name(cls, value: str | None) -> str | None:
        if value is None:
            return value
        value = value.strip()
        if not value:
            raise ValueError("Competitor name is required")
        return value


class CompetitorOfferingWrite(StrictSchema):
    offering_type: OfferingType
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=5000)

    @field_validator("name")
    @classmethod
    def trim_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Offering name is required")
        return value


class PermittedSourcesPayload(StrictSchema):
    categories: list[Literal["websites", "instagram", "documents"]] = Field(default_factory=list)
    website_source_ids: list[str] = Field(default_factory=list)
    approved_urls: list[str] = Field(default_factory=list)
    instagram_handles: list[str] = Field(default_factory=list)
    document_ids: list[str] = Field(default_factory=list)


class DiscoverySessionCreate(StrictSchema):
    company_context_id: uuid.UUID | None = None
    seed_company_name: str | None = Field(default=None, min_length=1, max_length=240)
    seed_website: str | None = Field(default=None, max_length=1000)
    industry: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    geography: dict[str, Any] = Field(default_factory=dict)
    geographic_tiers: list[GeographicTierType] = Field(min_length=1)
    permitted_sources: PermittedSourcesPayload = Field(default_factory=PermittedSourcesPayload)
    selected_research_focus: list[str] = Field(default_factory=list, max_length=20)
    selected_target_competitor_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)
    # None preserves legacy company-wide discovery; [] means no product focus.
    selected_product_ids: list[uuid.UUID] | None = Field(default=None, max_length=100)
    result_limit: int = Field(default=5, ge=1, le=25)
    use_gemini: bool = False
    exa_query_template: str | None = Field(default=None, max_length=1200)
    gemini_prompt_template: str | None = Field(default=None, max_length=8000)
    run_immediately: bool = False


class DiscoveryRunRequest(StrictSchema):
    tiers: list[GeographicTierType] | None = None
    is_retry: bool = False


class FocusAreaDecisionRequest(StrictSchema):
    area: str = Field(min_length=1, max_length=200)
    decision: Literal["APPROVED", "REJECTED"]


class CandidateDecisionRequest(StrictSchema):
    decision: DecisionType
    note: str | None = Field(default=None, max_length=2000)


class BulkCandidateItem(StrictSchema):
    candidate_id: uuid.UUID
    decision: DecisionType
    note: str | None = Field(default=None, max_length=2000)


class BulkCandidateDecisionRequest(StrictSchema):
    decisions: list[BulkCandidateItem] = Field(min_length=1, max_length=200)


class SourceUrlApprovalCreate(StrictSchema):
    competitor_id: uuid.UUID
    discovery_candidate_id: uuid.UUID | None = None
    url: str = Field(min_length=1, max_length=2000)
    scope: Literal["COMPETITOR_CRAWL", "DISCOVERY_SOURCE"] = "COMPETITOR_CRAWL"
