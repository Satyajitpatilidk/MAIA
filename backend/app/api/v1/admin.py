"""Owner-scoped profile, notifications, and authorized MISA administration APIs."""

from __future__ import annotations

import uuid
from datetime import datetime
from pathlib import Path
import re
from typing import Any
from urllib.parse import urlencode, urlsplit

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, RedirectResponse
from sqlalchemy import column, func, inspect, select, table, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.v1.admin_schemas import (
    AgentConfigurationRequest,
    AuditLogDTO,
    ConnectionEnabledRequest,
    CredentialWriteRequest,
    DatabaseSchemaDTO,
    IntegrationConnectionCreate,
    IntegrationConnectionUpdate,
    NotificationDTO,
    PermissionOverrideRequest,
    ProfilePatch,
    ProviderConnectionCreate,
    ProviderConnectionUpdate,
)
from app.api.v1.deps import (
    DEFAULT_ROLE_PERMISSIONS, catalog, DELEGATED, require_feature,
    CurrentUserAccount,
    has_feature_permission,
)
from app.core.config import Settings, get_settings
from app.core.context import render_metrics
from app.db.revision13.base import ALEMBIC_VERSION_TABLE, Revision13Base, utc_now
from app.db.revision13.models import (
    AuditEvent,
    ChatMessage,
    FileAsset,
    IntegrationConnection,
    IntegrationConnectionTest,
    Notification,
    ProviderConnection,
    ResearchAgentConfigurationVersion,
    ResearchJob,
    UserAccount,
    UserPermissionOverride,
    UserPreference,
    UserProfile,
)
from app.db.session import get_db
from app.modules.files.storage import get_file_storage, storage_root
from app.modules.integrations.instagram import (
    INTEGRATION_TYPE as INSTAGRAM_INTEGRATION_TYPE,
    InstagramIntegrationError,
    begin_facebook_login,
    complete_facebook_login,
    consume_oauth_state,
    fetch_instagram_snapshot,
)
from app.modules.identity.keyring import instagram_source, ready as keys_ready
from app.modules.identity.credentials import CredentialVaultError, encrypt_credential
from app.modules.research.registry import AgentRegistry

router = APIRouter(prefix="/api/v1", tags=["MISA administration"])
MAX_PROFILE_IMAGE_BYTES = 5 * 1024 * 1024
PROFILE_IMAGE_TYPES = {
    "image/jpeg": ("jpg", b"\xff\xd8\xff"),
    "image/png": ("png", b"\x89PNG\r\n\x1a\n"),
}


def _require_super_admin(actor: UserAccount) -> None:
    if actor.user_role != "SUPER_ADMIN":
        raise HTTPException(status_code=403, detail="Super Admin role required")


def _require_admin_read(db: Session, actor: UserAccount, feature: str) -> None:
    if actor.user_role == "SUPER_ADMIN":
        return
    if not has_feature_permission(db, actor, feature, "read"):
        raise HTTPException(status_code=403, detail="Administrative read permission required")


