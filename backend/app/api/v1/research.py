"""Owner-private research planning, execution and review APIs."""

from __future__ import annotations

import time
import uuid
from typing import Any, Literal

import httpx
from cryptography.fernet import InvalidToken
from fastapi import APIRouter, BackgroundTasks, Body, Depends, HTTPException, Query, Response, status
from redis import RedisError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.deps import CurrentUserAccount
from app.core.config import get_settings
from app.db.revision13.models import ResearchIteration, ResearchJob, ResearchTask
from app.db.session import get_db
from app.modules.research import reddit
from app.modules.research.registry import AgentRegistry
from app.modules.research.schemas import (
    BulkFindingReviewApplyRequest,
    BulkFindingReviewPreviewRequest,
    ConflictReviewRequest,
    CreateResearchRequest,
    FindingReviewRequest,
    InstagramAnalysisRequest,
    RedditSelection,
    ReviewRequest,
    SetAgentAvailabilityRequest,
    TaskApprovalRequest,
)
from app.modules.research.finding_service import (
    ConflictReviewManager,
    FindingReviewManager,
    compare_research_iterations,
    get_research_finding,
    list_research_conflicts,
    list_research_findings,
)
from app.modules.research.service import (
    approve_research_task,
    create_research_job,
    create_reviewed_instagram_analysis,
    list_agent_availability,
    load_research_job,
    pause_research_job,
    reanalyze_research_job,
    research_options,
    resume_research_job,
    retry_failed_task,
    review_research_finding,
    review_research_result,
    serialize_iteration_detail,
    serialize_job,
    set_agent_availability,
    require_research_feature,
    start_research_job,
    stop_research_job,
)

router = APIRouter(prefix="/api/v1/research", tags=["Research Orchestration"])


def _registry(db: Session) -> AgentRegistry:
    return AgentRegistry(db=db)


def _preview_scope(db, actor, job_id, iteration_id):
    job = load_research_job(db, job_id, actor)
    raw = (job.context_snapshot or {}).get("reddit")
    if not raw or not db.scalar(select(ResearchTask.id).join(
        ResearchIteration, ResearchTask.iteration_id == ResearchIteration.id
    ).where(ResearchIteration.research_job_id == job.id, ResearchTask.iteration_id == iteration_id,
            ResearchTask.owner_user_id == actor.id, ResearchTask.agent_name == "reddit",
            ResearchTask.status == "COMPLETED")):
        raise HTTPException(404, "No completed Reddit collection for this iteration.")
    return job, RedditSelection.model_validate(raw), reddit.preview_key(job, iteration_id)


@router.post("/jobs/{job_id}/iterations/{iteration_id}/reddit", response_model=reddit.Preview)
def preview_reddit(job_id: uuid.UUID, iteration_id: uuid.UUID, actor: CurrentUserAccount,
                   response: Response, db: Session = Depends(get_db),
                   post: str | None = Body(None, embed=True, pattern="^t3_[a-z0-9]{1,20}$")):
    response.headers["Cache-Control"] = "private, no-store"
    job, selection, key = _preview_scope(db, actor, job_id, iteration_id)
    settings = get_settings()
    try:
        def active():
            reddit.authorize(db, actor, job, selection, settings)
        active()
        cache = reddit.volatile(settings)
        raw = cache.get(key)
        if not raw:
            raise HTTPException(410, "Reddit preview expired or cleared. Start a new iteration.")
        preview = reddit.Preview.model_validate_json(reddit.cipher(settings, key).decrypt(raw.encode(), ttl=reddit.TTL))
        if preview.provider != selection.provider or preview.expires <= time.time():
            raise HTTPException(410, "Reddit preview expired.")
        if not post:
            return preview
        # A click can only expand a post in this owner's active native sample.
        selected = next((item for item in preview.items if item.ref == post), None)
        if not selected or selection.provider != "native":
            raise HTTPException(404, "Post unavailable in this native sample.")
        try:
            thread = reddit.collect(selection, settings, cache, active, selected)
        except reddit.Removed as exc:
            cache.delete(key)
            raise HTTPException(410, str(exc)) from None
        if not cache.exists(key) or preview.expires <= time.time():
            raise HTTPException(410, "Reddit preview expired or cleared.")
        thread.expires = preview.expires
        return thread
    except reddit.PreviewError as exc:
        raise HTTPException(429 if str(exc) == reddit.LIMITED else 503, str(exc)) from None
    except (RedisError, InvalidToken, httpx.HTTPError, ValueError, KeyError, TypeError, IndexError,
            AttributeError, OverflowError, OSError):
        raise HTTPException(503, reddit.UNAVAILABLE) from None


@router.delete("/jobs/{job_id}/iterations/{iteration_id}/reddit", status_code=204)
def clear_reddit(job_id: uuid.UUID, iteration_id: uuid.UUID, actor: CurrentUserAccount,
                 db: Session = Depends(get_db)):
    _, _, key = _preview_scope(db, actor, job_id, iteration_id)
    try:
        reddit.volatile(get_settings()).delete(key)
    except (RedisError, reddit.PreviewError):
        raise HTTPException(503, reddit.UNAVAILABLE) from None


