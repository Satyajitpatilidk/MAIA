"""Owner-private LinkedIn screenshot analysis endpoints."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy import select
from app.modules.competitors import linkedin_store
from sqlalchemy.orm import Session

from app.api.v1.deps import CurrentUserAccount
from app.api.v1.linkedin_schemas import CreateLinkedInAnalysis
from app.db.revision13.base import utc_now
from app.db.revision13.models import Competitor, CompetitorLinkedInAnalysis
from app.db.session import get_db
from app.modules.competitors.linkedin_analysis import (
    configured_gemini_model,
    run_analysis_background,
    save_analysis_images,
    serialize_analysis,
)
from app.modules.competitors.service import require_competitor_feature
from app.modules.files.storage import get_file_storage

router = APIRouter(prefix="/api/v1/competitors", tags=["Competitor LinkedIn Analysis"])


def _owned_competitor(db: Session, actor: CurrentUserAccount, competitor_id: uuid.UUID) -> Competitor:
    row = db.scalar(select(Competitor).where(
        Competitor.id == competitor_id,
        Competitor.owner_user_id == actor.id,
        Competitor.approval_status == "APPROVED",
    ))
    if row is None:
        raise HTTPException(status_code=404, detail="Approved competitor not found")
    return row


def _owned_analysis(db: Session, actor: CurrentUserAccount, analysis_id: uuid.UUID) -> CompetitorLinkedInAnalysis:
    with linkedin_store.history(db) as history:
        row = history.scalar(linkedin_store.visible().where(
            CompetitorLinkedInAnalysis.id == analysis_id,
            CompetitorLinkedInAnalysis.owner_user_id == actor.id,
        ))
    if row is None:
        raise HTTPException(status_code=404, detail="LinkedIn analysis not found")
    _owned_competitor(db, actor, row.competitor_id)
    return row


@router.get("/{competitor_id}/linkedin-analysis")
def list_linkedin_analyses(
    competitor_id: uuid.UUID,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
    include_storage: bool = False,
) -> list[dict] | dict:
    require_competitor_feature(db, actor, "read")
    _owned_competitor(db, actor, competitor_id)
    with linkedin_store.history(db) as history:
        rows = history.scalars(linkedin_store.visible().where(
            CompetitorLinkedInAnalysis.owner_user_id == actor.id,
            CompetitorLinkedInAnalysis.competitor_id == competitor_id,
        ).order_by(CompetitorLinkedInAnalysis.created_at.desc()).limit(50))
        items = [serialize_analysis(row) for row in rows]
    if include_storage:
        return {"items": items, "retention_days": linkedin_store.RETENTION.days if linkedin_store.temporary() else None}
    return items


@router.post("/{competitor_id}/linkedin-analysis", status_code=201)
def create_linkedin_analysis(
    competitor_id: uuid.UUID,
    body: CreateLinkedInAnalysis,
    actor: CurrentUserAccount,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> dict:
    require_competitor_feature(db, actor, "manage")
    competitor = _owned_competitor(db, actor, competitor_id)
    with linkedin_store.history(db) as history:
        history.scalar(linkedin_store.visible().with_only_columns(CompetitorLinkedInAnalysis.id).limit(1))
    model_name = configured_gemini_model()
    if model_name is None:
        raise HTTPException(status_code=409, detail="Gemini is not configured for screenshot analysis. Configure GEMINI_API_KEY and try again.")

    analysis_id = uuid.uuid4()
    try:
        images = save_analysis_images(
            owner_id=actor.id,
            analysis_id=analysis_id,
            images=[item.model_dump() for item in body.images],
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    row = CompetitorLinkedInAnalysis(
        id=analysis_id,
        owner_user_id=actor.id,
        competitor_id=competitor.id,
        status="QUEUED",
        model_provider="gemini",
        model_name=model_name,
        prompt=body.prompt.strip(),
        images=images,
        created_at=utc_now(),
    )
    try:
        with linkedin_store.history(db) as history:
            history.add(row)
            history.commit()
    except Exception:
        db.rollback()
        storage = get_file_storage()
        for item in images:
            storage.delete(item["storage_key"])
        raise
    background_tasks.add_task(run_analysis_background, analysis_id)
    return serialize_analysis(row)


@router.get("/linkedin-analyses/{analysis_id}")
def get_linkedin_analysis(
    analysis_id: uuid.UUID,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict:
    require_competitor_feature(db, actor, "read")
    return serialize_analysis(_owned_analysis(db, actor, analysis_id))


@router.get("/linkedin-analyses/{analysis_id}/images/{image_index}")
def get_linkedin_analysis_image(
    analysis_id: uuid.UUID,
    image_index: int,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> FileResponse:
    require_competitor_feature(db, actor, "read")
    row = _owned_analysis(db, actor, analysis_id)
    images = row.images or []
    if image_index < 0 or image_index >= len(images):
        raise HTTPException(status_code=404, detail="Screenshot not found")
    image = images[image_index]
    path = get_file_storage().resolve(image["storage_key"])
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Screenshot not found")
    return FileResponse(path, headers={"Cache-Control": "private, no-store"}, media_type=image["content_type"], filename=image["filename"])
