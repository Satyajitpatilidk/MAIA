"""Owner-private Competitor Directory and Competitor Profile APIs (Phase 3A)."""
from __future__ import annotations

import uuid
import re
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.api.v1.competitor_schemas import (
    CompetitorCreate,
    CompetitorOfferingWrite,
    CompetitorPatch,
)
from app.api.v1.deps import CurrentUserAccount
from app.db.revision13.base import utc_now
from app.db.revision13.models import (
    AuditEvent,
    Competitor,
    CompetitorEvidence,
    CompetitorLinkedInAnalysis,
    DiscoveryCandidate,
    DiscoveryCandidateDecision,
    UserAccount,
)
from app.db.session import get_db
from app.modules.competitors.linkedin_profiles import normalize as normalize_linkedin
from app.modules.competitors.service import (
    COMPETITOR_PROFILE_FIELDS,
    build_competitor_profile_detail,
    check_duplicate_competitor,
    ensure_owned_context,
    filter_and_sort_competitors,
    load_competitor_for_read,
    load_competitor_for_write,
    normalize_competitor_key,
    normalize_website_url,
    require_competitor_feature,
    serialize_competitor,
    serialize_evidence,
)
from app.modules.competitors.discovery_provider import (
    ProviderNotConfiguredError,
    ProviderUnavailableError,
    search_instagram_accounts,
)
from app.modules.files.storage import get_file_storage

router = APIRouter(prefix="/api/v1/competitors", tags=["Competitor Directory"])


def _merge_competitor_profile(incoming: dict[str, Any], existing: dict[str, Any] | None = None) -> dict[str, Any]:
    unknown = set(incoming) - COMPETITOR_PROFILE_FIELDS
    if unknown:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported Competitor Information fields: {', '.join(sorted(unknown))}",
        )
    profile = dict(existing or {})
    provenance = dict(profile.get("_provenance", {}))
    for key, value in incoming.items():
        if isinstance(value, str):
            value = value.strip() or None
        if key == "linkedin_company_url" and value is not None:
            value = normalize_linkedin(value)
            if not value:
                raise HTTPException(422, "Use a company page such as https://www.linkedin.com/company/example/")
        if key == "instagram_username" and value is not None:
            if not isinstance(value, str):
                raise HTTPException(status_code=422, detail="Instagram username must be text")
            value = value.removeprefix("@").strip()
            if not re.fullmatch(r"[A-Za-z0-9._]{1,30}", value):
                raise HTTPException(status_code=422, detail="Enter a valid Instagram username")
        if key == "founded_year" and value is not None and (not isinstance(value, int) or not 1000 <= value <= utc_now().year):
            raise HTTPException(status_code=422, detail="Founded year is outside the supported range")
        if profile.get(key) != value:
            profile[key] = value
            provenance[key] = "MANUAL"
    profile["_provenance"] = provenance
    return profile


def _audit(
    db: Session,
    actor: UserAccount,
    row: Competitor,
    action: str,
    details: dict[str, Any] | None = None,
) -> None:
    db.add(
        AuditEvent(
            actor_user_id=actor.id,
            subject_owner_id=row.owner_user_id,
            action=action,
            entity_type="competitor",
            entity_id=row.id,
            details=details,
        )
    )


@router.get("")
def list_competitors(
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
    company_context_id: uuid.UUID | None = None,
    search: str | None = Query(default=None, max_length=240),
    classification: str | None = Query(default=None, max_length=20),
    geographic_tier: str | None = Query(default=None, max_length=20),
    industry: str | None = Query(default=None, max_length=200),
    location: str | None = Query(default=None, max_length=200),
    product: str | None = Query(default=None, max_length=200),
) -> list[dict[str, Any]]:
    require_competitor_feature(db, actor, "read")
    if company_context_id is not None:
        ensure_owned_context(db, actor.id, company_context_id)
    result = filter_and_sort_competitors(
        db,
        owner_user_id=actor.id,
        company_context_id=company_context_id,
        search=search,
        classification=classification,
        geographic_tier=geographic_tier,
        industry=industry,
        location_query=location,
        product=product,
        approval_status="APPROVED",
        page=1,
        page_size=200,
    )
    return result["items"]