@router.get("/options")
def get_research_options(
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return research_options(db, actor)


@router.get("/agents")
def get_research_agents(
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    from app.modules.research.service import require_research_feature

    require_research_feature(db, actor, "read")
    return list_agent_availability(db, _registry(db))


@router.post("/agents/{agent_name}/run", status_code=status.HTTP_201_CREATED)
def run_agent_independently(
    agent_name: str,
    body: CreateResearchRequest,
    actor: CurrentUserAccount,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_research_feature(db, actor, "start")
    job = create_research_job(
        db,
        actor,
        body,
        independent_agent_name=agent_name,
    )
    return start_research_job(db, actor, job, background_tasks)


@router.post("/jobs/{job_id}/instagram/analyze", status_code=status.HTTP_201_CREATED)
def analyze_instagram_collection(
    job_id: uuid.UUID,
    body: InstagramAnalysisRequest,
    actor: CurrentUserAccount,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_research_feature(db, actor, "start")
    collection = load_research_job(db, job_id, actor)
    job = create_reviewed_instagram_analysis(db, actor, collection, body)
    return start_research_job(db, actor, job, background_tasks)


@router.post("/jobs", status_code=status.HTTP_201_CREATED)
def create_job(
    body: CreateResearchRequest,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    job = create_research_job(db, actor, body)
    return serialize_job(db, job, include_detail=True)


@router.get("/jobs")
def list_jobs(
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> list[dict[str, Any]]:
    from app.modules.research.service import require_research_feature

    require_research_feature(db, actor, "read")
    jobs = db.scalars(
        select(ResearchJob)
        .where(ResearchJob.owner_user_id == actor.id)
        .order_by(ResearchJob.updated_at.desc(), ResearchJob.id)
        .offset(offset)
        .limit(limit)
    ).all()
    return [serialize_job(db, job) for job in jobs]


@router.get("/jobs/{job_id}")
def get_job(
    job_id: uuid.UUID,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return serialize_job(db, load_research_job(db, job_id, actor), include_detail=True)


@router.get("/jobs/{job_id}/iterations/compare")
def compare_iterations(
    job_id: uuid.UUID,
    actor: CurrentUserAccount,
    from_iteration_id: uuid.UUID,
    to_iteration_id: uuid.UUID,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    job = load_research_job(db, job_id, actor, action="read")
    return compare_research_iterations(
        db,
        owner_id=actor.id,
        job=job,
        from_iteration_id=from_iteration_id,
        to_iteration_id=to_iteration_id,
    )


@router.get("/jobs/{job_id}/iterations/{iteration_id}")
def get_iteration(
    job_id: uuid.UUID,
    iteration_id: uuid.UUID,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    job = load_research_job(db, job_id, actor)
    return serialize_iteration_detail(db, job, iteration_id)


@router.get("/jobs/{job_id}/findings")
def get_findings(
    job_id: uuid.UUID,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
    iteration_id: uuid.UUID | None = None,
    search: str | None = Query(default=None, max_length=200),
    category: str | None = Query(default=None, max_length=80),
    finding_type: Literal[
        "OBSERVED_FACT", "ANALYSIS", "INFERENCE", "UNCERTAIN", "CONFLICTING"
    ] | None = None,
    confidence_level: Literal["HIGH", "MEDIUM", "LOW", "UNKNOWN"] | None = None,
    review_status: Literal["PENDING", "ACCEPTED", "REJECTED", "NEEDS_RESEARCH"] | None = None,
    sort_by: Literal["created_at", "title", "category", "confidence_level", "review_status"] = "created_at",
    sort_order: Literal["asc", "desc"] = "desc",
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    job = load_research_job(db, job_id, actor, action="read")
    return list_research_findings(
        db,
        owner_id=actor.id,
        job=job,
        iteration_id=iteration_id,
        search=search,
        category=category,
        finding_type=finding_type,
        confidence_level=confidence_level,
        review_status=review_status,
        sort_by=sort_by,
        sort_order=sort_order,
        limit=limit,
        offset=offset,
    )


@router.get("/jobs/{job_id}/findings/{finding_id}")
def get_finding_detail(
    job_id: uuid.UUID,
    finding_id: uuid.UUID,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    job = load_research_job(db, job_id, actor, action="read")
    return get_research_finding(
        db,
        owner_id=actor.id,
        job=job,
        finding_id=finding_id,
    )


@router.post("/jobs/{job_id}/findings/bulk-review/preview")
def preview_bulk_finding_review(
    job_id: uuid.UUID,
    body: BulkFindingReviewPreviewRequest,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    job = load_research_job(db, job_id, actor, action="review")
    return FindingReviewManager().preview_bulk(
        db,
        actor=actor,
        job=job,
        request=body,
    )


@router.post("/jobs/{job_id}/findings/bulk-review/apply")
def apply_bulk_finding_review(
    job_id: uuid.UUID,
    body: BulkFindingReviewApplyRequest,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    job = load_research_job(db, job_id, actor, action="review")
    return FindingReviewManager().apply_bulk(
        db,
        actor=actor,
        job=job,
        request=body,
    )


@router.get("/jobs/{job_id}/conflicts")
def get_conflicts(
    job_id: uuid.UUID,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
    iteration_id: uuid.UUID | None = None,
    status_filter: Literal["UNRESOLVED", "RESOLVED", "NEEDS_RESEARCH"] | None = Query(default=None, alias="status"),
) -> list[dict[str, Any]]:
    job = load_research_job(db, job_id, actor, action="read")
    if iteration_id:
        iteration = db.scalar(
            select(ResearchIteration.id).where(
                ResearchIteration.owner_user_id == actor.id,
                ResearchIteration.research_job_id == job.id,
                ResearchIteration.id == iteration_id,
            )
        )
        if iteration is None:
            raise HTTPException(status_code=404, detail="Research iteration not found.")
    return list_research_conflicts(
        db,
        owner_id=actor.id,
        job=job,
        iteration_id=iteration_id,
        status_filter=status_filter,
    )


@router.patch("/jobs/{job_id}/conflicts/{conflict_id}/review")
def review_conflict(
    job_id: uuid.UUID,
    conflict_id: uuid.UUID,
    body: ConflictReviewRequest,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    job = load_research_job(db, job_id, actor, action="review")
    return ConflictReviewManager().review(
        db,
        actor=actor,
        job=job,
        conflict_id=conflict_id,
        request=body,
    )


@router.post("/jobs/{job_id}/start")
def start_job(
    job_id: uuid.UUID,
    actor: CurrentUserAccount,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    job = load_research_job(db, job_id, actor, action="start", for_update=True)
    return start_research_job(db, actor, job, background_tasks)


@router.post("/jobs/{job_id}/pause")
def pause_job(
    job_id: uuid.UUID,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    job = load_research_job(db, job_id, actor, action="pause", for_update=True)
    return pause_research_job(db, actor, job)


@router.post("/jobs/{job_id}/resume")
def resume_job(
    job_id: uuid.UUID,
    actor: CurrentUserAccount,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    job = load_research_job(db, job_id, actor, action="resume", for_update=True)
    return resume_research_job(db, actor, job, background_tasks)


@router.post("/jobs/{job_id}/stop")
def stop_job(
    job_id: uuid.UUID,
    actor: CurrentUserAccount,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    job = load_research_job(db, job_id, actor, action="stop", for_update=True)
    return stop_research_job(db, actor, job, background_tasks)


@router.post("/jobs/{job_id}/tasks/{task_id}/approval")
def approve_task(
    job_id: uuid.UUID,
    task_id: uuid.UUID,
    body: TaskApprovalRequest,
    actor: CurrentUserAccount,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    job = load_research_job(db, job_id, actor, action="approve", for_update=True)
    return approve_research_task(db, actor, job, task_id, body, background_tasks)


@router.post("/jobs/{job_id}/tasks/{task_id}/retry")
def retry_task(
    job_id: uuid.UUID,
    task_id: uuid.UUID,
    actor: CurrentUserAccount,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    job = load_research_job(db, job_id, actor, action="retry", for_update=True)
    return retry_failed_task(db, actor, job, task_id, background_tasks)


@router.post("/jobs/{job_id}/iterations")
def reanalyze_job(
    job_id: uuid.UUID,
    actor: CurrentUserAccount,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    job = load_research_job(db, job_id, actor, action="create", for_update=True)
    return reanalyze_research_job(db, actor, job, background_tasks)


@router.patch("/jobs/{job_id}/results/{result_id}/review")
def review_result(
    job_id: uuid.UUID,
    result_id: uuid.UUID,
    body: ReviewRequest,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    job = load_research_job(db, job_id, actor, action="review")
    return review_research_result(db, actor, job, result_id, body)


@router.patch("/jobs/{job_id}/findings/{finding_id}/review")
def review_finding(
    job_id: uuid.UUID,
    finding_id: uuid.UUID,
    body: FindingReviewRequest,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    job = load_research_job(db, job_id, actor, action="review")
    return review_research_finding(db, actor, job, finding_id, body)


@router.get("/admin/agents")
def get_admin_agents(
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    if actor.user_role != "SUPER_ADMIN":
        raise HTTPException(status_code=403, detail="Super Admin role required")
    return list_agent_availability(db, _registry(db))


@router.put("/admin/agents/{agent_name}/availability")
def update_agent_availability(
    agent_name: str,
    body: SetAgentAvailabilityRequest,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return set_agent_availability(
        db,
        actor,
        agent_name,
        body.enabled,
        body.reason,
        _registry(db),
    )
