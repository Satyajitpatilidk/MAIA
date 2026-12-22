"""Competitor Discovery configuration, session lifecycle, candidate review, and crawl-URL approvals (Phase 3B)."""
from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.v1.competitor_schemas import (
    BulkCandidateDecisionRequest,
    CandidateDecisionRequest,
    DiscoveryRunRequest,
    DiscoverySessionCreate,
    FocusAreaDecisionRequest,
    SourceUrlApprovalCreate,
)
from app.api.v1.deps import CurrentUserAccount
from app.core.config import get_settings
from app.db.revision13.base import utc_now
from app.db.revision13.models import (
    AuditEvent,
    CompanyDocument,
    CompanyOffering,
    CompanyWebsiteSource,
    Competitor,
    DiscoveryCandidate,
    DiscoveryCandidateEvidence,
    DiscoverySession,
    SourceUrlApproval,
)
from app.db.session import get_db
from app.modules.competitors.discovery_provider import (
    CompetitorDiscoveryProvider,
    GEOGRAPHIC_TIERS,
    RESEARCH_FOCUS_CATALOG,
    get_provider_availability,
    resolve_discovery_provider,
)
from app.modules.integrations.instagram import (
    has_static_instagram_credentials,
    instagram_oauth_setup_error,
)
from app.modules.competitors.service import (
    apply_candidate_decision,
    ensure_owned_context,
    execute_discovery_session,
    list_available_discovery_sources,
    load_competitor_for_write,
    normalize_competitor_key,
    normalize_url_and_hash,
    normalize_website_url,
    require_competitor_feature,
    serialize_candidate,
    serialize_competitor,
    serialize_session_detail,
    serialize_session_summary,
    serialize_url_approval,
)

router = APIRouter(prefix="/api/v1", tags=["Competitor Discovery"])
def get_discovery_provider() -> CompetitorDiscoveryProvider:
    return resolve_discovery_provider()


