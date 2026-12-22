"""Company Context ownership, revision, Reader-review and profile services."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from fastapi import HTTPException
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.api.v1.deps import has_feature_permission
from app.db.revision13.base import utc_now
from app.db.revision13.models import (
    AudienceSegment, AuditEvent, CompanyContext, CompanyContextRevision,
    CompanyOffering, CompanyReaderRun, CompanyWebsiteSource, OperatingLocation,
    ReaderSuggestion, TargetMarket, UserAccount, UserPreference,
)
from app.modules.identity.access import authorize_owner_access

PROFILE_FIELDS = {
    "name", "website", "industry", "description", "profile.business_description",
    "profile.mission", "profile.vision", "profile.background", "profile.founded_year",
    "profile.market_positioning", "profile.differentiators",
}


def require_context_feature(db: Session, actor: UserAccount, action: str) -> None:
    if has_feature_permission(db, actor, "company_context", action):
        return
    raise HTTPException(status_code=403, detail="Company Context permission required")


def load_context(db: Session, context_id: uuid.UUID, actor: UserAccount, *, write: bool = False, action: str | None = None) -> CompanyContext:
    context = db.get(CompanyContext, context_id)
    if context is None:
        raise HTTPException(status_code=404, detail="Company Context not found")
    if actor.id == context.owner_user_id:
        require_context_feature(db, actor, (action or "manage") if write else "read")
        return context
    if write:
        # Don't reveal whether another user's context exists through mutation routes.
        raise HTTPException(status_code=404, detail="Company Context not found")
    authorize_owner_access(db, actor=actor, target_owner_id=context.owner_user_id,
                           scope="company_context:read", entity_type="company_context", entity_id=context.id)
    return context


def ensure_context_version(context: CompanyContext, expected: int) -> None:
    if context.version != expected:
        raise HTTPException(status_code=409, detail={
            "message": "Company Context changed since it was loaded; reload before saving.",
            "expected_version": expected,
            "current_version": context.version,
        })


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _snapshot(context: CompanyContext, db: Session, *, metadata: dict[str, Any]) -> dict[str, Any]:
    offerings = db.scalars(select(CompanyOffering).where(
        CompanyOffering.company_context_id == context.id).order_by(CompanyOffering.created_at, CompanyOffering.id)).all()
    audiences = db.scalars(select(AudienceSegment).where(
        AudienceSegment.company_context_id == context.id).order_by(AudienceSegment.created_at, AudienceSegment.id)).all()
    locations = db.scalars(select(OperatingLocation).where(
        OperatingLocation.company_context_id == context.id).order_by(OperatingLocation.created_at, OperatingLocation.id)).all()
    markets = db.scalars(select(TargetMarket).where(
        TargetMarket.company_context_id == context.id).order_by(TargetMarket.created_at, TargetMarket.id)).all()
    sources = db.scalars(select(CompanyWebsiteSource).where(
        CompanyWebsiteSource.company_context_id == context.id).order_by(CompanyWebsiteSource.created_at)).all()

    def record(item, fields: tuple[str, ...]) -> dict[str, Any]:
        row: dict[str, Any] = {"id": str(item.id)}
        for field in fields:
            value = getattr(item, field)
            if isinstance(value, uuid.UUID):
                value = str(value)
            elif isinstance(value, datetime):
                value = value.isoformat()
            row[field] = value
        return row

    from app.db.revision13.models import CompanyDocument, FileAsset
    document_rows = db.execute(
        select(CompanyDocument, FileAsset)
        .join(FileAsset, FileAsset.id == CompanyDocument.file_asset_id)
        .where(CompanyDocument.company_context_id == context.id)
        .order_by(CompanyDocument.created_at)
    ).all()
    document_values = [{
        "document_id": str(document.id), "file_asset_id": str(asset.id),
        "filename": asset.original_filename, "size_bytes": asset.size_bytes,
        "processing_status": document.processing_status,
    } for document, asset in document_rows]
    return {
        "context": {
            "name": context.name, "website": context.website, "industry": context.industry,
            "description": context.description, "profile": context.profile or {},
        },
        "offerings": [record(item, ("offering_type", "name", "description", "attributes")) for item in offerings],
        "audience_segments": [record(item, ("name", "customer_type", "industry", "country", "state", "city", "needs", "buying_factors", "target_roles")) for item in audiences],
        "operating_locations": [record(item, ("country", "state", "city", "notes", "latitude", "longitude")) for item in locations],
        "target_markets": [record(item, ("name", "country", "state", "city", "notes", "latitude", "longitude")) for item in markets],
        "documents": document_values,
        "website_sources": [record(item, ("source_url", "status", "approved_at", "last_checked_at")) for item in sources],
        "_meta": metadata,
    }


def append_revision(
    db: Session,
    context: CompanyContext,
    actor: UserAccount,
    *,
    changed_fields: list[str],
    summary: str,
    source_reference: str | None = None,
    initial: bool = False,
) -> CompanyContextRevision:
    if not initial:
        previous_version = context.version
        now = utc_now()
        result = db.execute(
            update(CompanyContext)
            .where(CompanyContext.id == context.id, CompanyContext.version == previous_version)
            .values(version=previous_version + 1, updated_at=now)
            .execution_options(synchronize_session=False)
        )
        if result.rowcount != 1:
            raise HTTPException(status_code=409, detail="Company Context changed during this save; reload and retry")
        context.version = previous_version + 1
        context.updated_at = now
    meta = {
        "changed_fields": changed_fields,
        "change_summary": summary,
        "source_reference": source_reference,
    }
    revision = CompanyContextRevision(
        owner_user_id=context.owner_user_id,
        company_context_id=context.id,
        revision=context.version,
        snapshot=_snapshot(context, db, metadata=meta),
        changed_by_user_id=actor.id,
        created_at=utc_now(),
    )
    db.add(revision)
    db.add(AuditEvent(
        actor_user_id=actor.id,
        subject_owner_id=context.owner_user_id,
        action="company_context.revision_created",
        entity_type="company_context",
        entity_id=context.id,
        details={"revision": context.version, **meta},
    ))
    return revision


def context_summary(context: CompanyContext) -> dict[str, Any]:
    profile = context.profile or {}
    return {
        "id": context.id,
        "owner_user_id": context.owner_user_id,
        "name": context.name,
        "website": context.website,
        "industry": context.industry,
        "description": context.description,
        "profile": profile,
        "version": context.version,
        "created_at": context.created_at,
        "updated_at": context.updated_at,
    }


def current_suggestion_value(db: Session, context: CompanyContext, suggestion: ReaderSuggestion) -> Any:
    path = suggestion.field_path
    if suggestion.target_kind == "context":
        if path == "name":
            return context.name
        if path == "website":
            return context.website
        if path == "industry":
            return context.industry
        if path == "description":
            return context.description
        profile = context.profile or {}
        return profile.get(path.partition(".")[2])
    if suggestion.target_kind == "offering" and suggestion.target_id:
        item = db.get(CompanyOffering, suggestion.target_id)
    elif suggestion.target_kind == "audience" and suggestion.target_id:
        item = db.get(AudienceSegment, suggestion.target_id)
    elif suggestion.target_kind == "location" and suggestion.target_id:
        item = db.get(OperatingLocation, suggestion.target_id)
    elif suggestion.target_kind == "market" and suggestion.target_id:
        item = db.get(TargetMarket, suggestion.target_id)
    else:
        return None
    if item is None or getattr(item, "owner_user_id", None) != context.owner_user_id:
        return None
    return getattr(item, path, None)


def suggestion_has_conflict(db: Session, context: CompanyContext, suggestion: ReaderSuggestion) -> bool:
    actual = current_suggestion_value(db, context, suggestion)
    if actual != suggestion.current_value:
        return True
    return actual not in (None, "", [], {})


def serialize_suggestion(db: Session, context: CompanyContext, item: ReaderSuggestion) -> dict[str, Any]:
    return {
        "id": item.id, "reader_run_id": item.reader_run_id,
        "source_reference": item.source_reference, "target_kind": item.target_kind,
        "target_id": item.target_id, "field_path": item.field_path,
        "proposed_value": item.proposed_value,
        "captured_current_value": item.current_value,
        "existing_value": current_suggestion_value(db, context, item),
        "evidence": item.evidence, "confidence": item.confidence,
        "status": item.status,
        "conflict": suggestion_has_conflict(db, context, item),
        "reviewer_user_id": item.reviewer_user_id, "reviewed_at": item.reviewed_at,
        "created_at": item.created_at,
    }


def apply_suggestion(db: Session, context: CompanyContext, item: ReaderSuggestion) -> list[str]:
    proposed = item.proposed_value
    if item.target_kind == "context":
        if item.field_path not in PROFILE_FIELDS:
            raise HTTPException(status_code=422, detail="Reader proposed an unsupported Company Context field")
        if item.field_path.startswith("profile."):
            profile = dict(context.profile or {})
            key = item.field_path.partition(".")[2]
            profile[key] = proposed
            provenance = dict(profile.get("_provenance", {}))
            provenance[key] = "READER_APPROVED"
            profile["_provenance"] = provenance
            context.profile = profile
        else:
            setattr(context, item.field_path, proposed)
            profile = dict(context.profile or {})
            provenance = dict(profile.get("_provenance", {}))
            provenance[item.field_path] = "READER_APPROVED"
            profile["_provenance"] = provenance
            context.profile = profile
        return [item.field_path]

    if not isinstance(proposed, dict):
        raise HTTPException(status_code=422, detail="Reader suggestion is not a structured record")
    child_models = {
        "offering": (CompanyOffering, "offerings"),
        "audience": (AudienceSegment, "audience_segments"),
        "location": (OperatingLocation, "operating_locations"),
        "market": (TargetMarket, "target_markets"),
    }
    model = child_models.get(item.target_kind)
    if model is None or item.field_path != "create" or item.target_id is not None:
        raise HTTPException(status_code=422, detail="Unsupported Reader record proposal")
    cls, label = model
    db.add(cls(owner_user_id=context.owner_user_id, company_context_id=context.id, **proposed))
    return [label]


def restore_snapshot(db: Session, context: CompanyContext, actor: UserAccount, snapshot: dict[str, Any], source_revision: int) -> None:
    values = snapshot.get("context")
    if not isinstance(values, dict) or not values.get("name"):
        raise HTTPException(status_code=409, detail="Saved revision snapshot is invalid")
    context.name = values["name"]
    context.website = values.get("website")
    context.industry = values.get("industry")
    context.description = values.get("description")
    context.profile = values.get("profile") or {}

    specifications = (
        (CompanyOffering, "offerings", ("offering_type", "name", "description", "attributes")),
        (AudienceSegment, "audience_segments", ("name", "customer_type", "industry", "country", "state", "city", "needs", "buying_factors", "target_roles")),
        (OperatingLocation, "operating_locations", ("country", "state", "city", "notes", "latitude", "longitude")),
        (TargetMarket, "target_markets", ("name", "country", "state", "city", "notes", "latitude", "longitude")),
    )
    for cls, key, fields in specifications:
        rows = snapshot.get(key, [])
        if not isinstance(rows, list):
            raise HTTPException(status_code=409, detail="Saved revision child data is invalid")
        db.execute(delete(cls).where(cls.company_context_id == context.id))
        for saved in rows:
            values = {field: saved.get(field) for field in fields}
            values["id"] = uuid.UUID(saved["id"])
            values["owner_user_id"] = context.owner_user_id
            values["company_context_id"] = context.id
            db.add(cls(**values))
    append_revision(
        db, context, actor,
        changed_fields=["*restore*"],
        summary=f"Restored Company Context profile and records from revision {source_revision}",
        source_reference=f"company_context_revision:{source_revision}",
    )
