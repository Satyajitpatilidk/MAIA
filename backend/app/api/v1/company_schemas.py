"""Validated HTTP contracts for Company Context, sources, documents and Reader review."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ContextCreate(StrictModel):
    name: str = Field(min_length=1, max_length=200)
    website: str | None = Field(default=None, max_length=1000)
    industry: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=10000)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Company name is required")
        return value


class ContextPatch(StrictModel):
    version: int = Field(gt=0)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    website: str | None = Field(default=None, max_length=1000)
    industry: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=10000)
    profile: dict[str, Any] | None = None

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str | None) -> str | None:
        if value is None:
            return value
        value = value.strip()
        if not value:
            raise ValueError("Company name cannot be blank")
        return value


class ContextDTO(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    owner_user_id: uuid.UUID
    name: str
    website: str | None
    industry: str | None
    description: str | None
    profile: dict[str, Any] | None
    version: int
    created_at: datetime
    updated_at: datetime


class OfferingWrite(StrictModel):
    offering_type: Literal["PRODUCT", "SERVICE"]
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=10000)
    attributes: dict[str, Any] = Field(default_factory=dict)
    expected_context_version: int = Field(gt=0)


class OfferingDTO(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    owner_user_id: uuid.UUID
    company_context_id: uuid.UUID
    offering_type: str
    name: str
    description: str | None
    attributes: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class AudienceWrite(StrictModel):
    name: str = Field(min_length=1, max_length=200)
    customer_type: str | None = Field(default=None, max_length=120)
    industry: str | None = Field(default=None, max_length=200)
    country: str | None = Field(default=None, max_length=100)
    state: str | None = Field(default=None, max_length=100)
    city: str | None = Field(default=None, max_length=100)
    needs: str | None = Field(default=None, max_length=10000)
    buying_factors: list[str] = Field(default_factory=list, max_length=30)
    target_roles: list[str] = Field(default_factory=list, max_length=30)
    expected_context_version: int = Field(gt=0)


class AudienceDTO(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    owner_user_id: uuid.UUID
    company_context_id: uuid.UUID
    name: str
    customer_type: str | None
    industry: str | None
    country: str | None
    state: str | None
    city: str | None
    needs: str | None
    buying_factors: list[str]
    target_roles: list[str]
    created_at: datetime
    updated_at: datetime


class LocationWrite(StrictModel):
    country: str = Field(min_length=1, max_length=100)
    state: str | None = Field(default=None, max_length=100)
    city: str | None = Field(default=None, max_length=100)
    notes: str | None = Field(default=None, max_length=5000)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    expected_context_version: int = Field(gt=0)


class LocationDTO(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    owner_user_id: uuid.UUID
    company_context_id: uuid.UUID
    country: str
    state: str | None
    city: str | None
    notes: str | None
    latitude: float | None
    longitude: float | None
    created_at: datetime
    updated_at: datetime


class MarketWrite(StrictModel):
    name: str = Field(min_length=1, max_length=200)
    country: str | None = Field(default=None, max_length=100)
    state: str | None = Field(default=None, max_length=100)
    city: str | None = Field(default=None, max_length=100)
    notes: str | None = Field(default=None, max_length=5000)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    expected_context_version: int = Field(gt=0)


class MarketDTO(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    owner_user_id: uuid.UUID
    company_context_id: uuid.UUID
    name: str
    country: str | None
    state: str | None
    city: str | None
    notes: str | None
    latitude: float | None
    longitude: float | None
    created_at: datetime
    updated_at: datetime


class WebsiteSourceCreate(StrictModel):
    source_url: str = Field(min_length=8, max_length=2000)
    expected_context_version: int = Field(gt=0)

    @field_validator("source_url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        from urllib.parse import urlsplit, urlunsplit
        value = value.strip()
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError("Use an HTTP or HTTPS website URL without embedded credentials")
        return urlunsplit((parsed.scheme.lower(), parsed.netloc.lower(), parsed.path or "/", parsed.query, ""))


class SourceCheckRequest(StrictModel):
    content_text: str | None = Field(default=None, max_length=200000)
    expected_context_version: int = Field(gt=0)


class SourceDTO(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    owner_user_id: uuid.UUID
    company_context_id: uuid.UUID
    source_url: str
    approval_user_id: uuid.UUID
    approved_at: datetime
    status: str
    last_checked_at: datetime | None
    created_at: datetime
    updated_at: datetime


class SourceCheckDTO(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    website_source_id: uuid.UUID
    status: str
    adapter_mode: str
    page_title: str | None
    error_code: str | None
    checked_at: datetime


class DocumentDTO(BaseModel):
    id: uuid.UUID
    file_asset_id: uuid.UUID
    company_context_id: uuid.UUID
    filename: str
    content_type: str | None
    size_bytes: int
    processing_status: str
    created_at: datetime
    download_url: str


class ReaderRunDTO(BaseModel):
    id: uuid.UUID
    source_kind: str
    source_reference: str
    provider_mode: str
    extraction_output: list[dict[str, Any]]
    status: str
    created_at: datetime
    suggestion_count: int


class SuggestionDTO(BaseModel):
    id: uuid.UUID
    reader_run_id: uuid.UUID
    source_reference: str
    target_kind: str
    target_id: uuid.UUID | None
    field_path: str
    proposed_value: Any
    captured_current_value: Any
    existing_value: Any
    evidence: str | None
    confidence: float | None
    status: str
    conflict: bool
    reviewer_user_id: uuid.UUID | None
    reviewed_at: datetime | None
    created_at: datetime


class SuggestionDecision(StrictModel):
    expected_context_version: int = Field(gt=0)
    decision: Literal["ACCEPT", "REJECT"]
    replace_existing: bool = False


class SuggestionDecisionItem(StrictModel):
    suggestion_id: uuid.UUID
    decision: Literal["ACCEPT", "REJECT"]
    replace_existing: bool = False


class BulkSuggestionRequest(StrictModel):
    expected_context_version: int = Field(gt=0)
    decisions: list[SuggestionDecisionItem] = Field(min_length=1, max_length=100)

    @field_validator("decisions")
    @classmethod
    def no_duplicates(cls, values: list[SuggestionDecisionItem]) -> list[SuggestionDecisionItem]:
        ids = [item.suggestion_id for item in values]
        if len(ids) != len(set(ids)):
            raise ValueError("Each suggestion may appear only once")
        return values


class RevisionRestoreRequest(StrictModel):
    source_revision: int = Field(gt=0)
    expected_context_version: int = Field(gt=0)


class PreferencePatch(StrictModel):
    active_company_context_id: uuid.UUID | None = None