@router.get("/competitor-discovery/providers/status")
def discovery_provider_status(
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    availability = get_provider_availability()
    settings = get_settings()
    oauth_configured = instagram_oauth_setup_error(settings) is None
    from app.modules.identity.keyring import instagram_source
    connection, effective, _ = instagram_source(db, settings)
    available = connection is not None or has_static_instagram_credentials(effective)
    availability["providers"]["meta_instagram"] = {
        "status": "AVAILABLE" if available else "AUTHORIZATION_REQUIRED" if oauth_configured else "NOT_CONFIGURED",
        "configured": available or oauth_configured,
        "is_simulated": False,
    }
    availability["supported_tiers"] = list(GEOGRAPHIC_TIERS)
    availability["research_focus_options"] = list(RESEARCH_FOCUS_CATALOG)
    return availability


@router.get("/competitor-discovery/available-sources")
def discovery_available_sources(
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
    company_context_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    require_competitor_feature(db, actor, "discover")
    return list_available_discovery_sources(
        db,
        owner_user_id=actor.id,
        company_context_id=company_context_id,
    )


@router.get("/competitor-discovery-sessions")
def list_discovery_sessions(
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    require_competitor_feature(db, actor, "discover")
    rows = db.scalars(
        select(DiscoverySession)
        .where(DiscoverySession.owner_user_id == actor.id)
        .order_by(DiscoverySession.created_at.desc())
    ).all()
    return [serialize_session_summary(db, row) for row in rows]


@router.post("/competitor-discovery-sessions", status_code=status.HTTP_201_CREATED)
def create_discovery_session(
    body: DiscoverySessionCreate,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
    provider: CompetitorDiscoveryProvider = Depends(get_discovery_provider),
) -> dict[str, Any]:
    require_competitor_feature(db, actor, "discover")
    context = ensure_owned_context(db, actor.id, body.company_context_id)

    if context is not None:
        seed_name = (body.seed_company_name or context.name).strip()
        seed_website = normalize_website_url(body.seed_website) or normalize_website_url(context.website)
        seed_industry = (body.industry or context.industry or "").strip() or None
        seed_description = (body.description or context.description or "").strip() or None
        context_offerings = db.scalars(
            select(CompanyOffering).where(
                CompanyOffering.owner_user_id == actor.id,
                CompanyOffering.company_context_id == context.id,
            )
        ).all()
        if body.selected_product_ids is None:
            offerings = [item.name for item in context_offerings]
            scoped_offerings = context_offerings
            selected_products: list[str] = []
        else:
            products_by_id = {
                item.id: item
                for item in context_offerings
                if item.offering_type == "PRODUCT"
            }
            invalid_ids = set(body.selected_product_ids) - set(products_by_id)
            if invalid_ids:
                raise HTTPException(status_code=422, detail="Selected products must belong to the saved Company Context.")
            selected_products = list(dict.fromkeys(products_by_id[item_id].name for item_id in body.selected_product_ids))
            offerings = selected_products
            scoped_offerings = list(dict.fromkeys(products_by_id[item_id] for item_id in body.selected_product_ids))
    else:
        if not body.seed_company_name or not body.seed_company_name.strip():
            raise HTTPException(
                status_code=422,
                detail="Company name is required when starting an independent discovery without a saved Company Context.",
            )
        seed_name = body.seed_company_name.strip()
        seed_website = normalize_website_url(body.seed_website)
        seed_industry = body.industry.strip() if body.industry else None
        seed_description = body.description.strip() if body.description else None
        offerings = []
        scoped_offerings = []
        selected_products = []
        if body.selected_product_ids:
            raise HTTPException(status_code=422, detail="Product selection requires a saved Company Context.")

    # Validate explicit target competitors belong to owner and are approved
    target_ids: list[str] = []
    for target_id in body.selected_target_competitor_ids:
        target_row = db.scalar(
            select(Competitor).where(
                Competitor.id == target_id,
                Competitor.owner_user_id == actor.id,
                or_(Competitor.approval_status == "APPROVED", Competitor.approval_status.is_(None)),
            )
        )
        if target_row is None:
            raise HTTPException(status_code=404, detail="Selected approved competitor target was not found")
        target_ids.append(str(target_row.id))

    # Validate explicit permitted sources belong to owner/context
    validated_ws_ids: list[str] = []
    for ws_id_str in body.permitted_sources.website_source_ids:
        try:
            ws_uuid = uuid.UUID(ws_id_str)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="Invalid website source identifier") from exc
        ws_row = db.scalar(
            select(CompanyWebsiteSource).where(
                CompanyWebsiteSource.id == ws_uuid,
                CompanyWebsiteSource.owner_user_id == actor.id,
            )
        )
        if ws_row is None or (context is not None and ws_row.company_context_id != context.id):
            raise HTTPException(status_code=404, detail="Selected website source not found")
        validated_ws_ids.append(str(ws_row.id))

    validated_doc_ids: list[str] = []
    for doc_id_str in body.permitted_sources.document_ids:
        try:
            doc_uuid = uuid.UUID(doc_id_str)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="Invalid document identifier") from exc
        doc_row = db.scalar(
            select(CompanyDocument).where(
                CompanyDocument.id == doc_uuid,
                CompanyDocument.owner_user_id == actor.id,
            )
        )
        if doc_row is None or (context is not None and doc_row.company_context_id != context.id):
            raise HTTPException(status_code=404, detail="Selected document not found")
        validated_doc_ids.append(str(doc_row.id))

    validated_urls: list[str] = []
    for raw_url in body.permitted_sources.approved_urls:
        cleaned = normalize_website_url(raw_url)
        if cleaned:
            validated_urls.append(cleaned)
    if (
        context is None
        and seed_website
        and "websites" in body.permitted_sources.categories
    ):
        validated_urls.insert(0, seed_website)
    validated_urls = list(dict.fromkeys(validated_urls))

    unique_tiers: list[str] = []
    for tier in body.geographic_tiers:
        if tier not in unique_tiers:
            unique_tiers.append(tier)

    permitted_sources_payload = {
        "categories": list(dict.fromkeys(body.permitted_sources.categories)),
        "website_source_ids": validated_ws_ids,
        "approved_urls": validated_urls,
        "instagram_handles": [h.strip() for h in body.permitted_sources.instagram_handles if h.strip()],
        "document_ids": validated_doc_ids,
    }
    focus_areas = [item.strip() for item in body.selected_research_focus if item.strip()]

    session_row = DiscoverySession(
        owner_user_id=actor.id,
        company_context_id=context.id if context else None,
        seed_company_name=seed_name,
        seed_website=seed_website,
        seed_context={
            "industry": seed_industry,
            "description": seed_description,
            "offerings": offerings,
            "selected_products": selected_products,
            "offering_details": {
                item.name: item.description[:500] for item in scoped_offerings if item.description
            },
            "entry_mode": "COMPANY_CONTEXT" if context else "INDEPENDENT_COMPANY",
            "discovery_scope": "PRODUCT" if body.selected_product_ids is not None else "COMPANY",
            "result_limit": body.result_limit,
            "use_gemini": body.use_gemini,
            "exa_query_template": body.exa_query_template,
            "gemini_prompt_template": body.gemini_prompt_template,
        },
        geography=dict(body.geography or {}),
        geographic_tiers=unique_tiers,
        permitted_sources=permitted_sources_payload,
        selected_research_focus=focus_areas,
        suggested_research_focus=[],
        selected_target_competitor_ids=target_ids,
        status="CONFIGURED",
        provider_mode=provider.provider_mode,
        retry_count=0,
        created_at=utc_now(),
        updated_at=utc_now(),
    )
    db.add(session_row)
    db.flush()
    db.add(
        AuditEvent(
            actor_user_id=actor.id,
            subject_owner_id=actor.id,
            action="discovery_session.created",
            entity_type="discovery_session",
            entity_id=session_row.id,
            details={"entry_mode": session_row.seed_context["entry_mode"], "tiers": unique_tiers},
        )
    )
    db.commit()
    db.refresh(session_row)

    if body.run_immediately:
        execute_discovery_session(db, session_row=session_row, actor=actor, provider=provider)
    return serialize_session_detail(db, session_row)


@router.get("/competitor-discovery-sessions/{session_id}")
def get_discovery_session(
    session_id: uuid.UUID,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_competitor_feature(db, actor, "discover")
    session_row = db.scalar(
        select(DiscoverySession).where(
            DiscoverySession.id == session_id,
            DiscoverySession.owner_user_id == actor.id,
        )
    )
    if session_row is None:
        raise HTTPException(status_code=404, detail="Discovery session not found")
    return serialize_session_detail(db, session_row)


@router.post("/competitor-discovery-sessions/{session_id}/run")
def run_discovery_session(
    session_id: uuid.UUID,
    body: DiscoveryRunRequest,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
    provider: CompetitorDiscoveryProvider = Depends(get_discovery_provider),
) -> dict[str, Any]:
    require_competitor_feature(db, actor, "discover")
    session_row = db.scalar(
        select(DiscoverySession).where(
            DiscoverySession.id == session_id,
            DiscoverySession.owner_user_id == actor.id,
        )
    )
    if session_row is None:
        raise HTTPException(status_code=404, detail="Discovery session not found")
    if session_row.provider_mode != provider.provider_mode:
        provider = resolve_discovery_provider(session_row.provider_mode)
    execute_discovery_session(
        db,
        session_row=session_row,
        actor=actor,
        provider=provider,
        tiers_to_run=list(body.tiers) if body.tiers else None,
        is_retry=body.is_retry,
    )
    return serialize_session_detail(db, session_row)


@router.post("/competitor-discovery-sessions/{session_id}/focus-decision")
def decide_suggested_focus_area(
    session_id: uuid.UUID,
    body: FocusAreaDecisionRequest,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_competitor_feature(db, actor, "discover")
    session_row = db.scalar(
        select(DiscoverySession).where(
            DiscoverySession.id == session_id,
            DiscoverySession.owner_user_id == actor.id,
        )
    )
    if session_row is None:
        raise HTTPException(status_code=404, detail="Discovery session not found")
    suggestions = [dict(item) for item in (session_row.suggested_research_focus or [])]
    matched = False
    for item in suggestions:
        if item.get("area") == body.area:
            item["status"] = body.decision
            matched = True
            break
    if not matched:
        raise HTTPException(status_code=404, detail="Suggested research focus area not found")

    selected = list(session_row.selected_research_focus or [])
    if body.decision == "APPROVED" and body.area not in selected:
        selected.append(body.area)
    session_row.suggested_research_focus = suggestions
    session_row.selected_research_focus = selected
    session_row.updated_at = utc_now()
    db.add(
        AuditEvent(
            actor_user_id=actor.id,
            subject_owner_id=actor.id,
            action="discovery_session.focus_decision",
            entity_type="discovery_session",
            entity_id=session_row.id,
            details={"area": body.area, "decision": body.decision},
        )
    )
    db.commit()
    db.refresh(session_row)
    return serialize_session_detail(db, session_row)


@router.get("/discovery-candidates/{candidate_id}")
def get_discovery_candidate(
    candidate_id: uuid.UUID,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_competitor_feature(db, actor, "review")
    candidate = db.scalar(
        select(DiscoveryCandidate).where(
            DiscoveryCandidate.id == candidate_id,
            DiscoveryCandidate.owner_user_id == actor.id,
        )
    )
    if candidate is None:
        raise HTTPException(status_code=404, detail="Discovery candidate not found")
    return serialize_candidate(db, candidate)


@router.get("/discovery-candidates/{candidate_id}/evidence")
def get_discovery_candidate_evidence(
    candidate_id: uuid.UUID,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    require_competitor_feature(db, actor, "review")
    candidate = db.scalar(
        select(DiscoveryCandidate).where(
            DiscoveryCandidate.id == candidate_id,
            DiscoveryCandidate.owner_user_id == actor.id,
        )
    )
    if candidate is None:
        raise HTTPException(status_code=404, detail="Discovery candidate not found")
    ev_rows = db.scalars(
        select(DiscoveryCandidateEvidence)
        .where(
            DiscoveryCandidateEvidence.owner_user_id == actor.id,
            DiscoveryCandidateEvidence.candidate_id == candidate.id,
        )
        .order_by(DiscoveryCandidateEvidence.captured_at)
    ).all()
    return [
        {
            "id": ev.id,
            "source_reference": ev.source_reference,
            "source_url": ev.source_url,
            "title": ev.title,
            "excerpt": ev.excerpt,
            "provider_mode": ev.provider_mode,
            "captured_at": ev.captured_at,
        }
        for ev in ev_rows
    ]


@router.post("/discovery-candidates/{candidate_id}/decision")
def decide_discovery_candidate(
    candidate_id: uuid.UUID,
    body: CandidateDecisionRequest,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_competitor_feature(db, actor, "review")
    candidate = db.scalar(
        select(DiscoveryCandidate).where(
            DiscoveryCandidate.id == candidate_id,
            DiscoveryCandidate.owner_user_id == actor.id,
        )
    )
    if candidate is None:
        raise HTTPException(status_code=404, detail="Discovery candidate not found")
    updated, competitor = apply_candidate_decision(
        db,
        candidate=candidate,
        actor=actor,
        decision=body.decision,
        note=body.note,
    )
    db.commit()
    db.refresh(updated)
    if competitor is not None:
        db.refresh(competitor)
    return {
        "candidate": serialize_candidate(db, updated),
        "competitor": serialize_competitor(competitor) if competitor else None,
        "crawl_url_auto_approved": False,
    }


@router.post("/competitor-discovery-sessions/{session_id}/bulk-preview")
def preview_bulk_candidate_decision(
    session_id: uuid.UUID,
    body: BulkCandidateDecisionRequest,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_competitor_feature(db, actor, "review")
    session_row = db.scalar(
        select(DiscoverySession).where(
            DiscoverySession.id == session_id,
            DiscoverySession.owner_user_id == actor.id,
        )
    )
    if session_row is None:
        raise HTTPException(status_code=404, detail="Discovery session not found")

    seen_ids: set[uuid.UUID] = set()
    approve_items: list[dict[str, Any]] = []
    reject_items: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []
    batch_keys: dict[str, str] = {}

    for item in body.decisions:
        if item.candidate_id in seen_ids:
            conflicts.append({"candidate_id": str(item.candidate_id), "reason": "Duplicate candidate in selection."})
            continue
        seen_ids.add(item.candidate_id)

        candidate = db.scalar(
            select(DiscoveryCandidate).where(
                DiscoveryCandidate.id == item.candidate_id,
                DiscoveryCandidate.session_id == session_row.id,
                DiscoveryCandidate.owner_user_id == actor.id,
            )
        )
        if candidate is None:
            conflicts.append({"candidate_id": str(item.candidate_id), "reason": "Candidate not found in this session."})
            continue
        if candidate.review_status != "PENDING":
            conflicts.append(
                {
                    "candidate_id": str(candidate.id),
                    "name": candidate.name,
                    "reason": f"Already reviewed as {candidate.review_status}.",
                }
            )
            continue

        if item.decision == "APPROVED":
            norm_key = normalize_competitor_key(candidate.name, candidate.website)
            if norm_key in batch_keys:
                conflicts.append(
                    {
                        "candidate_id": str(candidate.id),
                        "name": candidate.name,
                        "reason": f"Conflicts with another candidate in selection ({batch_keys[norm_key]}).",
                    }
                )
                continue
            batch_keys[norm_key] = candidate.name

            existing = db.scalar(
                select(Competitor).where(
                    Competitor.owner_user_id == actor.id,
                    Competitor.normalized_key == norm_key,
                )
            )
            if existing is not None:
                conflicts.append(
                    {
                        "candidate_id": str(candidate.id),
                        "name": candidate.name,
                        "reason": f"Matches existing directory competitor '{existing.name}'.",
                    }
                )
                continue
            approve_items.append({"candidate_id": str(candidate.id), "name": candidate.name, "website": candidate.website})
        else:
            reject_items.append({"candidate_id": str(candidate.id), "name": candidate.name})

    return {
        "session_id": str(session_row.id),
        "approve_count": len(approve_items),
        "reject_count": len(reject_items),
        "approve_items": approve_items,
        "reject_items": reject_items,
        "conflicts": conflicts,
        "can_apply": len(conflicts) == 0 and (len(approve_items) + len(reject_items)) > 0,
        "note": "Approving candidates adds them to your Competitor Directory only. Website crawling still requires separate URL approval.",
    }


@router.post("/competitor-discovery-sessions/{session_id}/bulk-decision")
def apply_bulk_candidate_decision(
    session_id: uuid.UUID,
    body: BulkCandidateDecisionRequest,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_competitor_feature(db, actor, "review")
    session_row = db.scalar(
        select(DiscoverySession).where(
            DiscoverySession.id == session_id,
            DiscoverySession.owner_user_id == actor.id,
        )
    )
    if session_row is None:
        raise HTTPException(status_code=404, detail="Discovery session not found")

    seen_ids: set[uuid.UUID] = set()
    session_key_guard: set[str] = set()
    approved_competitors: list[dict[str, Any]] = []
    rejected_count = 0

    for item in body.decisions:
        if item.candidate_id in seen_ids:
            raise HTTPException(status_code=409, detail="Duplicate candidate included in bulk decision")
        seen_ids.add(item.candidate_id)

        candidate = db.scalar(
            select(DiscoveryCandidate).where(
                DiscoveryCandidate.id == item.candidate_id,
                DiscoveryCandidate.session_id == session_row.id,
                DiscoveryCandidate.owner_user_id == actor.id,
            )
        )
        if candidate is None:
            raise HTTPException(status_code=404, detail="Discovery candidate not found in this session")

        _, competitor = apply_candidate_decision(
            db,
            candidate=candidate,
            actor=actor,
            decision=item.decision,
            note=item.note,
            session_key_guard=session_key_guard,
        )
        if competitor is not None:
            approved_competitors.append(serialize_competitor(competitor))
        else:
            rejected_count += 1

    db.commit()
    return {
        "session_id": str(session_row.id),
        "approved": len(approved_competitors),
        "rejected": rejected_count,
        "created_competitors": approved_competitors,
        "crawl_url_auto_approved": False,
    }


@router.get("/source-url-approvals")
def list_source_url_approvals(
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
    competitor_id: uuid.UUID | None = Query(default=None),
) -> list[dict[str, Any]]:
    require_competitor_feature(db, actor, "read")
    query = select(SourceUrlApproval).where(SourceUrlApproval.owner_user_id == actor.id)
    if competitor_id is not None:
        query = query.where(SourceUrlApproval.competitor_id == competitor_id)
    rows = db.scalars(query.order_by(SourceUrlApproval.approved_at.desc())).all()
    return [serialize_url_approval(row) for row in rows]


@router.post("/source-url-approvals", status_code=status.HTTP_201_CREATED)
def approve_crawl_url(
    body: SourceUrlApprovalCreate,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    row = record_crawl_approval(body, actor, db)
    db.commit()
    db.refresh(row)
    return serialize_url_approval(row)


def record_crawl_approval(body: SourceUrlApprovalCreate, actor: CurrentUserAccount, db: Session) -> SourceUrlApproval:
    require_competitor_feature(db, actor, "crawl.approve")
    competitor = load_competitor_for_write(db, body.competitor_id, actor)
    normalized_url, url_hash = normalize_url_and_hash(body.url)

    if body.discovery_candidate_id is not None:
        candidate = db.scalar(
            select(DiscoveryCandidate).where(
                DiscoveryCandidate.id == body.discovery_candidate_id,
                DiscoveryCandidate.owner_user_id == actor.id,
            )
        )
        if candidate is None:
            raise HTTPException(status_code=404, detail="Discovery candidate not found")

    existing = db.scalar(
        select(SourceUrlApproval).where(
            SourceUrlApproval.owner_user_id == actor.id,
            SourceUrlApproval.competitor_id == competitor.id,
            SourceUrlApproval.url_hash == url_hash,
        )
    )
    now = utc_now()
    if existing is not None:
        existing.status = "APPROVED"
        existing.scope = body.scope
        existing.approved_by_user_id = actor.id
        existing.approved_at = now
        existing.revoked_at = None
        row = existing
    else:
        row = SourceUrlApproval(
            owner_user_id=actor.id,
            competitor_id=competitor.id,
            discovery_candidate_id=body.discovery_candidate_id,
            url=normalized_url,
            url_hash=url_hash,
            scope=body.scope,
            status="APPROVED",
            approved_by_user_id=actor.id,
            approved_at=now,
        )
        db.add(row)
        db.flush()

    db.add(
        AuditEvent(
            actor_user_id=actor.id,
            subject_owner_id=actor.id,
            action="source_url_approval.approved",
            entity_type="source_url_approval",
            entity_id=row.id,
            details={"competitor_id": str(competitor.id), "url": normalized_url, "scope": body.scope},
        )
    )
    return row


@router.post("/source-url-approvals/{approval_id}/revoke")
def revoke_crawl_url(
    approval_id: uuid.UUID,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_competitor_feature(db, actor, "manage")
    row = db.scalar(
        select(SourceUrlApproval).where(
            SourceUrlApproval.id == approval_id,
            SourceUrlApproval.owner_user_id == actor.id,
        )
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Source URL approval not found")
    row.status = "REVOKED"
    row.revoked_at = utc_now()
    db.add(
        AuditEvent(
            actor_user_id=actor.id,
            subject_owner_id=actor.id,
            action="source_url_approval.revoked",
            entity_type="source_url_approval",
            entity_id=row.id,
            details={"competitor_id": str(row.competitor_id), "url": row.url},
        )
    )
    db.commit()
    db.refresh(row)
    return serialize_url_approval(row)
