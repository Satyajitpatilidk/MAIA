"""Owner-scoped Company Context and Phase 2 vertical-slice APIs."""
from __future__ import annotations

import uuid
import hashlib
from datetime import timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1.company_schemas import (
    AudienceDTO, AudienceWrite, BulkSuggestionRequest, ContextCreate, ContextDTO,
    ContextPatch, DocumentDTO, LocationDTO, LocationWrite, MarketDTO, MarketWrite,
    OfferingDTO, OfferingWrite, PreferencePatch, ReaderRunDTO, RevisionRestoreRequest,
    SourceCheckDTO, SourceCheckRequest, SourceDTO, SuggestionDecision,
    SuggestionDTO, WebsiteSourceCreate,
)
from app.api.v1.deps import CurrentUserAccount, get_current_account
from app.core.config import get_settings
from app.db.revision13.base import utc_now
from app.db.revision13.models import (
    AudienceSegment, AuditEvent, CompanyContext, CompanyContextRevision,
    CompanyDocument, CompanyOffering, CompanyReaderRun, CompanySourceCheck,
    CompanyWebsiteSource, FileAsset, OperatingLocation, ReaderSuggestion,
    TargetMarket, UserAccount, UserPreference,
)
from app.db.session import get_db
from app.modules.identity.access import authorize_owner_access
from app.modules.companies.files import (
    extract_document_text, file_path, save_company_document,
)
from app.modules.companies.growth import growth_readiness, normalize_growth
from app.modules.companies.reader import DeterministicFakeReaderProvider, ReaderProvider
from app.modules.companies.service import (
    append_revision, apply_suggestion, context_summary, current_suggestion_value,
    ensure_context_version, load_context, require_context_feature,
    restore_snapshot, serialize_suggestion, suggestion_has_conflict,
)
from app.modules.companies.sources import check_approved_website

router = APIRouter(prefix="/api/v1", tags=["Company Context"])
reader_provider = DeterministicFakeReaderProvider()


def get_reader_provider() -> ReaderProvider:
    """Inject the explicit local mock now; replaceable in app wiring and tests."""
    return reader_provider


def _context_dto(context: CompanyContext) -> ContextDTO:
    return ContextDTO.model_validate(context)


def _audit(db: Session, actor: UserAccount, context: CompanyContext, action: str,
           entity_type: str = "company_context", entity_id: uuid.UUID | None = None,
           details: dict[str, Any] | None = None) -> None:
    db.add(AuditEvent(
        actor_user_id=actor.id, subject_owner_id=context.owner_user_id,
        action=action, entity_type=entity_type, entity_id=entity_id or context.id,
        details=details,
    ))


def _commit_mutation(db: Session, context: CompanyContext, actor: UserAccount,
                     changed: list[str], summary: str,
                     source_reference: str | None = None) -> None:
    append_revision(db, context, actor, changed_fields=changed,
                    summary=summary, source_reference=source_reference)
    db.commit()
    db.refresh(context)


def _not_found() -> HTTPException:
    return HTTPException(status_code=404, detail="Record not found")


def _check_child_owner(item: Any, context: CompanyContext) -> None:
    if item is None or item.company_context_id != context.id or item.owner_user_id != context.owner_user_id:
        raise _not_found()


def _check_patch_fields(body: Any, fields: tuple[str, ...]) -> dict[str, Any]:
    values = body.model_dump(exclude_unset=True, exclude={"expected_context_version"})
    return {key: value for key, value in values.items() if key in fields}


@router.get("/company-contexts", response_model=list[ContextDTO])
def list_company_contexts(
    search: str | None = Query(default=None, max_length=200),
    owner_user_id: uuid.UUID | None = None,
    actor: UserAccount = Depends(get_current_account),
    db: Session = Depends(get_db),
) -> list[ContextDTO]:
    require_context_feature(db, actor, "read")
    selected_owner = owner_user_id or actor.id
    if selected_owner != actor.id:
        if db.get(UserAccount, selected_owner) is None:
            raise HTTPException(status_code=404, detail="Account not found")
        authorize_owner_access(db, actor=actor, target_owner_id=selected_owner,
                               scope="company_context:read", entity_type="company_context")
    else:
        require_context_feature(db, actor, "read")
    statement = select(CompanyContext).where(CompanyContext.owner_user_id == selected_owner)
    if search and search.strip():
        needle = f"%{search.strip()}%"
        statement = statement.where(CompanyContext.name.ilike(needle))
    contexts = db.scalars(statement.order_by(CompanyContext.updated_at.desc(), CompanyContext.name)).all()
    return [_context_dto(item) for item in contexts]


@router.post("/company-contexts", response_model=ContextDTO, status_code=status.HTTP_201_CREATED)
def create_company_context(
    body: ContextCreate,
    actor: UserAccount = Depends(get_current_account),
    db: Session = Depends(get_db),
) -> ContextDTO:
    require_context_feature(db, actor, "create")
    context = CompanyContext(
        owner_user_id=actor.id, name=body.name, website=body.website,
        industry=body.industry, description=body.description, profile={},
        version=1, created_at=utc_now(), updated_at=utc_now(),
    )
    db.add(context)
    db.flush()
    append_revision(db, context, actor, changed_fields=["name", "website", "industry", "description"],
                    summary="Created Company Context", initial=True)
    _audit(db, actor, context, "company_context.created")
    db.commit()
    db.refresh(context)
    return _context_dto(context)


@router.get("/company-contexts/{context_id}", response_model=ContextDTO)
def get_company_context(
    context_id: uuid.UUID,
    actor: UserAccount = Depends(get_current_account),
    db: Session = Depends(get_db),
) -> ContextDTO:
    return _context_dto(load_context(db, context_id, actor))


