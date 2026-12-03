"""Validated contracts for MISA administration, profile and integration APIs."""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


NotificationCategory = Literal[
    "research_update",
    "approval_request",
    "research_failure",
    "discovery_update",
    "reader_suggestion",
    "integration_system_alert",
]


class DatabaseSchemaDTO(BaseModel):
    dialect: str
    database_name: str | None
    server_version: str | None
    migration_revisions: list[str] | None
    migration_table_visible: bool
    visible_required_tables: list[str]
    missing_or_not_visible_tables: list[str]


class ProfilePreferencesPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    theme: Literal["light", "dark", "system"] | None = None
    timezone: str | None = Field(default=None, max_length=100)
    date_format: Literal["YYYY-MM-DD", "MM/DD/YYYY", "DD/MM/YYYY"] | None = None
    time_format: Literal["12h", "24h"] | None = None
    default_landing_page: Literal["/company-contexts", "/research", "/chat", "/reports", "/competitors"] | None = None
    notification_preferences: dict[NotificationCategory, bool] | None = None

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str | None) -> str | None:
        if value is not None:
            try:
                ZoneInfo(value)
            except ZoneInfoNotFoundError as exc:
                raise ValueError("timezone must be a recognized IANA time zone") from exc
        return value


class ProfilePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    contact_email: EmailStr | None = None
    contact_phone: str | None = Field(default=None, max_length=40)
    preferences: ProfilePreferencesPatch | None = None


class PermissionOverrideRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    feature: str = Field(min_length=1, max_length=100, pattern=r"^[a-z][a-z0-9_.-]*$")
    action: str = Field(min_length=1, max_length=80, pattern=r"^[a-z][a-z0-9_.-]*$")
    is_enabled: bool


class ProviderConnectionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider_name: str = Field(min_length=2, max_length=100, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    display_name: str = Field(min_length=1, max_length=160)
    model_name: str = Field(min_length=1, max_length=160)
    base_url: str | None = Field(default=None, max_length=1000)


class ProviderConnectionUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str | None = Field(default=None, min_length=1, max_length=160)
    model_name: str | None = Field(default=None, min_length=1, max_length=160)
    base_url: str | None = Field(default=None, max_length=1000)


class IntegrationConnectionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    integration_type: str = Field(min_length=2, max_length=100, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    name: str = Field(min_length=1, max_length=160)
    config: dict[str, str | int | float | bool | None] = Field(default_factory=dict)
    automatic_fallback: bool = False

    @field_validator("config")
    @classmethod
    def reject_secrets_in_config(cls, value: dict[str, object]) -> dict[str, object]:
        forbidden = re.compile(r"(?:api[_-]?key|secret|token|password|credential)", re.IGNORECASE)
        if any(forbidden.search(key) for key in value):
            raise ValueError("Credentials must use the write-only credential endpoint")
        return value


class IntegrationConnectionUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=160)
    config: dict[str, str | int | float | bool | None] | None = None
    automatic_fallback: bool | None = None

    @field_validator("config")
    @classmethod
    def reject_secrets_in_config(cls, value: dict[str, object] | None) -> dict[str, object] | None:
        if value is None:
            return value
        forbidden = re.compile(r"(?:api[_-]?key|secret|token|password|credential)", re.IGNORECASE)
        if any(forbidden.search(key) for key in value):
            raise ValueError("Credentials must use the write-only credential endpoint")
        return value


class CredentialWriteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    secret: str = Field(min_length=1, max_length=8192)


class ConnectionEnabledRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_enabled: bool


class AgentConfigurationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    timeout_seconds: int = Field(ge=1, le=300)
    max_retries: int = Field(ge=0, le=5)


class AuditLogDTO(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    actor_user_id: uuid.UUID | None
    subject_owner_id: uuid.UUID | None
    action: str
    entity_type: str | None
    entity_id: uuid.UUID | None
    details: dict | None
    request_id: str | None
    created_at: datetime


class NotificationDTO(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    category: str
    title: str
    body: str | None
    related_entity_type: str | None
    related_entity_id: uuid.UUID | None
    created_at: datetime
    read_at: datetime | None
