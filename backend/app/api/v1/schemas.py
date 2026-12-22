"""Request and response contracts for provisioned identity APIs."""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.identity.access import ADMIN_SCOPES


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    login_id: str = Field(min_length=3, max_length=160)
    password: str = Field(min_length=1, max_length=256)

    @field_validator("login_id")
    @classmethod
    def normalize_login(cls, value: str) -> str:
        return value.strip().casefold()


class AccountCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=1, max_length=120)
    login_id: str = Field(min_length=3, max_length=160)
    user_role: Literal["ADMIN", "USER"]
    hours: Literal[1, 6, 12, 24, 48] = 24

    @field_validator("username")
    @classmethod
    def clean_name(cls, v):
        if not v.strip() or not v.isprintable():
            raise ValueError("Enter a display name")
        return v.strip()

    @field_validator("login_id")
    @classmethod
    def validate_login_id(cls, value: str) -> str:
        normalized = value.strip().casefold()
        if not re.fullmatch(
            r"(?=.{3,160}$)[a-z0-9][a-z0-9._+-]*(?:@[a-z0-9-]+(?:[.][a-z0-9-]+)+)?", normalized
        ):
            raise ValueError("Enter a valid login ID or email address")
        return normalized


class PasswordResetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    hours: Literal[1, 6, 12, 24, 48] = 24
    reason: str = Field(min_length=1, max_length=500)
    generation: int = Field(ge=0)


class AccountStatusRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    is_active: bool
    revoke: bool = False
    reason: str = Field(min_length=1, max_length=500)


class AccountDTO(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    username: str
    user_role: str
    login_id: str
    is_active: int
    datecreated: datetime
    datedisabled: datetime | None
    datetimepc: datetime


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    user: AccountDTO


class AdminAccessGrantRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    grantee_user_id: uuid.UUID
    target_user_id: uuid.UUID
    resource_id: uuid.UUID | None = None
    scopes: list[str] = Field(min_length=1, max_length=20)
    reason: str = Field(min_length=1, max_length=500)
    expires_at: datetime | None = None

    @field_validator("scopes")
    @classmethod
    def validate_scopes(cls, values: list[str]) -> list[str]:
        normalized = sorted(set(value.strip().casefold() for value in values))
        invalid = sorted(set(normalized) - ADMIN_SCOPES)
        if invalid:
            raise ValueError("One or more access scopes are not supported")
        return normalized

    @field_validator("expires_at")
    @classmethod
    def validate_expiry(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            raise ValueError("expires_at must include a timezone")
        return value


class AdminAccessGrantDTO(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    grantee_user_id: uuid.UUID
    grantee_role: str
    target_user_id: uuid.UUID
    granted_by_user_id: uuid.UUID
    scopes: list[str]
    created_at: datetime
    expires_at: datetime | None
    revoked_at: datetime | None


class AccountStatusHistoryDTO(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    user_id: uuid.UUID
    previous_is_active: int
    new_is_active: int
    changed_by_user_id: uuid.UUID
    changed_at: datetime
    reason: str | None


class FeaturePermissionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    principal_role: Literal["ADMIN", "USER"]
    feature: str = Field(min_length=1, max_length=100, pattern=r"^[a-z][a-z0-9_.-]*$")
    action: str = Field(min_length=1, max_length=80, pattern=r"^[a-z][a-z0-9_.-]*$")
    is_enabled: bool


class FeaturePermissionDTO(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    principal_role: str
    feature: str
    action: str
    is_enabled: bool
    changed_by_user_id: uuid.UUID
    changed_at: datetime