@router.patch("/company-contexts/{context_id}", response_model=ContextDTO)
def update_company_context(
    context_id: uuid.UUID,
    body: ContextPatch,
    actor: UserAccount = Depends(get_current_account),
    db: Session = Depends(get_db),
) -> ContextDTO:
    context = load_context(db, context_id, actor, write=True, action="information.edit")
    ensure_context_version(context, body.version)
    changed: list[str] = []
    for field in ("name", "website", "industry", "description"):
        value = getattr(body, field)
        if field in body.model_fields_set and value != getattr(context, field):
            setattr(context, field, value.strip() if isinstance(value, str) else value)
            changed.append(field)
    if "profile" in body.model_fields_set and body.profile is not None:
        profile = dict(context.profile or {})
        allowed = {"business_description", "mission", "vision", "background", "founded_year", "market_positioning", "differentiators", "growth"}
        supplied = {key: value for key, value in body.profile.items() if key in allowed}
        # _provenance is server-controlled: clients echo it back on save, but it is never read from input.
        unknown = set(body.profile) - allowed - {"_provenance"}
        if unknown:
            raise HTTPException(status_code=422, detail=f"Unsupported Company Information fields: {', '.join(sorted(unknown))}")
        provenance = dict(profile.get("_provenance", {}))
        for key, value in supplied.items():
            if key == "growth":
                try:
                    value = normalize_growth(value)
                except ValidationError as exc:
                    raise HTTPException(status_code=422, detail=exc.errors(include_url=False, include_context=False, include_input=False)) from exc
            elif isinstance(value, str):
                value = value.strip() or None
            if key == "founded_year" and value is not None and (not isinstance(value, int) or not 1000 <= value <= utc_now().year):
                raise HTTPException(status_code=422, detail="Founded year is outside the supported range")
            if profile.get(key) != value:
                if key == "growth" and value is None:
                    profile.pop(key, None)
                else:
                    profile[key] = value
                provenance[key] = "MANUAL"
                changed.append(f"profile.{key}")
        profile["_provenance"] = provenance
        context.profile = profile
    if changed:
        _audit(db, actor, context, "company_context.updated", details={"changed_fields": changed})
        _commit_mutation(db, context, actor, changed, "Updated Company Information")
    return _context_dto(context)