def _audit(
    db: Session,
    actor: UserAccount,
    action: str,
    entity_type: str,
    entity_id: uuid.UUID | int | None = None,
    *,
    subject_owner_id: uuid.UUID | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    db.add(
        AuditEvent(
            actor_user_id=actor.id,
            subject_owner_id=subject_owner_id,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            details=details,
            created_at=utc_now(),
        )
    )


def _profile_payload(
    account: UserAccount,
    profile: UserProfile | None,
    preference: UserPreference | None,
) -> dict[str, Any]:
    preferences = dict(preference.preferences or {}) if preference else {}
    return {
        "user_id": account.id,
        "display_name": account.username,
        "login_id": account.login_id,
        "user_role": account.user_role,
        "is_active": bool(account.is_active),
        "contact_email": profile.contact_email if profile else None,
        "contact_phone": profile.contact_phone if profile else None,
        "profile_picture_url": "/api/v1/me/profile/picture" if profile and profile.profile_picture_file_id else None,
        "preferences": {
            "theme": preferences.get("theme", "light"),
            "timezone": preferences.get("timezone", "UTC"),
            "date_format": preferences.get("date_format", "YYYY-MM-DD"),
            "time_format": preferences.get("time_format", "24h"),
            "default_landing_page": preferences.get("default_landing_page", "/company-contexts"),
            "notification_preferences": preferences.get("notification_preferences", {}),
        },
    }


def measured_tokens(usage):
    if not isinstance(usage, dict):
        return None
    def valid(value):
        return type(value) is int and value >= 0
    for key in ("total_tokens", "totalTokenCount"):
        if valid(usage.get(key)):
            return usage[key]
    for left, right in (("input_tokens", "output_tokens"), ("prompt_tokens", "completion_tokens")):
        if valid(usage.get(left)) and valid(usage.get(right)):
            return usage[left] + usage[right]
    return None


def research_tokens(db, owner=None, provider=None):
    from app.db.revision13.models import ResearchAgentRun as Run, ResearchIteration as Iteration
    from itertools import groupby
    query = select(Iteration.id, Iteration.token_usage, Run.token_usage).outerjoin(
        Run, (Run.iteration_id == Iteration.id) & (Run.owner_user_id == Iteration.owner_user_id)
    ).order_by(Iteration.id)
    if owner is not None:
        query = query.where(Iteration.owner_user_id == owner)
    if provider is not None:
        query = query.where(Run.provider_name == provider)
    total = None
    for _, group in groupby(db.execute(query.execution_options(yield_per=500)), key=lambda r: r[0]):
        first = next(group)
        subtotal = measured_tokens(first[1]) if provider is None else None
        if subtotal is None:
            from itertools import chain
            for row in chain([first], group):
                tokens = measured_tokens(row[2])
                if tokens is not None:
                    subtotal = (subtotal or 0) + tokens
        if subtotal is not None:
            total = (total or 0) + subtotal
    return total


def recommendation_tokens(db, owner=None):
    from app.db.revision13.models import BrandSet, BrandIdea
    total = None
    for model, column, key in (
        (BrandSet, BrandSet.source_references_json, "usage"),
        (BrandIdea, BrandIdea.quality_checks_json, "retry_usage"),
    ):
        query = select(column[key])
        if owner is not None:
            query = query.where(model.owner_user_id == owner)
        for usage in db.scalars(query.execution_options(yield_per=500)):
            if not isinstance(usage, dict):
                continue
            count = usage.get("total")
            if type(count) is int and count >= 0:
                total = (total or 0) + count
    return total


def instagram_status(db):
    from app.modules.identity.keyring import META, ready
    from app.db.revision13.models import CredentialSelection
    import time
    row = db.get(CredentialSelection, META) if ready(db) else None
    health = row.health if row else None
    if not health:
        return "Unknown"
    now = time.time()
    if any(0 < (health.get(k) or 0) <= now for k in ("expires_at", "data_access_expires_at")):
        return "Unavailable"
    if (health.get("checked") or 0) < now - 86400:
        return "Unknown"
    return "Available" if health.get("status") == "healthy" else "Unavailable"


@router.get("/me/profile")
def get_my_profile(actor: CurrentUserAccount, db: Session = Depends(get_db)) -> dict[str, Any]:
    profile = db.get(UserProfile, actor.id)
    preference = db.get(UserPreference, actor.id)
    from .deps import capabilities
    granted = capabilities(db, actor)
    return {**_profile_payload(actor, profile, preference), "capabilities": granted,
            "context_actions": [key.split(":", 1)[1] for key in granted
                                if key.startswith("company_context:")]}


@router.get("/me/usage")
def my_usage(actor: CurrentUserAccount, db: Session = Depends(get_db)):
    return {
        "research_jobs": db.scalar(select(func.count(ResearchJob.id)).where(ResearchJob.owner_user_id == actor.id)),
        "research_tokens": research_tokens(db, actor.id),
        "recommendation_tokens": recommendation_tokens(db, actor.id),
        "instagram_status": instagram_status(db),
    }


@router.patch("/me/profile")
def update_my_profile(
    body: ProfilePatch,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    changed_fields: list[str] = []
    if "display_name" in body.model_fields_set and body.display_name is not None:
        actor.username = body.display_name.strip()
        changed_fields.append("display_name")

    profile = db.get(UserProfile, actor.id)
    if profile is None and (body.contact_email is not None or body.contact_phone is not None):
        profile = UserProfile(owner_user_id=actor.id, updated_at=utc_now())
        db.add(profile)
    if profile is not None:
        if "contact_email" in body.model_fields_set:
            profile.contact_email = str(body.contact_email) if body.contact_email else None
            changed_fields.append("contact_email")
        if "contact_phone" in body.model_fields_set:
            profile.contact_phone = body.contact_phone
            changed_fields.append("contact_phone")
        profile.updated_at = utc_now()

    preference = db.get(UserPreference, actor.id)
    if body.preferences is not None:
        if preference is None:
            preference = UserPreference(owner_user_id=actor.id, preferences={})
            db.add(preference)
        changes = body.preferences.model_dump(exclude_unset=True)
        preference.preferences = {**(preference.preferences or {}), **changes}
        preference.updated_at = utc_now()
        changed_fields.extend(f"preferences.{key}" for key in changes)

    if changed_fields:
        _audit(
            db,
            actor,
            "profile.updated",
            "user_profile",
            actor.id,
            subject_owner_id=actor.id,
            details={"changed_fields": sorted(changed_fields)},
        )
        db.commit()
        db.refresh(actor)
    return get_my_profile(actor, db)


def _image_extension(content_type: str, data: bytes) -> str | None:
    image = PROFILE_IMAGE_TYPES.get(content_type)
    if image and data.startswith(image[1]):
        return image[0]
    if content_type == "image/webp" and len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


@router.post("/me/profile/picture", status_code=201)
async def upload_profile_picture(
    actor: CurrentUserAccount,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    data = await file.read(MAX_PROFILE_IMAGE_BYTES + 1)
    if len(data) > MAX_PROFILE_IMAGE_BYTES:
        raise HTTPException(status_code=413, detail="Profile image exceeds the 5 MB limit")
    extension = _image_extension(file.content_type or "", data)
    if extension is None:
        raise HTTPException(status_code=415, detail="Upload a valid JPEG, PNG, or WebP image")

    asset_id = uuid.uuid4()
    storage_key = f"profiles/{actor.id}/{asset_id.hex}.{extension}"
    storage = get_file_storage()
    storage.save_bytes(storage_key, data)
    profile = db.get(UserProfile, actor.id)
    if profile is None:
        profile = UserProfile(owner_user_id=actor.id, updated_at=utc_now())
        db.add(profile)
    asset = FileAsset(
        id=asset_id,
        owner_user_id=actor.id,
        category="PROFILE_IMAGE",
        original_filename=f"profile.{extension}",
        content_type=file.content_type,
        size_bytes=len(data),
        storage_key=storage_key,
        created_at=utc_now(),
    )
    db.add(asset)
    profile.profile_picture_file_id = asset.id
    profile.updated_at = utc_now()
    _audit(db, actor, "profile.picture_uploaded", "user_profile", actor.id, subject_owner_id=actor.id)
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        storage.delete(storage_key)
        raise
    return {"profile_picture_url": "/api/v1/me/profile/picture"}


@router.get("/me/profile/picture")
def get_profile_picture(actor: CurrentUserAccount, db: Session = Depends(get_db)) -> FileResponse:
    profile = db.get(UserProfile, actor.id)
    asset = db.get(FileAsset, profile.profile_picture_file_id) if profile and profile.profile_picture_file_id else None
    if asset is None or asset.owner_user_id != actor.id:
        raise HTTPException(status_code=404, detail="Profile picture not found")
    path = get_file_storage().resolve(asset.storage_key)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Profile picture not found")
    return FileResponse(path, media_type=asset.content_type or "application/octet-stream", filename=asset.original_filename)


@router.get("/notifications", response_model=list[NotificationDTO], dependencies=[Depends(require_feature("notifications", "read"))])
def list_notifications(
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
    category: str | None = Query(default=None, max_length=60),
    unread_only: bool = False,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    limit: int = Query(default=50, ge=1, le=200),
) -> list[NotificationDTO]:
    if date_from is not None and date_from.tzinfo is None:
        raise HTTPException(status_code=422, detail="date_from must include a timezone")
    if date_to is not None and date_to.tzinfo is None:
        raise HTTPException(status_code=422, detail="date_to must include a timezone")
    query = select(Notification).where(Notification.owner_user_id == actor.id)
    if category:
        query = query.where(Notification.category == category)
    if unread_only:
        query = query.where(Notification.read_at.is_(None))
    if date_from:
        query = query.where(Notification.created_at >= date_from)
    if date_to:
        query = query.where(Notification.created_at <= date_to)
    rows = db.scalars(query.order_by(Notification.created_at.desc()).limit(limit)).all()
    return [NotificationDTO.model_validate(row) for row in rows]


@router.get("/notifications/unread-count", dependencies=[Depends(require_feature("notifications", "read"))])
def notification_unread_count(actor: CurrentUserAccount, db: Session = Depends(get_db)) -> dict[str, int]:
    count = db.scalar(
        select(func.count(Notification.id)).where(
            Notification.owner_user_id == actor.id,
            Notification.read_at.is_(None),
        )
    )
    return {"unread_count": int(count or 0)}


@router.post("/notifications/{notification_id}/read", response_model=NotificationDTO, dependencies=[Depends(require_feature("notifications", "read"))])
def mark_notification_read(
    notification_id: uuid.UUID,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> NotificationDTO:
    row = db.scalar(
        select(Notification).where(
            Notification.id == notification_id,
            Notification.owner_user_id == actor.id,
        )
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Notification not found")
    if row.read_at is None:
        row.read_at = utc_now()
        _audit(db, actor, "notification.read", "notification", row.id, subject_owner_id=actor.id)
        db.commit()
        db.refresh(row)
    return NotificationDTO.model_validate(row)


@router.post("/notifications/read-all", dependencies=[Depends(require_feature("notifications", "read"))])
def mark_all_notifications_read(actor: CurrentUserAccount, db: Session = Depends(get_db)) -> dict[str, int]:
    rows = db.scalars(
        select(Notification).where(
            Notification.owner_user_id == actor.id,
            Notification.read_at.is_(None),
        )
    ).all()
    now = utc_now()
    for row in rows:
        row.read_at = now
    if rows:
        _audit(
            db,
            actor,
            "notification.read_all",
            "notification",
            subject_owner_id=actor.id,
            details={"count": len(rows)},
        )
        db.commit()
    return {"marked_read": len(rows)}


@router.get("/admin/permissions")
def get_permission_defaults(
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_super_admin(actor)
    from app.db.revision13.models import FeaturePermission

    from app.modules.identity.permission_risk import describe
    from .deps import decision, delegation_enabled
    role_overrides = db.scalars(select(FeaturePermission)).all()
    account_overrides = db.scalars(select(UserPermissionOverride)).all()
    return {
        "catalog": {role: [describe(f, a) for f, a in sorted(catalog(role, True))]
                    for role in ("USER", "ADMIN")},
        "delegated": [f"{f}:{a}" for f, a in sorted(DELEGATED)],
        "paused": [f"{f}:{a}" for f, a in sorted(DELEGATED) if not delegation_enabled(f"{f}:{a}")],
        "grants_enabled": delegation_enabled("owner:read"),
        "defaults": {
            role: [{"feature": feature, "action": action, "is_enabled": True} for feature, action in sorted(grants)
                   if decision(role, (feature, action), {}, {})]
            for role, grants in DEFAULT_ROLE_PERMISSIONS.items()
        },
        "role_overrides": [
            {
                "principal_role": row.principal_role,
                "feature": row.feature,
                "action": row.action,
                "is_enabled": row.is_enabled,
            }
            for row in role_overrides
        ],
        "account_overrides": [
            {
                "user_id": str(row.owner_user_id),
                "feature": row.feature,
                "action": row.action,
                "is_enabled": row.is_enabled,
            }
            for row in account_overrides
        ],
    }


@router.get("/admin/users/{user_id}/permissions")
def get_user_permission_overrides(
    user_id: uuid.UUID,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    _require_super_admin(actor)
    if db.get(UserAccount, user_id) is None:
        raise HTTPException(status_code=404, detail="Account not found")
    rows = db.scalars(
        select(UserPermissionOverride)
        .where(UserPermissionOverride.owner_user_id == user_id)
        .order_by(UserPermissionOverride.feature, UserPermissionOverride.action)
    ).all()
    return [
        {"feature": row.feature, "action": row.action, "is_enabled": row.is_enabled}
        for row in rows
    ]


@router.put("/admin/users/{user_id}/permissions")
def set_user_permission_override(
    user_id: uuid.UUID,
    body: PermissionOverrideRequest,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_super_admin(actor)
    if db.get(UserAccount, user_id) is None:
        raise HTTPException(status_code=404, detail="Account not found")
    from app.api.v1.deps import validate_policy
    from app.modules.identity.sessions import check_session
    check_session(db, actor, actor.current_session_id, recent=True)
    target = db.get(UserAccount, user_id, with_for_update=True, populate_existing=True)
    validate_policy(target.user_role, body.feature, body.action, individual=True)
    row = db.scalar(
        select(UserPermissionOverride).where(
            UserPermissionOverride.owner_user_id == user_id,
            UserPermissionOverride.feature == body.feature,
            UserPermissionOverride.action == body.action,
        )
    )
    previous = row.is_enabled if row else None
    if row is None:
        row = UserPermissionOverride(
            owner_user_id=user_id,
            feature=body.feature,
            action=body.action,
            is_enabled=body.is_enabled,
            changed_by_user_id=actor.id,
            changed_at=utc_now(),
        )
        db.add(row)
    else:
        row.is_enabled = body.is_enabled
        row.changed_by_user_id = actor.id
        row.changed_at = utc_now()
    _audit(
        db,
        actor,
        "user_permission.changed",
        "user_permission_override",
        row.id,
        subject_owner_id=user_id,
        details={"feature": body.feature, "action": body.action, "is_enabled": body.is_enabled, "previous": previous},
    )
    db.commit()
    return {
        "user_id": str(user_id),
        "feature": row.feature,
        "action": row.action,
        "is_enabled": row.is_enabled,
    }


OPERATIONAL_EVENTS = frozenset({
    "profile.updated", "research.created", "research.started", "research.stopped",
    "research_job.created", "research_job.started", "research_job.stopped", "notification.read_all",
    "job.stop_requested", "job.stopped", "support.job_stopped",
})


def visible_audit(actor):
    query = select(AuditEvent)
    return query if actor.user_role == "SUPER_ADMIN" else query.where(AuditEvent.action.in_(OPERATIONAL_EVENTS))


def audit_view(actor, row):
    dto = AuditLogDTO.model_validate(row)
    if actor.user_role == "SUPER_ADMIN":
        return dto
    return dto.model_copy(update=dict(actor_user_id=None, subject_owner_id=None, entity_id=None,
                                      details=None, request_id=None))


@router.get("/admin/audit-logs", response_model=list[AuditLogDTO])
def search_audit_logs(
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
    user_id: uuid.UUID | None = None,
    action: str | None = Query(default=None, max_length=100),
    resource: str | None = Query(default=None, max_length=80),
    result: str | None = Query(default=None, max_length=40),
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    limit: int = Query(default=100, ge=1, le=200),
) -> list[AuditLogDTO]:
    _require_admin_read(db, actor, "admin.audit")
    if date_from is not None and date_from.tzinfo is None:
        raise HTTPException(status_code=422, detail="date_from must include a timezone")
    if date_to is not None and date_to.tzinfo is None:
        raise HTTPException(status_code=422, detail="date_to must include a timezone")
    query = visible_audit(actor)
    if actor.user_role != "SUPER_ADMIN" and user_id:
        raise HTTPException(403, "Account filters require Super Admin access")
    if user_id:
        query = query.where(
            (AuditEvent.actor_user_id == user_id) | (AuditEvent.subject_owner_id == user_id)
        )
    if action:
        query = query.where(AuditEvent.action.ilike(f"%{action.strip()}%"))
    if resource:
        query = query.where(AuditEvent.entity_type == resource)
    if date_from:
        query = query.where(AuditEvent.created_at >= date_from)
    if date_to:
        query = query.where(AuditEvent.created_at <= date_to)
    rows = db.scalars(query.order_by(AuditEvent.created_at.desc()).limit(1000)).all()
    if result and actor.user_role != "SUPER_ADMIN" and result not in {"success", "failure"}:
        raise HTTPException(422, "Unsupported result filter")
    if result:
        rows = [row for row in rows if (row.details or {}).get("result") == result]
    return [audit_view(actor, row) for row in rows[:limit]]


@router.get("/admin/audit-logs/{event_id}", response_model=AuditLogDTO)
def get_audit_log(
    event_id: int,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> AuditLogDTO:
    _require_admin_read(db, actor, "admin.audit")
    row = db.scalar(visible_audit(actor).where(AuditEvent.id == event_id))
    if row is None:
        raise HTTPException(status_code=404, detail="Audit event not found")
    return audit_view(actor, row)


def _storage_metrics(root: Path) -> dict[str, int | str]:
    if not root.exists():
        return {"status": "UNAVAILABLE", "files_on_disk": 0, "bytes_on_disk": 0}
    files = 0
    total_bytes = 0
    for path in root.rglob("*"):
        if path.is_file():
            total_bytes += path.stat().st_size
            files += 1
    return {"status": "AVAILABLE", "files_on_disk": files, "bytes_on_disk": total_bytes}


@router.get("/admin/monitoring")
def get_admin_monitoring(
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_admin_read(db, actor, "admin.monitoring")
    try:
        db.execute(text("SELECT 1"))
        database_status = "AVAILABLE"
    except SQLAlchemyError:
        database_status = "UNAVAILABLE"
    job_rows = (
        db.execute(select(ResearchJob.status, func.count(ResearchJob.id)).group_by(ResearchJob.status)).all()
        if database_status == "AVAILABLE"
        else []
    )
    jobs = {str(status): int(count) for status, count in job_rows}
    active_statuses = {"RUNNING", "QUEUED", "RETRYING"}
    active_workers = sum(count for status, count in jobs.items() if status in active_statuses)
    metrics_lines = [line.split() for line in render_metrics().splitlines() if line.strip()]
    api_metrics = {parts[0]: float(parts[1]) for parts in metrics_lines if len(parts) == 2}
    try:
        storage = _storage_metrics(storage_root())
    except OSError as exc:
        raise HTTPException(status_code=503, detail="Storage telemetry could not be collected") from exc
    return {
        "system_health": {
            "status": "AVAILABLE" if database_status == "AVAILABLE" else "DEGRADED",
            "database": database_status,
            "cpu_usage": None,
            "token_usage": research_tokens(db) if database_status == "AVAILABLE" else None,
            "recommendation_tokens": recommendation_tokens(db) if database_status == "AVAILABLE" else None,
            "instagram_status": instagram_status(db) if database_status == "AVAILABLE" else "Unknown",
        },
        "job_monitoring": {
            "status": "AVAILABLE" if database_status == "AVAILABLE" else "UNAVAILABLE",
            "status_counts": jobs,
            "active_worker_execution": active_workers if database_status == "AVAILABLE" else None,
            "paused_jobs": jobs.get("PAUSED", 0) if database_status == "AVAILABLE" else None,
            "awaiting_review_jobs": jobs.get("AWAITING_REVIEW", 0) if database_status == "AVAILABLE" else None,
        },
        "api_monitoring": {
            "status": "AVAILABLE" if api_metrics else "UNAVAILABLE",
            "request_total": api_metrics.get("http_requests_total"),
            "failed_request_total": api_metrics.get("http_requests_failed_total"),
            "duration_seconds_sum": api_metrics.get("http_request_seconds_sum"),
        },
        "storage_monitoring": storage,
    }


@router.get("/admin/database/schema", response_model=DatabaseSchemaDTO)
def get_database_schema(
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> DatabaseSchemaDTO:
    """Report required tables visible to this API's database login."""
    _require_super_admin(actor)
    try:
        connection = db.connection()
        dialect = connection.dialect.name
        schema = {"mssql": "dbo", "postgresql": "public"}.get(dialect)
        database_name = None
        version_info = connection.dialect.server_version_info
        server_version = ".".join(map(str, version_info)) if version_info else None
        if dialect == "mssql":
            database_name, server_version = connection.execute(text(
                "SELECT DB_NAME(), CONVERT(nvarchar(128), SERVERPROPERTY('ProductVersion'))"
            )).one()
        elif dialect == "postgresql":
            database_name, server_version = connection.exec_driver_sql(
                "SELECT current_database(), current_setting('server_version')"
            ).one()
        visible = set(inspect(connection).get_table_names(schema=schema))
    except SQLAlchemyError:
        raise HTTPException(status_code=503, detail="Database schema inspection is unavailable") from None

    required = set(Revision13Base.metadata.tables)
    migration_table_visible = ALEMBIC_VERSION_TABLE in visible
    revisions = None
    if migration_table_visible:
        history = table(ALEMBIC_VERSION_TABLE, column("version_num"), schema=schema)
        try:
            revisions = list(connection.scalars(select(history.c.version_num).order_by(history.c.version_num)))
        except SQLAlchemyError:
            # A login may see the table without permission to read its rows.
            pass

    return DatabaseSchemaDTO(
        dialect=dialect,
        database_name=database_name,
        server_version=server_version,
        migration_revisions=revisions,
        migration_table_visible=migration_table_visible,
        visible_required_tables=sorted(required & visible),
        missing_or_not_visible_tables=sorted(required - visible),
    )


def choose_verified_integration(
    db: Session,
    integration_type: str,
) -> IntegrationConnection:
    default = db.scalar(
        select(IntegrationConnection).where(
            IntegrationConnection.integration_type == integration_type,
            IntegrationConnection.is_default.is_(True),
            IntegrationConnection.is_enabled.is_(True),
        )
    )
    if default is None:
        raise LookupError("No default integration connection is configured")
    if default.status == "VERIFIED":
        return default
    if not default.automatic_fallback:
        raise LookupError("The default integration is unverified and automatic fallback is disabled")
    alternate = db.scalar(
        select(IntegrationConnection)
        .where(
            IntegrationConnection.integration_type == integration_type,
            IntegrationConnection.id != default.id,
            IntegrationConnection.is_default.is_(False),
            IntegrationConnection.is_enabled.is_(True),
            IntegrationConnection.status == "VERIFIED",
        )
        .order_by(IntegrationConnection.created_at)
    )
    if alternate is None:
        raise LookupError("No verified alternate connection is available")
    return alternate


def _provider_payload(row: ProviderConnection) -> dict[str, Any]:
    return {
        "id": row.id,
        "provider_name": row.provider_name,
        "display_name": row.display_name,
        "model_name": row.model_name,
        "base_url": row.base_url,
        "status": row.status,
        "is_enabled": row.is_enabled,
        "is_default": row.is_default,
        "credential_configured": bool(row.credential_ciphertext),
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def _integration_payload(row: IntegrationConnection) -> dict[str, Any]:
    return {
        "id": row.id,
        "integration_type": row.integration_type,
        "name": row.name,
        "config": row.config,
        "status": row.status,
        "is_enabled": row.is_enabled,
        "is_default": row.is_default,
        "automatic_fallback": row.automatic_fallback,
        "credential_configured": bool(row.credential_ciphertext),
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def _save_test(
    db: Session,
    actor: UserAccount,
    kind: str,
    connection_id: uuid.UUID,
    *,
    simulated: bool,
    summary: str,
    outcome: str | None = None,
) -> dict[str, Any]:
    test = IntegrationConnectionTest(
        connection_kind=kind,
        connection_id=connection_id,
        outcome=outcome or ("SIMULATED" if simulated else "UNAVAILABLE"),
        is_simulated=simulated,
        summary=summary,
        tested_by_user_id=actor.id,
        tested_at=utc_now(),
    )
    db.add(test)
    _audit(
        db,
        actor,
        "integration.connection_tested",
        "integration_connection_test",
        test.id,
        details={"connection_kind": kind, "outcome": test.outcome, "simulated": test.is_simulated},
    )
    db.commit()
    db.refresh(test)
    return {
        "id": test.id,
        "outcome": test.outcome,
        "is_simulated": test.is_simulated,
        "summary": test.summary,
        "tested_at": test.tested_at,
    }


@router.get("/admin/providers")
def list_provider_connections(
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    _require_super_admin(actor)
    rows = db.scalars(select(ProviderConnection).order_by(ProviderConnection.created_at)).all()
    return [_provider_payload(row) for row in rows]


@router.get("/admin/providers/{connection_id}/usage")
def get_provider_usage(
    connection_id: uuid.UUID,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_super_admin(actor)
    row = db.get(ProviderConnection, connection_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Provider connection not found")
    count = db.scalar(
        select(func.count(ChatMessage.id)).where(ChatMessage.provider_name == row.provider_name)
    )
    tokens = research_tokens(db, provider=row.provider_name)
    return {
        "provider_name": row.provider_name,
        "execution_count": int(count or 0),
        "token_usage": tokens,
        "token_usage_available": tokens is not None,
    }


@router.get("/admin/providers/{connection_id}/tests")
def get_provider_test_history(
    connection_id: uuid.UUID,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
    limit: int = Query(default=50, ge=1, le=200),
) -> list[dict[str, Any]]:
    _require_super_admin(actor)
    if db.get(ProviderConnection, connection_id) is None:
        raise HTTPException(status_code=404, detail="Provider connection not found")
    rows = db.scalars(
        select(IntegrationConnectionTest)
        .where(
            IntegrationConnectionTest.connection_kind == "PROVIDER",
            IntegrationConnectionTest.connection_id == connection_id,
        )
        .order_by(IntegrationConnectionTest.tested_at.desc())
        .limit(limit)
    ).all()
    return [
        {
            "outcome": row.outcome,
            "is_simulated": row.is_simulated,
            "summary": row.summary,
            "tested_at": row.tested_at,
        }
        for row in rows
    ]


@router.post("/admin/providers", status_code=201)
def create_provider_connection(
    body: ProviderConnectionCreate,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_super_admin(actor)
    row = ProviderConnection(
        provider_name=body.provider_name,
        display_name=body.display_name.strip(),
        model_name=body.model_name.strip(),
        base_url=body.base_url,
        created_by_user_id=actor.id,
        status="UNVERIFIED",
        is_enabled=True,
        is_default=False,
        created_at=utc_now(),
        updated_at=utc_now(),
    )
    db.add(row)
    db.flush()
    _audit(db, actor, "provider.connection_created", "provider_connection", row.id, details={"provider_name": row.provider_name, "model_name": row.model_name})
    db.commit()
    db.refresh(row)
    return _provider_payload(row)


@router.patch("/admin/providers/{connection_id}")
def update_provider_connection(
    connection_id: uuid.UUID,
    body: ProviderConnectionUpdate,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_super_admin(actor)
    row = db.get(ProviderConnection, connection_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Provider connection not found")
    changes = body.model_dump(exclude_unset=True)
    if "display_name" in changes and changes["display_name"] is not None:
        row.display_name = changes["display_name"].strip()
    if "model_name" in changes and changes["model_name"] is not None:
        row.model_name = changes["model_name"].strip()
    if "base_url" in changes:
        row.base_url = changes["base_url"]
    row.status = "UNVERIFIED"
    row.is_default = False
    row.updated_at = utc_now()
    _audit(db, actor, "provider.configuration_changed", "provider_connection", row.id, details={"changed_fields": sorted(changes)})
    db.commit()
    db.refresh(row)
    return _provider_payload(row)


@router.put("/admin/providers/{connection_id}/credential")
def set_provider_credential(
    connection_id: uuid.UUID,
    body: CredentialWriteRequest,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, bool]:
    _require_super_admin(actor)
    row = db.get(ProviderConnection, connection_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Provider connection not found")
    try:
        row.credential_ciphertext = encrypt_credential(body.secret)
    except CredentialVaultError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    row.status = "UNVERIFIED"
    row.is_default = False
    row.updated_at = utc_now()
    _audit(db, actor, "provider.credential_updated", "provider_connection", row.id, details={"credential_configured": True})
    db.commit()
    return {"credential_configured": True}


@router.post("/admin/providers/{connection_id}/test")
def test_provider_connection(
    connection_id: uuid.UUID,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_super_admin(actor)
    row = db.get(ProviderConnection, connection_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Provider connection not found")
    simulated = row.provider_name == "deterministic_fake"
    summary = (
        "Deterministic fake adapter responded; this does not verify a live provider."
        if simulated
        else "No live provider adapter is configured; no credential was sent."
    )
    return _save_test(db, actor, "PROVIDER", row.id, simulated=simulated, summary=summary)


@router.post("/admin/providers/{connection_id}/default")
def set_default_provider(
    connection_id: uuid.UUID,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_super_admin(actor)
    row = db.get(ProviderConnection, connection_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Provider connection not found")
    if not row.is_enabled:
        raise HTTPException(status_code=409, detail="Only enabled providers can become the default")
    db.query(ProviderConnection).filter(ProviderConnection.is_default.is_(True)).update(
        {ProviderConnection.is_default: False},
        synchronize_session=False,
    )
    row.is_default = True
    row.updated_at = utc_now()
    _audit(db, actor, "provider.default_changed", "provider_connection", row.id, details={"provider_name": row.provider_name})
    db.commit()
    db.refresh(row)
    return _provider_payload(row)


@router.patch("/admin/providers/{connection_id}/enabled")
def set_provider_enabled(
    connection_id: uuid.UUID,
    body: ConnectionEnabledRequest,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_super_admin(actor)
    row = db.get(ProviderConnection, connection_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Provider connection not found")
    row.is_enabled = body.is_enabled
    if not body.is_enabled:
        row.is_default = False
        row.status = "DISABLED"
    elif row.status == "DISABLED":
        row.status = "UNVERIFIED"
    row.updated_at = utc_now()
    _audit(db, actor, "provider.enabled_changed", "provider_connection", row.id, details={"is_enabled": row.is_enabled})
    db.commit()
    db.refresh(row)
    return _provider_payload(row)


@router.get("/admin/integrations")
def list_integration_connections(
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    _require_super_admin(actor)
    rows = db.scalars(
        select(IntegrationConnection).order_by(
            IntegrationConnection.integration_type,
            IntegrationConnection.created_at,
        )
    ).all()
    return [_integration_payload(row) for row in rows]


@router.get("/admin/integrations/{connection_id}/tests")
def get_integration_test_history(
    connection_id: uuid.UUID,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
    limit: int = Query(default=50, ge=1, le=200),
) -> list[dict[str, Any]]:
    _require_super_admin(actor)
    if db.get(IntegrationConnection, connection_id) is None:
        raise HTTPException(status_code=404, detail="Integration connection not found")
    rows = db.scalars(
        select(IntegrationConnectionTest)
        .where(
            IntegrationConnectionTest.connection_kind == "INTEGRATION",
            IntegrationConnectionTest.connection_id == connection_id,
        )
        .order_by(IntegrationConnectionTest.tested_at.desc())
        .limit(limit)
    ).all()
    return [
        {
            "outcome": row.outcome,
            "is_simulated": row.is_simulated,
            "summary": row.summary,
            "tested_at": row.tested_at,
        }
        for row in rows
    ]


@router.post("/admin/integrations", status_code=201)
def create_integration_connection(
    body: IntegrationConnectionCreate,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_super_admin(actor)
    row = IntegrationConnection(
        integration_type=body.integration_type,
        name=body.name.strip(),
        config=body.config,
        automatic_fallback=body.automatic_fallback,
        created_by_user_id=actor.id,
        status="UNVERIFIED",
        is_enabled=True,
        is_default=False,
        created_at=utc_now(),
        updated_at=utc_now(),
    )
    db.add(row)
    db.flush()
    _audit(db, actor, "integration.connection_created", "integration_connection", row.id, details={"integration_type": row.integration_type})
    db.commit()
    db.refresh(row)
    return _integration_payload(row)


def _protect_instagram_selection(db, actor, row, *, initial=False):
    if row.integration_type != INSTAGRAM_INTEGRATION_TYPE or not keys_ready(db):
        return
    from app.db.revision13.models import CredentialSelection
    from app.modules.identity.sessions import check_session
    from app.modules.integrations.instagram import get_default_instagram_connection
    from datetime import timedelta

    check_session(db, actor, actor.current_session_id, recent=True)
    # Preserve the legacy first-time setup after a recent live test only.
    if initial and not db.get(CredentialSelection, "instagram") and not get_default_instagram_connection(db):
        if not get_settings().META_ACCESS_TOKEN.get_secret_value().strip() and row.updated_at > utc_now() - timedelta(minutes=10):
            return
    raise HTTPException(409, "Use Administration ? API Keys to test and change Instagram access.")


@router.patch("/admin/integrations/{connection_id}")
def update_integration_connection(
    connection_id: uuid.UUID,
    body: IntegrationConnectionUpdate,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_super_admin(actor)
    row = db.get(IntegrationConnection, connection_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Integration connection not found")
    _protect_instagram_selection(db, actor, row)
    changes = body.model_dump(exclude_unset=True)
    if changes.get("name") is not None:
        row.name = changes["name"].strip()
    if changes.get("config") is not None:
        row.config = changes["config"]
    if changes.get("automatic_fallback") is not None:
        row.automatic_fallback = changes["automatic_fallback"]
    if "config" in changes or "name" in changes:
        row.status = "UNVERIFIED"
        row.is_default = False
    row.updated_at = utc_now()
    _audit(db, actor, "integration.configuration_changed", "integration_connection", row.id, details={"changed_fields": sorted(changes)})
    db.commit()
    db.refresh(row)
    return _integration_payload(row)


@router.put("/admin/integrations/{connection_id}/credential")
def set_integration_credential(
    connection_id: uuid.UUID,
    body: CredentialWriteRequest,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, bool]:
    _require_super_admin(actor)
    row = db.get(IntegrationConnection, connection_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Integration connection not found")
    _protect_instagram_selection(db, actor, row)
    try:
        row.credential_ciphertext = encrypt_credential(body.secret)
    except CredentialVaultError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    row.status = "UNVERIFIED"
    row.is_default = False
    row.updated_at = utc_now()
    _audit(db, actor, "integration.credential_updated", "integration_connection", row.id, details={"credential_configured": True})
    db.commit()
    return {"credential_configured": True}


@router.post("/admin/integrations/{connection_id}/test")
def test_integration_connection(
    connection_id: uuid.UUID,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_super_admin(actor)
    row = db.get(IntegrationConnection, connection_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Integration connection not found")
    if row.integration_type == INSTAGRAM_INTEGRATION_TYPE:
        if not row.is_enabled:
            return _save_test(
                db,
                actor,
                "INTEGRATION",
                row.id,
                simulated=False,
                summary="The Instagram connection is disabled; enable it before testing.",
                outcome="UNAVAILABLE",
            )
        try:
            snapshot = fetch_instagram_snapshot(
                row,
                get_settings(),
                media_limit=1,
            )
        except InstagramIntegrationError as exc:
            if not row.is_default:
                row.status = "UNVERIFIED"
            row.updated_at = utc_now()
            return _save_test(
                db,
                actor,
                "INTEGRATION",
                row.id,
                simulated=False,
                summary=str(exc),
                outcome="FAILED",
            )
        row.status = "VERIFIED"
        row.updated_at = utc_now()
        username = str(snapshot.profile.get("username") or row.config.get("username") or "Instagram account")
        return _save_test(
            db,
            actor,
            "INTEGRATION",
            row.id,
            simulated=False,
            summary=(
                f"Connected to @{username}; profile, media, and account insights are accessible "
                f"({len(snapshot.media)} recent media items, {len(snapshot.insights)} insight metrics)."
            ),
            outcome="SUCCEEDED",
        )
    return _save_test(
        db,
        actor,
        "INTEGRATION",
        row.id,
        simulated=False,
        summary="No live integration adapter is configured; no credential was sent.",
    )


def _instagram_token_missing(settings: Settings) -> list[str]:
    return [
        name for name, present in (
            ("META_ACCESS_TOKEN", bool(settings.META_ACCESS_TOKEN.get_secret_value().strip())),
            ("META_INSTAGRAM_ACCOUNT_ID", settings.META_INSTAGRAM_ACCOUNT_ID.strip().isdigit()),
            ("META_APP_SECRET", bool(settings.META_APP_SECRET.get_secret_value().strip())),
        )
        if not present
    ]


@router.get("/admin/integrations/instagram/graph-token")
def get_instagram_graph_token_status(actor: CurrentUserAccount, db: Session = Depends(get_db)) -> dict[str, Any]:
    _require_super_admin(actor)
    default, settings, source = instagram_source(db, get_settings())
    missing = [] if default else _instagram_token_missing(settings)
    return {
        "missing_settings": missing,
        "active_source": source if not missing or source == "disabled" else None,
    }


@router.post("/admin/integrations/instagram/graph-token/test")
def test_instagram_graph_token(actor: CurrentUserAccount, db: Session = Depends(get_db)) -> dict[str, Any]:
    _require_super_admin(actor)
    connection, settings, source = instagram_source(db, get_settings())
    missing = [] if connection else _instagram_token_missing(settings)
    if source == "disabled":
        raise HTTPException(409, "Instagram is disabled in API Keys.")
    if missing:
        raise HTTPException(status_code=422, detail=f"Set valid values in .env and restart the backend: {', '.join(missing)}.")
    try:
        snapshot = fetch_instagram_snapshot(connection, settings, media_limit=1)
    except InstagramIntegrationError as exc:
        message = (
            "Meta rejected this token. Replace META_ACCESS_TOKEN in .env and restart the backend."
            if exc.code == "token_expired" and source == "environment" else str(exc)
        )
        return {"outcome": "FAILED", "message": message}
    username = snapshot.profile.get("username")
    account = f"@{username}" if username else "the configured account"
    return {
        "outcome": "SUCCEEDED",
        "message": f"Meta authorized {account} ({len(snapshot.media)} recent posts, {len(snapshot.insights)} account insight metrics returned).",
    }


@router.post("/admin/integrations/instagram/facebook-login/start")
def start_instagram_facebook_login(
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, str]:
    _require_super_admin(actor)
    try:
        authorization_url = begin_facebook_login(db, get_settings(), actor)
    except InstagramIntegrationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from None
    return {"authorization_url": authorization_url}


def _instagram_admin_redirect(result: str, *, reason: str | None = None) -> RedirectResponse:
    settings = get_settings()
    origin = next(
        (
            item.rstrip("/")
            for item in settings.CORS_ORIGINS
            if urlsplit(item).scheme in {"http", "https"}
            and bool(urlsplit(item).netloc)
            and not urlsplit(item).username
            and not urlsplit(item).password
            and urlsplit(item).path in {"", "/"}
            and not urlsplit(item).query
            and not urlsplit(item).fragment
        ),
        None,
    )
    if origin is None:
        raise HTTPException(status_code=503, detail="No configured admin UI origin is available")
    query = {"tab": "integrations", "instagram": result}
    if reason and re.fullmatch(r"[a-z0-9_]{1,60}", reason):
        query["instagram_reason"] = reason
    return RedirectResponse(f"{origin}/admin?{urlencode(query)}", status_code=303)


@router.get("/admin/integrations/instagram/facebook-login/callback", include_in_schema=False)
def instagram_facebook_login_callback(
    request: Request,
    db: Session = Depends(get_db),
) -> RedirectResponse:
    params = request.scope.get("state", {}).get("misa_meta_instagram_oauth", {})
    code = params.get("code") if isinstance(params, dict) else None
    state = params.get("state") if isinstance(params, dict) else None
    error = params.get("error") if isinstance(params, dict) else None
    if error:
        if state:
            try:
                consume_oauth_state(db, state)
            except InstagramIntegrationError:
                pass
        return _instagram_admin_redirect("cancelled")
    if not state:
        return _instagram_admin_redirect("error")
    if not code:
        try:
            consume_oauth_state(db, state)
        except InstagramIntegrationError:
            pass
        return _instagram_admin_redirect("error")
    try:
        connection = complete_facebook_login(
            db,
            get_settings(),
            state=state,
            code=code,
        )
    except InstagramIntegrationError as exc:
        return _instagram_admin_redirect("error", reason=exc.code)
    owner = db.get(UserAccount, connection.created_by_user_id)
    if owner is None:
        raise HTTPException(status_code=500, detail="Instagram connection owner is unavailable")
    _audit(
        db,
        owner,
        "integration.instagram_connected",
        "integration_connection",
        connection.id,
        details={
            "integration_type": connection.integration_type,
            "instagram_user_id": (connection.config or {}).get("instagram_user_id"),
        },
    )
    db.commit()
    return _instagram_admin_redirect("connected")


@router.post("/admin/integrations/{connection_id}/default")
def set_default_integration(
    connection_id: uuid.UUID,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_super_admin(actor)
    row = db.get(IntegrationConnection, connection_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Integration connection not found")
    _protect_instagram_selection(db, actor, row, initial=True)
    if not row.is_enabled or row.status != "VERIFIED":
        raise HTTPException(status_code=409, detail="Only enabled, verified connections can become the default")
    db.query(IntegrationConnection).filter(
        IntegrationConnection.integration_type == row.integration_type,
        IntegrationConnection.is_default.is_(True),
    ).update({IntegrationConnection.is_default: False}, synchronize_session=False)
    row.is_default = True
    row.updated_at = utc_now()
    _audit(db, actor, "integration.default_changed", "integration_connection", row.id, details={"integration_type": row.integration_type})
    db.commit()
    db.refresh(row)
    return _integration_payload(row)


@router.patch("/admin/integrations/{connection_id}/enabled")
def set_integration_enabled(
    connection_id: uuid.UUID,
    body: ConnectionEnabledRequest,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_super_admin(actor)
    row = db.get(IntegrationConnection, connection_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Integration connection not found")
    _protect_instagram_selection(db, actor, row)
    row.is_enabled = body.is_enabled
    if not body.is_enabled:
        row.is_default = False
        row.status = "DISABLED"
    elif row.status == "DISABLED":
        row.status = "UNVERIFIED"
    row.updated_at = utc_now()
    _audit(db, actor, "integration.enabled_changed", "integration_connection", row.id, details={"is_enabled": row.is_enabled})
    db.commit()
    db.refresh(row)
    return _integration_payload(row)


@router.get("/admin/agent-configurations")
def list_agent_configurations(
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    _require_super_admin(actor)
    rows = db.scalars(
        select(ResearchAgentConfigurationVersion).order_by(
            ResearchAgentConfigurationVersion.agent_name,
            ResearchAgentConfigurationVersion.version.desc(),
        )
    ).all()
    latest = {row.agent_name: row for row in rows}
    status_by_name = {item["name"]: item for item in AgentRegistry(db=db).status(db)}
    return [
        {
            **status_by_name[name],
            "configuration_version": row.version if (row := latest.get(name)) else 0,
            "configuration_history": [
                {
                    "version": item.version,
                    "timeout_seconds": item.timeout_seconds,
                    "max_retries": item.max_retries,
                    "created_at": item.created_at,
                }
                for item in rows
                if item.agent_name == name
            ],
        }
        for name in status_by_name
    ]


@router.post("/admin/agents/{agent_name}/configuration")
def create_agent_configuration(
    agent_name: str,
    body: AgentConfigurationRequest,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_super_admin(actor)
    definition = AgentRegistry(db=db).get(agent_name)
    if definition is None:
        raise HTTPException(status_code=404, detail="Registered agent not found")
    current_version = db.scalar(
        select(func.max(ResearchAgentConfigurationVersion.version)).where(
            ResearchAgentConfigurationVersion.agent_name == agent_name
        )
    ) or 0
    row = ResearchAgentConfigurationVersion(
        agent_name=agent_name,
        version=current_version + 1,
        timeout_seconds=body.timeout_seconds,
        max_retries=body.max_retries,
        changed_by_user_id=actor.id,
        created_at=utc_now(),
    )
    db.add(row)
    db.flush()
    _audit(
        db,
        actor,
        "research_agent.configuration_changed",
        "research_agent_configuration",
        row.id,
        details={
            "agent_name": row.agent_name,
            "version": row.version,
            "timeout_seconds": row.timeout_seconds,
            "max_retries": row.max_retries,
        },
    )
    db.commit()
    return {
        "agent_name": row.agent_name,
        "version": row.version,
        "timeout_seconds": row.timeout_seconds,
        "max_retries": row.max_retries,
    }


@router.get("/admin/monitoring/storage")
def get_storage_monitoring(
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    _require_admin_read(db, actor, "admin.monitoring")
    try:
        return _storage_metrics(storage_root())
    except OSError as exc:
        raise HTTPException(status_code=503, detail="Storage telemetry could not be collected") from exc