@router.get("/directory")
def list_competitor_directory(
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
    company_context_id: uuid.UUID | None = None,
    search: str | None = Query(default=None, max_length=240),
    classification: str | None = Query(default=None, max_length=20),
    geographic_tier: str | None = Query(default=None, max_length=20),
    industry: str | None = Query(default=None, max_length=200),
    location: str | None = Query(default=None, max_length=200),
    product: str | None = Query(default=None, max_length=200),
    sort_by: str = Query(default="name", pattern="^(name|created_at|approved_at|last_researched_at|classification|geographic_tier)$"),
    sort_dir: str = Query(default="asc", pattern="^(asc|desc)$"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> dict[str, Any]:
    require_competitor_feature(db, actor, "read")
    if company_context_id is not None:
        ensure_owned_context(db, actor.id, company_context_id)
    return filter_and_sort_competitors(
        db,
        owner_user_id=actor.id,
        company_context_id=company_context_id,
        search=search,
        classification=classification,
        geographic_tier=geographic_tier,
        industry=industry,
        location_query=location,
        product=product,
        approval_status="APPROVED",
        sort_by=sort_by,
        sort_dir=sort_dir,
        page=page,
        page_size=page_size,
    )


@router.post("", status_code=status.HTTP_201_CREATED)
def create_competitor(
    body: CompetitorCreate,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_competitor_feature(db, actor, "create")
    ensure_owned_context(db, actor.id, body.company_context_id)
    website = normalize_website_url(body.website)
    normalized_key = normalize_competitor_key(body.name, website)
    duplicate = check_duplicate_competitor(
        db,
        owner_user_id=actor.id,
        normalized_key=normalized_key,
    )
    if duplicate is not None:
        raise HTTPException(
            status_code=409,
            detail=f"Competitor '{duplicate.name}' already exists in your directory for this website or normalized name.",
        )

    now = utc_now()
    row = Competitor(
        owner_user_id=actor.id,
        company_context_id=body.company_context_id,
        name=body.name,
        website=website,
        description=body.description.strip() if body.description else None,
        profile=_merge_competitor_profile(body.profile),
        status=body.status,
        approval_status="APPROVED",
        classification=body.classification,
        geographic_tier=body.geographic_tier,
        location=body.location,
        industry=body.industry.strip() if body.industry else None,
        product_service_overlap=list(body.product_service_overlap or []),
        products_services=[],
        classification_reason=body.classification_reason.strip() if body.classification_reason else None,
        normalized_key=normalized_key,
        is_simulated=False,
        approved_at=now,
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    db.flush()
    _audit(db, actor, row, "competitor.created")
    db.commit()
    db.refresh(row)
    return serialize_competitor(row)


@router.get("/{competitor_id}")
def get_competitor(
    competitor_id: uuid.UUID,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    row = load_competitor_for_read(db, competitor_id, actor)
    return serialize_competitor(row)


@router.get("/{competitor_id}/profile")
def get_competitor_profile(
    competitor_id: uuid.UUID,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    row = load_competitor_for_read(db, competitor_id, actor)
    detail = build_competitor_profile_detail(db, row)
    evidence = [e for e in detail["sources_evidence"]["evidence"] if e["provider_mode"] == "WEBSITE"]
    detail["website_quotes"] = {field: [e for e in evidence if e["title"] == field]
                                 for field in ("pricing", "target_audience", "marketing", "customer_proof", "social_media")}
    if row.owner_user_id == actor.id:
        from app.modules.competitors.explorer import store
        with store(f"{actor.id}/{row.id}/{row.website or ''}") as (state, _):
            pages = [p["url"] for p in state["pages"].values() if p["versions"]]
            detail["website_history"] = state["history"][:50]
            if pages:
                detail["website_analysis"].update(researched=True, status="COLLECTED", pages=pages,
                    note="Open Website Explorer for locally saved pages, evidence and analysis.")
    return detail


@router.post("/{competitor_id}/instagram-suggestions")
def suggest_competitor_instagram_accounts(
    competitor_id: uuid.UUID,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    competitor = db.scalar(select(Competitor).where(
        Competitor.id == competitor_id, Competitor.owner_user_id == actor.id
    ))
    if competitor is None:
        raise HTTPException(404, "Competitor not found")
    require_competitor_feature(db, actor, "read")
    try:
        items = search_instagram_accounts(
            company_name=competitor.name,
            website=competitor.website,
            location=competitor.location,
        )
    except ProviderNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail="Public account search is not configured. Enter an Instagram username manually.") from exc
    except ProviderUnavailableError as exc:
        raise HTTPException(status_code=503, detail="Public account search is unavailable. Enter an Instagram username manually.") from exc
    return {"provider_mode": "EXA", "items": items}


@router.patch("/{competitor_id}")
def patch_competitor(
    competitor_id: uuid.UUID,
    body: CompetitorPatch,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    row = load_competitor_for_write(db, competitor_id, actor)
    changes = body.model_dump(exclude_unset=True)
    profile_updated = False
    if "company_context_id" in changes:
        ensure_owned_context(db, actor.id, changes["company_context_id"])

    if "website" in changes:
        changes["website"] = normalize_website_url(changes["website"])

    if "profile" in changes and changes["profile"] is not None:
        incoming_profile = changes.pop("profile")
        row.profile = _merge_competitor_profile(incoming_profile, row.profile)
        profile_updated = True

    new_name = changes.get("name", row.name)
    new_website = changes.get("website", row.website)
    new_key = normalize_competitor_key(new_name, new_website)
    if new_key != row.normalized_key:
        duplicate = check_duplicate_competitor(
            db,
            owner_user_id=actor.id,
            normalized_key=new_key,
            exclude_competitor_id=row.id,
        )
        if duplicate is not None:
            raise HTTPException(
                status_code=409,
                detail=f"Competitor '{duplicate.name}' already exists in your directory for this website or normalized name.",
            )
        row.normalized_key = new_key

    for key, value in changes.items():
        if isinstance(value, str) and key in {"description", "industry", "classification_reason"}:
            value = value.strip() or None
        setattr(row, key, value)
    row.updated_at = utc_now()
    changed_fields = set(changes)
    if profile_updated:
        changed_fields.add("profile")
    _audit(db, actor, row, "competitor.updated", details={"changed_fields": sorted(changed_fields)})
    db.commit()
    db.refresh(row)
    return serialize_competitor(row)


@router.get("/{competitor_id}/offerings")
def list_competitor_offerings(
    competitor_id: uuid.UUID,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    row = load_competitor_for_read(db, competitor_id, actor)
    return list(row.products_services or [])


@router.post("/{competitor_id}/offerings", status_code=status.HTTP_201_CREATED)
def add_competitor_offering(
    competitor_id: uuid.UUID,
    body: CompetitorOfferingWrite,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    row = load_competitor_for_write(db, competitor_id, actor)
    offerings = list(row.products_services or [])
    item = {
        "id": str(uuid.uuid4()),
        "offering_type": body.offering_type,
        "name": body.name,
        "description": body.description.strip() if body.description else None,
        "source": "MANUAL",
    }
    offerings.append(item)
    row.products_services = offerings
    row.updated_at = utc_now()
    _audit(db, actor, row, "competitor.offering_added", details={"offering_id": item["id"]})
    db.commit()
    return item


@router.patch("/{competitor_id}/offerings/{offering_id}")
def update_competitor_offering(
    competitor_id: uuid.UUID,
    offering_id: str,
    body: CompetitorOfferingWrite,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    row = load_competitor_for_write(db, competitor_id, actor)
    offerings = list(row.products_services or [])
    for index, existing in enumerate(offerings):
        if existing.get("id") == offering_id:
            updated = {
                "id": offering_id,
                "offering_type": body.offering_type,
                "name": body.name,
                "description": body.description.strip() if body.description else None,
                "source": "MANUAL",
            }
            offerings[index] = updated
            row.products_services = offerings
            row.updated_at = utc_now()
            _audit(db, actor, row, "competitor.offering_updated", details={"offering_id": offering_id})
            db.commit()
            return updated
    raise HTTPException(status_code=404, detail="Competitor offering not found")


@router.delete("/{competitor_id}/offerings/{offering_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_competitor_offering(
    competitor_id: uuid.UUID,
    offering_id: str,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> Response:
    row = load_competitor_for_write(db, competitor_id, actor)
    offerings = list(row.products_services or [])
    filtered = [item for item in offerings if item.get("id") != offering_id]
    if len(filtered) == len(offerings):
        raise HTTPException(status_code=404, detail="Competitor offering not found")
    row.products_services = filtered
    row.updated_at = utc_now()
    _audit(db, actor, row, "competitor.offering_deleted", details={"offering_id": offering_id})
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{competitor_id}/evidence")
def list_competitor_evidence(
    competitor_id: uuid.UUID,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    row = load_competitor_for_read(db, competitor_id, actor)
    ev_rows = db.scalars(
        select(CompetitorEvidence)
        .where(
            CompetitorEvidence.owner_user_id == row.owner_user_id,
            CompetitorEvidence.competitor_id == row.id,
        )
        .order_by(CompetitorEvidence.captured_at.desc())
    ).all()
    return [serialize_evidence(item) for item in ev_rows]


@router.delete("/{competitor_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_competitor(
    competitor_id: uuid.UUID,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> Response:
    row = load_competitor_for_write(db, competitor_id, actor)
    analyses = db.scalars(select(CompetitorLinkedInAnalysis).where(
        CompetitorLinkedInAnalysis.owner_user_id == actor.id,
        CompetitorLinkedInAnalysis.competitor_id == row.id,
    )).all()
    image_keys = [image["storage_key"] for analysis in analyses for image in (analysis.images or [])]
    for analysis in analyses:
        db.delete(analysis)
    _audit(db, actor, row, "competitor.deleted")
    db.execute(
        update(DiscoveryCandidate)
        .where(
            DiscoveryCandidate.owner_user_id == row.owner_user_id,
            DiscoveryCandidate.competitor_id == row.id,
        )
        .values(competitor_id=None)
    )
    db.execute(
        update(DiscoveryCandidateDecision)
        .where(
            DiscoveryCandidateDecision.owner_user_id == row.owner_user_id,
            DiscoveryCandidateDecision.competitor_id == row.id,
        )
        .values(competitor_id=None)
    )
    db.delete(row)
    db.commit()
    storage = get_file_storage()
    for key in image_keys:
        storage.delete(key)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