@router.get("/company-contexts/{context_id}/overview")
def company_context_overview(
    context_id: uuid.UUID,
    actor: UserAccount = Depends(get_current_account),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    context = load_context(db, context_id, actor)
    counts = {
        "offerings": db.scalar(select(CompanyOffering.id).where(CompanyOffering.company_context_id == context.id).limit(1)) is not None,
        "audiences": db.scalar(select(AudienceSegment.id).where(AudienceSegment.company_context_id == context.id).limit(1)) is not None,
        "locations": db.scalar(select(OperatingLocation.id).where(OperatingLocation.company_context_id == context.id).limit(1)) is not None,
        "markets": db.scalar(select(TargetMarket.id).where(TargetMarket.company_context_id == context.id).limit(1)) is not None,
        "documents": db.scalar(select(CompanyDocument.id).where(CompanyDocument.company_context_id == context.id).limit(1)) is not None,
        "sources": db.scalar(select(CompanyWebsiteSource.id).where(CompanyWebsiteSource.company_context_id == context.id).limit(1)) is not None,
    }
    profile = context.profile or {}
    growth = growth_readiness(profile)
    checklist = [
        {"key": "basics", "label": "Company basics", "complete": bool(context.name and (context.description or profile.get("business_description")) and context.industry)},
        {"key": "offerings", "label": "Products and services", "complete": counts["offerings"]},
        {"key": "audience", "label": "Target audience", "complete": counts["audiences"]},
        {"key": "sources", "label": "Company sources", "complete": counts["sources"]},
        {"key": "documents", "label": "Uploaded documents", "complete": counts["documents"]},
        {"key": "reader", "label": "Review Reader suggestions", "complete": (
            db.scalar(select(CompanyReaderRun.id).where(CompanyReaderRun.company_context_id == context.id).limit(1)) is not None
            and db.scalar(select(ReaderSuggestion.id).where(ReaderSuggestion.company_context_id == context.id,
                                                              ReaderSuggestion.status == "PENDING").limit(1)) is None
        )},
        {"key": "markets", "label": "Markets and locations", "complete": counts["locations"] or counts["markets"]},
        {"key": "growth_target", "label": "Ideal customer and buyers", "complete": growth["target"]["complete"]},
        {"key": "growth_message", "label": "Customer problems and why we win", "complete": growth["message"]["complete"]},
        {"key": "growth_proof", "label": "Customer proof with permission", "complete": growth["assets"]["proof_usable"] > 0},
        {"key": "growth_baseline", "label": "Current lead results", "complete": growth["baseline"]["recorded"]},
    ]
    complete_count = sum(bool(item["complete"]) for item in checklist)
    return {
        "context": context_summary(context),
        "checklist": checklist,
        "completed_steps": complete_count,
        "total_steps": len(checklist),
        "profile_completeness": round(complete_count * 100 / len(checklist)),
        "counts": counts,
        "growth_readiness": growth,
        "can_delete": False,
    }


@router.get("/me/preferences")
def get_preferences(actor: UserAccount = Depends(get_current_account), db: Session = Depends(get_db)) -> dict[str, Any]:
    row = db.get(UserPreference, actor.id)
    return {"active_company_context_id": (row.preferences or {}).get("active_company_context_id") if row else None,
            "preferences": row.preferences if row else {}}


@router.patch("/me/preferences")
def update_preferences(
    body: PreferencePatch,
    actor: UserAccount = Depends(get_current_account),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_context_feature(db, actor, "switch")
    context_id = body.active_company_context_id
    if context_id is not None:
        context = db.scalar(select(CompanyContext).where(
            CompanyContext.id == context_id, CompanyContext.owner_user_id == actor.id))
        if context is None:
            raise HTTPException(status_code=404, detail="Company Context not found")
    row = db.get(UserPreference, actor.id)
    if row is None:
        row = UserPreference(owner_user_id=actor.id, preferences={})
        db.add(row)
    preferences = dict(row.preferences or {})
    preferences["active_company_context_id"] = str(context_id) if context_id else None
    row.preferences = preferences
    row.updated_at = utc_now()
    db.add(AuditEvent(actor_user_id=actor.id, subject_owner_id=actor.id,
                      action="company_context.switched", entity_type="company_context",
                      entity_id=context_id))
    db.commit()
    return {"active_company_context_id": str(context_id) if context_id else None,
            "preferences": preferences}


def _list_children(db: Session, model: Any, context_id: uuid.UUID, actor: UserAccount, **filters):
    context = load_context(db, context_id, actor)
    statement = select(model).where(model.owner_user_id == context.owner_user_id,
                                    model.company_context_id == context.id)
    for key, value in filters.items():
        statement = statement.where(getattr(model, key) == value)
    return db.scalars(statement.order_by(model.created_at, model.id)).all()


@router.get("/company-contexts/{context_id}/offerings", response_model=list[OfferingDTO])
def list_offerings(context_id: uuid.UUID, offering_type: str | None = Query(default=None, pattern="^(PRODUCT|SERVICE)$"),
                   actor: UserAccount = Depends(get_current_account), db: Session = Depends(get_db)):
    return _list_children(db, CompanyOffering, context_id, actor, **({"offering_type": offering_type} if offering_type else {}))


@router.post("/company-contexts/{context_id}/offerings", response_model=OfferingDTO, status_code=201)
def create_offering(context_id: uuid.UUID, body: OfferingWrite,
                    actor: UserAccount = Depends(get_current_account), db: Session = Depends(get_db)):
    context = load_context(db, context_id, actor, write=True, action="offering.add")
    ensure_context_version(context, body.expected_context_version)
    item = CompanyOffering(owner_user_id=actor.id, company_context_id=context.id,
                           **body.model_dump(exclude={"expected_context_version"}))
    db.add(item)
    db.flush()
    _audit(db, actor, context, "company_context.offering_created", "company_offering", item.id)
    _commit_mutation(db, context, actor, [f"offering:{item.id}"], f"Added {item.offering_type.lower()}")
    return item


@router.patch("/company-contexts/{context_id}/offerings/{offering_id}", response_model=OfferingDTO)
def update_offering(context_id: uuid.UUID, offering_id: uuid.UUID, body: OfferingWrite,
                    actor: UserAccount = Depends(get_current_account), db: Session = Depends(get_db)):
    context = load_context(db, context_id, actor, write=True, action="offering.edit")
    ensure_context_version(context, body.expected_context_version)
    item = db.get(CompanyOffering, offering_id)
    _check_child_owner(item, context)
    for key, value in _check_patch_fields(body, ("offering_type", "name", "description", "attributes")).items():
        setattr(item, key, value.strip() if key == "name" else value)
    item.updated_at = utc_now()
    _audit(db, actor, context, "company_context.offering_updated", "company_offering", item.id)
    _commit_mutation(db, context, actor, [f"offering:{item.id}"], f"Updated {item.offering_type.lower()}")
    return item


@router.delete("/company-contexts/{context_id}/offerings/{offering_id}", status_code=204)
def delete_offering(context_id: uuid.UUID, offering_id: uuid.UUID,
                    expected_context_version: int = Query(gt=0),
                    actor: UserAccount = Depends(get_current_account), db: Session = Depends(get_db)) -> None:
    context = load_context(db, context_id, actor, write=True, action="offering.delete")
    ensure_context_version(context, expected_context_version)
    item = db.get(CompanyOffering, offering_id)
    _check_child_owner(item, context)
    kind = item.offering_type.lower()
    item_id = item.id
    db.delete(item)
    _audit(db, actor, context, "company_context.offering_deleted", "company_offering", item_id)
    _commit_mutation(db, context, actor, [f"offering:{item_id}"], f"Removed {kind}")


@router.get("/company-contexts/{context_id}/audience-segments", response_model=list[AudienceDTO])
def list_audiences(context_id: uuid.UUID, actor: UserAccount = Depends(get_current_account), db: Session = Depends(get_db)):
    return _list_children(db, AudienceSegment, context_id, actor)


@router.post("/company-contexts/{context_id}/audience-segments", response_model=AudienceDTO, status_code=201)
def create_audience(context_id: uuid.UUID, body: AudienceWrite,
                    actor: UserAccount = Depends(get_current_account), db: Session = Depends(get_db)):
    context = load_context(db, context_id, actor, write=True, action="audience.add")
    ensure_context_version(context, body.expected_context_version)
    values = body.model_dump(exclude={"expected_context_version"})
    values["name"] = values["name"].strip()
    item = AudienceSegment(owner_user_id=actor.id, company_context_id=context.id, **values)
    db.add(item); db.flush()
    _audit(db, actor, context, "company_context.audience_created", "audience_segment", item.id)
    _commit_mutation(db, context, actor, [f"audience:{item.id}"], "Added target audience segment")
    return item


@router.patch("/company-contexts/{context_id}/audience-segments/{segment_id}", response_model=AudienceDTO)
def update_audience(context_id: uuid.UUID, segment_id: uuid.UUID, body: AudienceWrite,
                    actor: UserAccount = Depends(get_current_account), db: Session = Depends(get_db)):
    context = load_context(db, context_id, actor, write=True, action="audience.edit")
    ensure_context_version(context, body.expected_context_version)
    item = db.get(AudienceSegment, segment_id); _check_child_owner(item, context)
    for key, value in _check_patch_fields(body, ("name", "customer_type", "industry", "country", "state", "city", "needs", "buying_factors", "target_roles")).items():
        setattr(item, key, value.strip() if key == "name" else value)
    item.updated_at = utc_now()
    _audit(db, actor, context, "company_context.audience_updated", "audience_segment", item.id)
    _commit_mutation(db, context, actor, [f"audience:{item.id}"], "Updated target audience segment")
    return item


@router.delete("/company-contexts/{context_id}/audience-segments/{segment_id}", status_code=204)
def delete_audience(context_id: uuid.UUID, segment_id: uuid.UUID, expected_context_version: int = Query(gt=0),
                    actor: UserAccount = Depends(get_current_account), db: Session = Depends(get_db)) -> None:
    context = load_context(db, context_id, actor, write=True, action="audience.delete"); ensure_context_version(context, expected_context_version)
    item = db.get(AudienceSegment, segment_id); _check_child_owner(item, context); item_id = item.id
    db.delete(item); _audit(db, actor, context, "company_context.audience_deleted", "audience_segment", item_id)
    _commit_mutation(db, context, actor, [f"audience:{item_id}"], "Removed target audience segment")


@router.get("/company-contexts/{context_id}/locations", response_model=list[LocationDTO])
def list_locations(context_id: uuid.UUID, actor: UserAccount = Depends(get_current_account), db: Session = Depends(get_db)):
    return _list_children(db, OperatingLocation, context_id, actor)


@router.post("/company-contexts/{context_id}/locations", response_model=LocationDTO, status_code=201)
def create_location(context_id: uuid.UUID, body: LocationWrite,
                    actor: UserAccount = Depends(get_current_account), db: Session = Depends(get_db)):
    context = load_context(db, context_id, actor, write=True, action="location.add"); ensure_context_version(context, body.expected_context_version)
    item = OperatingLocation(owner_user_id=actor.id, company_context_id=context.id,
                             **body.model_dump(exclude={"expected_context_version"}))
    item.country = item.country.strip()
    db.add(item); db.flush()
    _audit(db, actor, context, "company_context.location_created", "operating_location", item.id)
    _commit_mutation(db, context, actor, [f"location:{item.id}"], "Added operating location")
    return item


@router.patch("/company-contexts/{context_id}/locations/{location_id}", response_model=LocationDTO)
def update_location(context_id: uuid.UUID, location_id: uuid.UUID, body: LocationWrite,
                    actor: UserAccount = Depends(get_current_account), db: Session = Depends(get_db)):
    context = load_context(db, context_id, actor, write=True, action="location.edit"); ensure_context_version(context, body.expected_context_version)
    item = db.get(OperatingLocation, location_id); _check_child_owner(item, context)
    for key, value in _check_patch_fields(body, ("country", "state", "city", "notes", "latitude", "longitude")).items():
        setattr(item, key, value.strip() if key == "country" and value else value)
    item.updated_at = utc_now()
    _audit(db, actor, context, "company_context.location_updated", "operating_location", item.id)
    _commit_mutation(db, context, actor, [f"location:{item.id}"], "Updated operating location")
    return item


@router.delete("/company-contexts/{context_id}/locations/{location_id}", status_code=204)
def delete_location(context_id: uuid.UUID, location_id: uuid.UUID, expected_context_version: int = Query(gt=0),
                    actor: UserAccount = Depends(get_current_account), db: Session = Depends(get_db)) -> None:
    context = load_context(db, context_id, actor, write=True, action="location.delete"); ensure_context_version(context, expected_context_version)
    item = db.get(OperatingLocation, location_id); _check_child_owner(item, context); item_id = item.id
    db.delete(item); _audit(db, actor, context, "company_context.location_deleted", "operating_location", item_id)
    _commit_mutation(db, context, actor, [f"location:{item_id}"], "Removed operating location")


@router.get("/company-contexts/{context_id}/markets", response_model=list[MarketDTO])
def list_markets(context_id: uuid.UUID, actor: UserAccount = Depends(get_current_account), db: Session = Depends(get_db)):
    return _list_children(db, TargetMarket, context_id, actor)


@router.post("/company-contexts/{context_id}/markets", response_model=MarketDTO, status_code=201)
def create_market(context_id: uuid.UUID, body: MarketWrite,
                  actor: UserAccount = Depends(get_current_account), db: Session = Depends(get_db)):
    context = load_context(db, context_id, actor, write=True, action="market.add"); ensure_context_version(context, body.expected_context_version)
    item = TargetMarket(owner_user_id=actor.id, company_context_id=context.id,
                        **body.model_dump(exclude={"expected_context_version"}))
    item.name = item.name.strip()
    db.add(item); db.flush()
    _audit(db, actor, context, "company_context.market_created", "target_market", item.id)
    _commit_mutation(db, context, actor, [f"market:{item.id}"], "Added target market")
    return item


@router.patch("/company-contexts/{context_id}/markets/{market_id}", response_model=MarketDTO)
def update_market(context_id: uuid.UUID, market_id: uuid.UUID, body: MarketWrite,
                  actor: UserAccount = Depends(get_current_account), db: Session = Depends(get_db)):
    context = load_context(db, context_id, actor, write=True, action="market.edit"); ensure_context_version(context, body.expected_context_version)
    item = db.get(TargetMarket, market_id); _check_child_owner(item, context)
    for key, value in _check_patch_fields(body, ("name", "country", "state", "city", "notes", "latitude", "longitude")).items():
        setattr(item, key, value.strip() if key == "name" and value else value)
    item.updated_at = utc_now()
    _audit(db, actor, context, "company_context.market_updated", "target_market", item.id)
    _commit_mutation(db, context, actor, [f"market:{item.id}"], "Updated target market")
    return item


@router.delete("/company-contexts/{context_id}/markets/{market_id}", status_code=204)
def delete_market(context_id: uuid.UUID, market_id: uuid.UUID, expected_context_version: int = Query(gt=0),
                  actor: UserAccount = Depends(get_current_account), db: Session = Depends(get_db)) -> None:
    context = load_context(db, context_id, actor, write=True, action="market.delete"); ensure_context_version(context, expected_context_version)
    item = db.get(TargetMarket, market_id); _check_child_owner(item, context); item_id = item.id
    db.delete(item); _audit(db, actor, context, "company_context.market_deleted", "target_market", item_id)
    _commit_mutation(db, context, actor, [f"market:{item_id}"], "Removed target market")


@router.get("/company-contexts/{context_id}/documents", response_model=list[DocumentDTO])
def list_company_documents(context_id: uuid.UUID, actor: UserAccount = Depends(get_current_account), db: Session = Depends(get_db)):
    context = load_context(db, context_id, actor)
    rows = db.execute(select(CompanyDocument, FileAsset).join(FileAsset, FileAsset.id == CompanyDocument.file_asset_id)
                      .where(CompanyDocument.company_context_id == context.id,
                             CompanyDocument.owner_user_id == context.owner_user_id)
                      .order_by(CompanyDocument.created_at.desc())).all()
    return [_document_dto(doc, asset) for doc, asset in rows]


def _document_dto(document: CompanyDocument, asset: FileAsset) -> DocumentDTO:
    return DocumentDTO(id=document.id, file_asset_id=asset.id,
                       company_context_id=document.company_context_id,
                       filename=asset.original_filename, content_type=asset.content_type,
                       size_bytes=asset.size_bytes, processing_status=document.processing_status,
                       created_at=document.created_at,
                       download_url=f"/api/v1/documents/{asset.id}/download")


@router.post("/company-contexts/{context_id}/documents", response_model=DocumentDTO, status_code=201)
async def upload_company_document(
    context_id: uuid.UUID,
    file: UploadFile = File(...),
    expected_context_version: int = Query(gt=0),
    actor: UserAccount = Depends(get_current_account),
    db: Session = Depends(get_db),
) -> DocumentDTO:
    context = load_context(db, context_id, actor, write=True, action="document.upload"); ensure_context_version(context, expected_context_version)
    asset, document = await save_company_document(db, actor=actor, context=context, upload=file)
    stored_path = file_path(asset)
    try:
        _audit(db, actor, context, "company_context.document_uploaded", "company_document", document.id,
               {"file_asset_id": str(asset.id), "filename": asset.original_filename})
        append_revision(db, context, actor, changed_fields=["documents"], summary="Uploaded company document",
                        source_reference=f"file:{asset.id}")
        db.commit()
    except Exception:
        db.rollback()
        stored_path.unlink(missing_ok=True)
        raise
    db.refresh(document)
    db.refresh(asset)
    return _document_dto(document, asset)


@router.get("/documents/{file_id}", response_model=DocumentDTO)
def get_document(file_id: uuid.UUID, actor: UserAccount = Depends(get_current_account), db: Session = Depends(get_db)):
    asset = db.get(FileAsset, file_id)
    if asset is None or asset.category != "COMPANY_DOCUMENT" or asset.company_context_id is None:
        raise _not_found()
    context = load_context(db, asset.company_context_id, actor)
    if asset.owner_user_id != context.owner_user_id:
        raise _not_found()
    doc = db.scalar(select(CompanyDocument).where(CompanyDocument.file_asset_id == asset.id,
                                                    CompanyDocument.company_context_id == context.id))
    if doc is None:
        raise _not_found()
    return _document_dto(doc, asset)


@router.get("/documents/{file_id}/download")
def download_document(file_id: uuid.UUID, actor: UserAccount = Depends(get_current_account), db: Session = Depends(get_db)):
    asset = db.get(FileAsset, file_id)
    if asset is None or asset.category != "COMPANY_DOCUMENT" or asset.company_context_id is None:
        raise _not_found()
    context = load_context(db, asset.company_context_id, actor)
    if asset.owner_user_id != context.owner_user_id:
        raise _not_found()
    from app.api.v1.deps import has_feature_permission
    if asset.owner_user_id != actor.id:
        raise _not_found()
    if not all(has_feature_permission(db, actor, "files", action) for action in ("read", "download")):
        raise HTTPException(403, "File download permission required.")
    path = file_path(asset)
    if not path.is_file():
        raise _not_found()
    return FileResponse(path, media_type=asset.content_type or "application/octet-stream",
                        filename=asset.original_filename, headers={"X-Content-Type-Options": "nosniff"})


@router.post("/documents/{file_id}/reader-runs", response_model=ReaderRunDTO, status_code=201)
def read_company_document(file_id: uuid.UUID, actor: UserAccount = Depends(get_current_account),
                          db: Session = Depends(get_db), provider: ReaderProvider = Depends(get_reader_provider)):
    asset = db.get(FileAsset, file_id)
    if asset is None or asset.category != "COMPANY_DOCUMENT" or asset.company_context_id is None:
        raise _not_found()
    context = load_context(db, asset.company_context_id, actor, write=True)
    if asset.owner_user_id != context.owner_user_id:
        raise _not_found()
    document = db.scalar(select(CompanyDocument).where(
        CompanyDocument.file_asset_id == asset.id,
        CompanyDocument.owner_user_id == actor.id,
        CompanyDocument.company_context_id == context.id,
    ))
    if document is None:
        raise _not_found()
    text = extract_document_text(asset)
    document.processing_status = "PROCESSED" if text.strip() else "NO_TEXT"
    document.last_processed_at = utc_now()
    run = _make_reader_run(db, context, actor, "DOCUMENT", f"file:{asset.id}", text, provider)
    db.add(AuditEvent(actor_user_id=actor.id, subject_owner_id=actor.id,
                      action="company_context.document_read", entity_type="company_document", entity_id=document.id,
                      details={"provider_mode": provider.provider_mode, "suggestion_count": len(run.extraction_output)}))
    db.commit(); db.refresh(run)
    return _reader_run_dto(run)


@router.get("/company-contexts/{context_id}/sources", response_model=list[SourceDTO])
def list_website_sources(context_id: uuid.UUID, actor: UserAccount = Depends(get_current_account), db: Session = Depends(get_db)):
    return _list_children(db, CompanyWebsiteSource, context_id, actor)


@router.post("/company-contexts/{context_id}/sources", response_model=SourceDTO, status_code=201)
def add_website_source(context_id: uuid.UUID, body: WebsiteSourceCreate,
                       actor: UserAccount = Depends(get_current_account), db: Session = Depends(get_db)):
    context = load_context(db, context_id, actor, write=True, action="source.add"); ensure_context_version(context, body.expected_context_version)
    source = CompanyWebsiteSource(
        owner_user_id=actor.id, company_context_id=context.id,
        source_url=body.source_url,
        source_url_hash=hashlib.sha256(body.source_url.encode("utf-8")).hexdigest(),
        approval_user_id=actor.id,
        approved_at=utc_now(), status="NOT_CHECKED", created_at=utc_now(), updated_at=utc_now(),
    )
    db.add(source)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="This website source is already registered") from exc
    _audit(db, actor, context, "company_context.website_source_approved", "website_source", source.id,
           {"source_url": source.source_url})
    _commit_mutation(db, context, actor, ["website_sources"], "Added and approved website source",
                     f"website_source:{source.id}")
    return source


@router.get("/sources/{source_id}/checks", response_model=list[SourceCheckDTO])
def list_source_checks(source_id: uuid.UUID, actor: UserAccount = Depends(get_current_account), db: Session = Depends(get_db)):
    source = db.get(CompanyWebsiteSource, source_id)
    if source is None:
        raise _not_found()
    context = load_context(db, source.company_context_id, actor)
    if source.owner_user_id != context.owner_user_id:
        raise _not_found()
    return db.scalars(select(CompanySourceCheck).where(
        CompanySourceCheck.website_source_id == source.id,
        CompanySourceCheck.owner_user_id == context.owner_user_id,
    ).order_by(CompanySourceCheck.checked_at.desc())).all()


@router.post("/sources/{source_id}/check", response_model=SourceCheckDTO, status_code=201)
def check_website_source(source_id: uuid.UUID, body: SourceCheckRequest,
                         actor: UserAccount = Depends(get_current_account), db: Session = Depends(get_db)):
    source = db.get(CompanyWebsiteSource, source_id)
    if source is None:
        raise _not_found()
    context = load_context(db, source.company_context_id, actor, write=True)
    if source.owner_user_id != actor.id or source.approval_user_id is None:
        raise _not_found()
    ensure_context_version(context, body.expected_context_version)
    if body.content_text is not None:
        content = body.content_text.strip()[:200000]
        title, mode = None, "USER_SUPPLIED_CONTENT"
        check_status, error_code = ("AVAILABLE", None) if content else ("PARTIAL", "EMPTY_CONTENT")
    else:
        check_status, mode, title, content = check_approved_website(source.source_url)
        error_code = None if check_status in {"HEALTHY", "PARTIAL"} else "CHECK_UNAVAILABLE"
    check = CompanySourceCheck(
        owner_user_id=actor.id, company_context_id=context.id, website_source_id=source.id,
        status=check_status, adapter_mode=mode, page_title=title,
        content_text=content, error_code=error_code, checked_at=utc_now(),
    )
    source.status = check_status
    source.last_checked_at = check.checked_at
    source.updated_at = check.checked_at
    db.add(check); db.flush()
    _audit(db, actor, context, "company_context.website_source_checked", "website_source", source.id,
           {"status": check_status, "adapter_mode": mode})
    _commit_mutation(db, context, actor, ["website_sources"], "Checked approved website source",
                     f"website_source_check:{check.id}")
    return check


@router.post("/sources/{source_id}/reader-runs", response_model=ReaderRunDTO, status_code=201)
def read_website_source(source_id: uuid.UUID,
                        actor: UserAccount = Depends(get_current_account), db: Session = Depends(get_db),
                        provider: ReaderProvider = Depends(get_reader_provider)):
    source = db.get(CompanyWebsiteSource, source_id)
    if source is None:
        raise _not_found()
    context = load_context(db, source.company_context_id, actor, write=True)
    if source.owner_user_id != actor.id:
        raise _not_found()
    checked = db.scalar(select(CompanySourceCheck).where(
        CompanySourceCheck.website_source_id == source.id,
        CompanySourceCheck.owner_user_id == actor.id,
        CompanySourceCheck.status.in_(["HEALTHY", "AVAILABLE", "PARTIAL"]),
    ).order_by(CompanySourceCheck.checked_at.desc()))
    if checked is None or not checked.content_text:
        raise HTTPException(status_code=409, detail="Check this approved source and collect content before running Reader")
    run = _make_reader_run(db, context, actor, "WEBSITE", f"website_source:{source.id}#check:{checked.id}", checked.content_text, provider)
    db.add(AuditEvent(actor_user_id=actor.id, subject_owner_id=actor.id,
                      action="company_context.website_source_read", entity_type="website_source", entity_id=source.id,
                      details={"provider_mode": provider.provider_mode, "suggestion_count": len(run.extraction_output)}))
    db.commit(); db.refresh(run)
    return _reader_run_dto(run)


def _make_reader_run(db: Session, context: CompanyContext, actor: UserAccount,
                     source_kind: str, source_reference: str, content: str,
                     provider: ReaderProvider) -> CompanyReaderRun:
    extracted = provider.extract(content[:200000])
    run = CompanyReaderRun(
        owner_user_id=actor.id, company_context_id=context.id,
        source_kind=source_kind, source_reference=source_reference,
        provider_mode=provider.provider_mode,
        extraction_output=[{"target_kind": item.target_kind, "field_path": item.field_path,
                            "proposed_value": item.proposed_value, "evidence": item.evidence,
                            "confidence": item.confidence} for item in extracted],
        status="SUGGESTIONS_READY" if extracted else "COMPLETED_NO_SUGGESTIONS",
        created_at=utc_now(),
    )
    db.add(run); db.flush()
    for item in extracted:
        if item.target_kind == "context":
            if item.field_path not in {"name", "website", "industry", "description", "profile.business_description", "profile.mission", "profile.vision", "profile.background", "profile.founded_year", "profile.market_positioning", "profile.differentiators"}:
                continue
            if item.field_path == "name":
                current = context.name
            elif item.field_path == "website":
                current = context.website
            elif item.field_path == "industry":
                current = context.industry
            elif item.field_path == "description":
                current = context.description
            else:
                current = (context.profile or {}).get(item.field_path.split(".", 1)[1])
        else:
            current = None
        db.add(ReaderSuggestion(
            owner_user_id=actor.id, company_context_id=context.id, reader_run_id=run.id,
            source_reference=source_reference, target_kind=item.target_kind,
            field_path=item.field_path, proposed_value=item.proposed_value,
            current_value=current, evidence=item.evidence, confidence=item.confidence,
            status="PENDING", created_at=run.created_at,
        ))
    return run


def _reader_run_dto(run: CompanyReaderRun) -> ReaderRunDTO:
    return ReaderRunDTO(id=run.id, source_kind=run.source_kind,
                        source_reference=run.source_reference, provider_mode=run.provider_mode,
                        extraction_output=run.extraction_output or [], status=run.status,
                        created_at=run.created_at, suggestion_count=len(run.extraction_output or []))


@router.get("/company-contexts/{context_id}/reader-suggestions", response_model=list[SuggestionDTO])
def list_reader_suggestions(context_id: uuid.UUID, review_status: str | None = Query(default=None, pattern="^(PENDING|ACCEPTED|REJECTED)$"),
                            actor: UserAccount = Depends(get_current_account), db: Session = Depends(get_db)):
    context = load_context(db, context_id, actor)
    statement = select(ReaderSuggestion).where(
        ReaderSuggestion.company_context_id == context.id,
        ReaderSuggestion.owner_user_id == context.owner_user_id,
    )
    if review_status:
        statement = statement.where(ReaderSuggestion.status == review_status)
    rows = db.scalars(statement.order_by(ReaderSuggestion.created_at.desc())).all()
    return [serialize_suggestion(db, context, item) for item in rows]


def _pending_suggestions(db: Session, context: CompanyContext, requests: list[Any]) -> list[tuple[ReaderSuggestion, Any]]:
    rows: list[tuple[ReaderSuggestion, Any]] = []
    for request in requests:
        item = db.get(ReaderSuggestion, request.suggestion_id)
        if item is None or item.company_context_id != context.id or item.owner_user_id != context.owner_user_id:
            raise _not_found()
        if item.status != "PENDING":
            raise HTTPException(status_code=409, detail=f"Suggestion {item.id} is no longer pending")
        rows.append((item, request))
    return rows


@router.post("/company-contexts/{context_id}/reader-suggestions/bulk-preview")
def preview_bulk_decision(context_id: uuid.UUID, body: BulkSuggestionRequest,
                          actor: UserAccount = Depends(get_current_account), db: Session = Depends(get_db)):
    context = load_context(db, context_id, actor, write=True)
    ensure_context_version(context, body.expected_context_version)
    rows = _pending_suggestions(db, context, body.decisions)
    accepted = [(item, decision) for item, decision in rows if decision.decision == "ACCEPT"]
    fields: set[tuple[str, str, str | None]] = set()
    duplicates: list[str] = []
    for item, _ in accepted:
        # Multiple create suggestions intentionally share the same operation path;
        # each creates a distinct child record and is not a duplicate field write.
        if item.field_path == "create":
            continue
        key = (item.target_kind, item.field_path, str(item.target_id) if item.target_id else None)
        if key in fields:
            duplicates.append(str(item.id))
        fields.add(key)
    return {
        "context_id": context.id,
        "context_version": context.version,
        "items": [serialize_suggestion(db, context, item) | {"decision": decision.decision,
                    "replace_existing": decision.replace_existing} for item, decision in rows],
        "conflicts": [str(item.id) for item, decision in accepted
                      if suggestion_has_conflict(db, context, item) and not decision.replace_existing],
        "duplicate_targets": duplicates,
        "preview_only": True,
    }


def _decide_suggestion(db: Session, context: CompanyContext, actor: UserAccount,
                       item: ReaderSuggestion, decision: str, replace_existing: bool) -> list[str]:
    item.reviewer_user_id = actor.id
    item.reviewed_at = utc_now()
    if decision == "REJECT":
        item.status = "REJECTED"
        return []
    if suggestion_has_conflict(db, context, item) and not replace_existing:
        raise HTTPException(status_code=409, detail={
            "message": "The proposed field already has a value. Compare both values and explicitly choose Replace to continue.",
            "existing_value": current_suggestion_value(db, context, item),
            "proposed_value": item.proposed_value,
            "suggestion_id": str(item.id),
        })
    action = "information.edit" if item.target_kind == "context" else f"{item.target_kind}.add"
    require_context_feature(db, actor, action)
    changed = apply_suggestion(db, context, item)
    item.status = "ACCEPTED"
    return changed


@router.post("/reader-suggestions/{suggestion_id}/decision", response_model=SuggestionDTO)
def decide_reader_suggestion(suggestion_id: uuid.UUID, body: SuggestionDecision,
                              actor: UserAccount = Depends(get_current_account), db: Session = Depends(get_db)):
    item = db.get(ReaderSuggestion, suggestion_id)
    if item is None:
        raise _not_found()
    context = load_context(db, item.company_context_id, actor, write=True)
    require_context_feature(db, actor, "review")
    ensure_context_version(context, body.expected_context_version)
    if item.owner_user_id != context.owner_user_id or item.status != "PENDING":
        raise HTTPException(status_code=409, detail="Suggestion is not pending for this Company Context")
    changed = _decide_suggestion(db, context, actor, item, body.decision, body.replace_existing)
    _audit(db, actor, context, f"reader_suggestion.{body.decision.lower()}", "reader_suggestion", item.id,
           {"source_reference": item.source_reference, "field_path": item.field_path})
    if changed:
        append_revision(db, context, actor, changed_fields=[f"reader:{field}" for field in changed],
                        summary="Accepted Reader suggestion", source_reference=item.source_reference)
    db.commit(); db.refresh(item)
    return serialize_suggestion(db, context, item)


@router.post("/company-contexts/{context_id}/reader-suggestions/bulk-decision")
def decide_reader_suggestions_bulk(context_id: uuid.UUID, body: BulkSuggestionRequest,
                                   actor: UserAccount = Depends(get_current_account), db: Session = Depends(get_db)):
    context = load_context(db, context_id, actor, write=True)
    require_context_feature(db, actor, "review")
    ensure_context_version(context, body.expected_context_version)
    rows = _pending_suggestions(db, context, body.decisions)
    accepted = [(item, decision) for item, decision in rows if decision.decision == "ACCEPT"]
    targets: set[tuple[str, str, str | None]] = set()
    for item, decision in accepted:
        # Each accepted create suggestion becomes a separate child record.
        if item.field_path == "create":
            continue
        key = (item.target_kind, item.field_path, str(item.target_id) if item.target_id else None)
        if key in targets:
            raise HTTPException(status_code=409, detail="Bulk review contains duplicate target fields")
        targets.add(key)
        if suggestion_has_conflict(db, context, item) and not decision.replace_existing:
            raise HTTPException(status_code=409, detail={
                "message": "Bulk review includes unresolved existing-value conflicts; no decisions were applied.",
                "conflicts": [str(candidate.id) for candidate, choice in accepted
                              if suggestion_has_conflict(db, context, candidate) and not choice.replace_existing],
            })
    changed: list[str] = []
    for item, choice in rows:
        changed.extend(_decide_suggestion(db, context, actor, item, choice.decision, choice.replace_existing))
        _audit(db, actor, context, f"reader_suggestion.{choice.decision.lower()}",
               "reader_suggestion", item.id, {"source_reference": item.source_reference})
    if changed:
        sources = sorted({item.source_reference for item, choice in rows if choice.decision == "ACCEPT"})
        append_revision(db, context, actor, changed_fields=[f"reader:{field}" for field in changed],
                        summary=f"Accepted {len(accepted)} Reader suggestion(s)",
                        source_reference=";".join(sources)[:300])
    db.commit()
    return {"accepted": sum(choice.decision == "ACCEPT" for _, choice in rows),
            "rejected": sum(choice.decision == "REJECT" for _, choice in rows),
            "context_version": context.version,
            "suggestions": [serialize_suggestion(db, context, item) for item, _ in rows]}


@router.get("/company-contexts/{context_id}/revisions")
def list_context_revisions(context_id: uuid.UUID, actor: UserAccount = Depends(get_current_account), db: Session = Depends(get_db)):
    context = load_context(db, context_id, actor)
    rows = db.scalars(select(CompanyContextRevision).where(
        CompanyContextRevision.company_context_id == context.id,
        CompanyContextRevision.owner_user_id == context.owner_user_id,
    ).order_by(CompanyContextRevision.revision.desc())).all()
    return [{"id": item.id, "revision": item.revision,
             "changed_fields": (item.snapshot or {}).get("_meta", {}).get("changed_fields", []),
             "change_summary": (item.snapshot or {}).get("_meta", {}).get("change_summary", ""),
             "source_reference": (item.snapshot or {}).get("_meta", {}).get("source_reference"),
             "changed_by_user_id": item.changed_by_user_id, "created_at": item.created_at}
            for item in rows]


@router.get("/company-contexts/{context_id}/revisions/{revision_number:int}")
def get_context_revision(context_id: uuid.UUID, revision_number: int,
                         actor: UserAccount = Depends(get_current_account), db: Session = Depends(get_db)):
    context = load_context(db, context_id, actor)
    item = db.scalar(select(CompanyContextRevision).where(
        CompanyContextRevision.company_context_id == context.id,
        CompanyContextRevision.owner_user_id == context.owner_user_id,
        CompanyContextRevision.revision == revision_number,
    ))
    if item is None:
        raise _not_found()
    return {"id": item.id, "revision": item.revision, "snapshot": item.snapshot,
            "changed_by_user_id": item.changed_by_user_id, "created_at": item.created_at}


@router.get("/company-contexts/{context_id}/revisions/compare")
def compare_context_revisions(context_id: uuid.UUID, from_revision: int = Query(gt=0), to_revision: int = Query(gt=0),
                              actor: UserAccount = Depends(get_current_account), db: Session = Depends(get_db)):
    context = load_context(db, context_id, actor)
    left = db.scalar(select(CompanyContextRevision).where(CompanyContextRevision.company_context_id == context.id,
                                                          CompanyContextRevision.revision == from_revision))
    right = db.scalar(select(CompanyContextRevision).where(CompanyContextRevision.company_context_id == context.id,
                                                           CompanyContextRevision.revision == to_revision))
    if left is None or right is None:
        raise _not_found()
    changes: list[dict[str, Any]] = []

    def walk(a: Any, b: Any, path: str) -> None:
        if isinstance(a, dict) and isinstance(b, dict):
            for key in sorted(set(a) | set(b)):
                if key == "_meta":
                    continue
                walk(a.get(key), b.get(key), f"{path}.{key}" if path else key)
        elif a != b:
            changes.append({"field": path, "from": a, "to": b})

    walk(left.snapshot, right.snapshot, "")
    return {"from_revision": from_revision, "to_revision": to_revision, "changes": changes}


@router.post("/company-contexts/{context_id}/restore")
def restore_context_revision(context_id: uuid.UUID, body: RevisionRestoreRequest,
                             actor: UserAccount = Depends(get_current_account), db: Session = Depends(get_db)):
    context = db.get(CompanyContext, context_id)
    if context is None:
        raise _not_found()
    if context.owner_user_id == actor.id:
        require_context_feature(db, actor, "restore")
    else:
        if actor.user_role != "SUPER_ADMIN":
            raise _not_found()
        authorize_owner_access(db, actor=actor, target_owner_id=context.owner_user_id,
                               scope="company_context:restore", entity_type="company_context", entity_id=context.id)
    ensure_context_version(context, body.expected_context_version)
    previous = db.scalar(select(CompanyContextRevision).where(
        CompanyContextRevision.company_context_id == context.id,
        CompanyContextRevision.owner_user_id == context.owner_user_id,
        CompanyContextRevision.revision == body.source_revision,
    ))
    if previous is None:
        raise _not_found()
    restore_snapshot(db, context, actor, previous.snapshot, body.source_revision)
    _audit(db, actor, context, "company_context.revision_restored", details={"source_revision": body.source_revision})
    db.commit(); db.refresh(context)
    return {"context": _context_dto(context), "restored_from_revision": body.source_revision,
            "new_revision": context.version}
