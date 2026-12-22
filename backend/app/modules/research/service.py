"""Owner-scoped research planning, persistence, lifecycle and review services."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from fastapi import BackgroundTasks, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.deps import has_feature_permission
from app.core.config import get_settings
from app.db.revision13.base import utc_now
from app.db.revision13.models import (
    CompanyContext,
    CompanyOffering,
    CompanyWebsiteSource,
    Competitor,
    ResearchAgentAvailability,
    ResearchAgentRun,
    ResearchCheckpoint,
    ResearchEvent,
    ResearchFinding,
    ResearchIteration,
    ResearchJob,
    ResearchResult,
    ResearchTask,
    ResearchToolExecution,
    SourceUrlApproval,
    UserAccount,
)
from app.modules.chat.providers import (
    ProviderNotConfiguredError,
    ProviderUnavailableError,
    chat_provider_configuration,
    resolve_chat_provider,
)
from app.modules.companies.service import require_context_feature
from app.modules.competitors.service import require_competitor_feature
from app.modules.competitors.discovery_provider import (
    RESEARCH_FOCUS_CATALOG,
    company_website_reference,
    get_provider_availability,
)
from app.modules.research.execution import ResearchExecutionError, prepare_research_dispatch, queue_research_graph
from app.modules.research.planner import PlannerError, plan_research
from app.modules.research.registry import AgentDefinition, AgentRegistry
from app.modules.research.reddit import permitted as reddit_permitted, providers as reddit_providers
from app.modules.research.schemas import (
    CreateResearchRequest,
    FindingReviewRequest,
    InstagramAnalysisRequest,
    PlanTask,
    ResearchPlan,
    ReviewRequest,
    TaskApprovalRequest,
)
from app.modules.integrations.instagram import SOURCE_REF as INSTAGRAM_SOURCE_REF
from app.modules.research.social_posts import POST_ANALYST, InstagramReviewSnapshot


_INSTAGRAM_AGENT_RUNNERS = {"instagram", POST_ANALYST}
_INDEPENDENT_AGENT_RUNNERS = {"reader", "crawler", "discover", *_INSTAGRAM_AGENT_RUNNERS}
_INDEPENDENT_AGENT_BLOCKED_REASONS = {
    "synthesizer": "Synthesis requires findings from a research workflow.",
    "reddit": "Select a provider and search scope in Research Center.",
}


def require_research_feature(db: Session, actor: UserAccount, action: str) -> None:
    if has_feature_permission(db, actor, "research", action):
        return
    raise HTTPException(status_code=403, detail="Research feature permission required")


def load_research_job(
    db: Session,
    job_id: uuid.UUID,
    actor: UserAccount,
    *,
    action: str = "read",
    for_update: bool = False,
) -> ResearchJob:
    require_research_feature(db, actor, action)
    query = select(ResearchJob).where(
        ResearchJob.id == job_id,
        ResearchJob.owner_user_id == actor.id,
    )
    if for_update:
        query = query.with_for_update().with_hint(ResearchJob, "WITH (UPDLOCK, ROWLOCK)", dialect_name="mssql")
    job = db.scalar(query)
    if job is None:
        raise HTTPException(status_code=404, detail="Research job not found")
    return job


def list_agent_availability(db: Session, registry: AgentRegistry) -> list[dict[str, Any]]:
    return [
        {
            **item,
            "independent_run_supported": item["name"] in _INDEPENDENT_AGENT_RUNNERS,
            "independent_run_reason": _INDEPENDENT_AGENT_BLOCKED_REASONS.get(item["name"]),
        }
        for item in registry.status(db)
    ]


def create_research_job(
    db: Session,
    actor: UserAccount,
    request: CreateResearchRequest,
    *,
    independent_agent_name: str | None = None,
    reviewed_instagram: InstagramReviewSnapshot | None = None,
    instagram_collection: dict[str, str] | None = None,
) -> ResearchJob:
    require_research_feature(db, actor, "create")
    context: CompanyContext | None = None
    if request.company_context_id is not None:
        require_context_feature(db, actor, "read")
        context = db.scalar(
            select(CompanyContext).where(
                CompanyContext.id == request.company_context_id,
                CompanyContext.owner_user_id == actor.id,
            )
        )
        if context is None:
            raise HTTPException(status_code=404, detail="Company Context not found")

    if request.source_ids and context is None:
        raise HTTPException(status_code=422, detail="Approved website sources require a selected Company Context")
    if request.company_snapshot is not None and (
        independent_agent_name != "discover" or context is not None
    ):
        raise HTTPException(
            status_code=422,
            detail="Inline company details are supported only for standalone Discover runs.",
        )

    if request.instagram_username is not None and independent_agent_name not in {None, *_INSTAGRAM_AGENT_RUNNERS}:
        raise HTTPException(
            status_code=422,
            detail="Instagram usernames are supported by Instagram, Post Analyst, and research workflows.",
        )
    if request.source_ids:
        sources = db.scalars(
            select(CompanyWebsiteSource).where(
                CompanyWebsiteSource.owner_user_id == actor.id,
                CompanyWebsiteSource.company_context_id == request.company_context_id,
                CompanyWebsiteSource.id.in_(request.source_ids),
            )
        ).all()
        if len(sources) != len(request.source_ids):
            raise HTTPException(status_code=404, detail="One or more approved sources were not found")

    if request.competitor_ids:
        require_competitor_feature(db, actor, "read")
        competitors = db.scalars(
            select(Competitor).where(
                Competitor.owner_user_id == actor.id,
                Competitor.id.in_(request.competitor_ids),
                Competitor.approval_status == "APPROVED",
            )
        ).all()
        if len(competitors) != len(request.competitor_ids):
            raise HTTPException(status_code=404, detail="One or more approved competitors were not found")

    settings = get_settings()
    registry = AgentRegistry(
        timeout_seconds=settings.RESEARCH_AGENT_TIMEOUT_SECONDS,
        max_retries=settings.RESEARCH_MAX_AGENT_RETRIES,
        db=db,
    )
    agent_status = registry.status(db)
    if request.reddit:
        if independent_agent_name is not None:
            raise HTTPException(422, "Select Reddit in Research Center.")
        if not reddit_permitted(db, actor):
            raise HTTPException(403, "Reddit requires research and opportunity discovery permissions.")
        state = next(p for p in reddit_providers(settings, db, actor) if p["key"] == request.reddit.provider)
        ref = "reddit:" + request.reddit.provider
        reddit_task = PlanTask(
            task_id="reddit-preview", selected_agent="reddit", objective="Review temporary Reddit discussions",
            input_requirements=[ref], permitted_source_refs=[ref], focus_areas=request.research_focus,
            availability_status="AVAILABLE" if state["available"] else "SKIPPED",
            availability_reason=state["reason"], user_approval_required=request.require_approval,
            execution_priority=80, parallel_execution_possible=False,
            explanation=state["label"] + " previews expire after three minutes and are excluded from synthesis.",
        )
    if independent_agent_name is not None:
        if independent_agent_name not in _INDEPENDENT_AGENT_RUNNERS:
            raise HTTPException(
                status_code=422,
                detail=_INDEPENDENT_AGENT_BLOCKED_REASONS.get(
                    independent_agent_name,
                    "This agent does not support independent execution.",
                ),
            )
        definition = registry.get(independent_agent_name)
        if definition is None:
            raise HTTPException(status_code=404, detail="Registered research agent not found")
        if not registry.is_available(db, definition, saved_instagram=reviewed_instagram is not None):
            status = next(
                (item for item in agent_status if item["name"] == independent_agent_name),
                {},
            )
            raise HTTPException(
                status_code=409,
                detail=status.get("reason") or "This research agent is unavailable.",
            )
        if independent_agent_name == "crawler" and not request.source_ids and not request.competitor_ids:
            raise HTTPException(status_code=422, detail="Select an approved website source or competitor to run the Crawler.")
        if independent_agent_name == "crawler" and request.competitor_ids:
            approved_competitor_ids = set(db.scalars(
                select(SourceUrlApproval.competitor_id).where(
                    SourceUrlApproval.owner_user_id == actor.id,
                    SourceUrlApproval.competitor_id.in_(request.competitor_ids),
                    SourceUrlApproval.scope == "COMPETITOR_CRAWL",
                    SourceUrlApproval.status == "APPROVED",
                ).distinct()
            ).all())
            if not set(request.competitor_ids).issubset(approved_competitor_ids):
                raise HTTPException(
                    status_code=422,
                    detail="Approve at least one crawl URL in each competitor profile before running Crawler.",
                )
        if independent_agent_name == "discover" and (
            (context is None and request.company_snapshot is None)
            or request.geographic_scope.tier is None
        ):
            raise HTTPException(
                status_code=422,
                detail="Discover requires company details and a geographic scope.",
            )
        if independent_agent_name == "discover" and request.company_snapshot is not None:
            geo = request.geographic_scope
            if geo.country != "India" or (geo.city and not geo.state):
                raise HTTPException(
                    status_code=422,
                    detail="Standalone Discover supports India-wide, state, or city scope; select a state before a city.",
                )
        if independent_agent_name in _INSTAGRAM_AGENT_RUNNERS and context is None:
            raise HTTPException(
                status_code=422,
                detail="Select a Company Context to associate the Instagram run with your workspace.",
            )

        provider_name = "registered_agent"
        model_name = independent_agent_name
        provider_mode = "DIRECT_AGENT"
        permitted_source_refs = (
            [INSTAGRAM_SOURCE_REF]
            if independent_agent_name in _INSTAGRAM_AGENT_RUNNERS
            else (
                [f"competitor:{item}" for item in request.competitor_ids]
                + [f"website:{item}" for item in request.source_ids]
                if independent_agent_name == "crawler"
                else (
                    ([f"context:{context.id}"] if context else [])
                    + (
                        [company_website_reference(request.company_snapshot.website)]
                        if request.company_snapshot is not None
                        else []
                    )
                    + [f"competitor:{item}" for item in request.competitor_ids]
                    + [f"website:{item}" for item in request.source_ids]
                )
            )
        )
        if independent_agent_name == "crawler" and request.competitor_ids:
            approval_ids = db.scalars(
                select(SourceUrlApproval.id).where(
                    SourceUrlApproval.owner_user_id == actor.id,
                    SourceUrlApproval.competitor_id.in_(request.competitor_ids),
                    SourceUrlApproval.scope == "COMPETITOR_CRAWL",
                    SourceUrlApproval.status == "APPROVED",
                )
            ).all()
            permitted_source_refs.extend(f"competitor_url:{approval_id}" for approval_id in approval_ids)
        planned_task = PlanTask(
            task_id=f"independent-{independent_agent_name}",
            objective=request.objective[:1000],
            selected_agent=independent_agent_name,
            permitted_source_refs=permitted_source_refs,
            focus_areas=request.research_focus,
            explanation=definition.responsibility,
        )
        tasks = [planned_task]
        if independent_agent_name == POST_ANALYST:
            collector = PlanTask(
                task_id="instagram-post-collection",
                objective=(
                    "Load only the reviewed posts from the saved Instagram collection."
                    if reviewed_instagram is not None else "Collect recent posts from the selected Instagram account."
                ),
                selected_agent="instagram",
                permitted_source_refs=[INSTAGRAM_SOURCE_REF],
                focus_areas=request.research_focus,
                explanation=(
                    "Reuse the selected posts from the saved collection."
                    if reviewed_instagram is not None else "Collect post evidence before analyzing it."
                ),
            )
            planned_task.dependencies = [collector.task_id]
            tasks.insert(0, collector)
        plan = ResearchPlan(
            tasks=tasks,
            explanation=f"Independent execution of the {independent_agent_name} agent.",
        )
    elif request.reddit and request.reddit.only:
        # Direct mode never calls a chat planner or activates other agents.
        provider_name, model_name, provider_mode = "registered_agent", "reddit", "DIRECT_AGENT"
        plan = ResearchPlan(tasks=[reddit_task], explanation=reddit_task.explanation)
    else:
        provider_name, model_name, api_key = chat_provider_configuration(settings)
        try:
            provider = resolve_chat_provider(provider_name, settings.ENVIRONMENT, api_key)
        except ProviderNotConfiguredError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        provider_name = provider.provider_name
        provider_mode = provider.provider_mode

        planner_context = None
        if context is not None:
            profile = context.profile or {}
            selected_profile = {
                key: profile[key]
                for key in (
                    "business_description",
                    "mission",
                    "vision",
                    "market_positioning",
                )
                if isinstance(profile.get(key), str) and profile[key].strip()
            }
            offerings = db.execute(
                select(
                    CompanyOffering.offering_type,
                    CompanyOffering.name,
                    CompanyOffering.description,
                )
                .where(
                    CompanyOffering.owner_user_id == actor.id,
                    CompanyOffering.company_context_id == context.id,
                )
                .order_by(CompanyOffering.name)
                .limit(50)
            ).all()
            planner_context = {
                "name": context.name,
                "website": context.website,
                "industry": context.industry,
                "description": context.description,
                "profile": selected_profile,
                "offerings": [
                    {
                        "type": offering.offering_type,
                        "name": offering.name,
                        "description": offering.description,
                    }
                    for offering in offerings
                ],
            }
        try:
            plan = plan_research(
                request=request,
                provider=provider,
                settings=settings,
                registry=registry,
                agent_status=agent_status,
                company_context=planner_context,
            )
        except PlannerError as exc:
            status_code = 503 if exc.code == "ESSENTIAL_AGENT_UNAVAILABLE" else 422
            raise HTTPException(status_code=status_code, detail={"code": exc.code, "message": str(exc)}) from exc
        except ProviderUnavailableError as exc:
            raise HTTPException(
                status_code=503,
                detail="The configured research planning provider is unavailable.",
            ) from exc

    if request.reddit and not request.reddit.only:
        if len(plan.tasks) >= 24:
            raise HTTPException(422, "Reduce research scope to include Reddit.")
        # No dependency on Reddit for synthesis. A provider outage cannot block other sources.
        plan.tasks.append(reddit_task)
    now = utc_now()
    iteration_id = uuid.uuid4()
    if request.company_snapshot is not None:
        context_snapshot = {
            "entry_mode": "standalone",
            "name": request.company_snapshot.name,
            "website": request.company_snapshot.website,
            "industry": None,
            "description": None,
            "products": [{"name": product} for product in request.company_snapshot.products],
        }
    elif context is not None:
        context_snapshot = {
            "id": str(context.id),
            "name": context.name,
            "website": context.website,
            "industry": context.industry,
            "description": context.description,
        }
    else:
        context_snapshot = None
    if request.reddit:
        context_snapshot = {**context_snapshot, "reddit": request.reddit.model_dump()}
    if request.instagram_username:
        context_snapshot = {**(context_snapshot or {}), "instagram_username": request.instagram_username}
    if reviewed_instagram is not None:
        context_snapshot = {
            **(context_snapshot or {}),
            "reviewed_instagram": reviewed_instagram.model_dump(mode="json"),
            "instagram_collection": instagram_collection,
        }
    job = ResearchJob(
        id=uuid.uuid4(),
        owner_user_id=actor.id,
        company_context_id=context.id if context else None,
        context_snapshot=context_snapshot,
        objective=request.objective,
        status="PLANNED",
        competitor_ids=[str(value) for value in request.competitor_ids],
        source_ids=[str(value) for value in request.source_ids],
        geographic_scope=request.geographic_scope.model_dump(mode="json", exclude_none=True),
        research_focus=request.research_focus,
        user_constraints=request.user_constraints,
        current_iteration=1,
        current_agent=None,
        progress_percent=0,
        pause_requested=False,
        stop_requested=False,
        provider_name=provider_name,
        model_name=model_name,
        provider_mode=provider_mode,
        created_at=now,
        updated_at=now,
    )
    iteration = ResearchIteration(
        id=iteration_id,
        owner_user_id=actor.id,
        research_job_id=job.id,
        iteration_number=1,
        status="PLANNED",
        plan=plan.model_dump(mode="json"),
        provider_name=provider_name,
        model_name=model_name,
        provider_mode=provider_mode,
        token_usage={},
        created_at=now,
    )
    # The tasks and event reference these rows by ID. Insert the parents first
    # while keeping the complete plan in one transaction.
    db.add(job)
    db.flush()
    db.add(iteration)
    db.flush()
    for planned in plan.tasks:
        definition = registry.get(planned.selected_agent)
        if definition is None:
            raise HTTPException(status_code=422, detail="Planner selected an unregistered agent")
        db.add(
            _make_task(
                owner_id=actor.id,
                iteration_id=iteration.id,
                planned=planned,
                definition=definition,
                now=now,
            )
        )
    db.add(
        ResearchEvent(
            owner_user_id=actor.id,
            research_job_id=job.id,
            iteration_id=iteration.id,
            event_type="job.planned",
            message="Research plan created; review it before starting execution.",
            data={
                "provider_name": provider_name,
                "provider_mode": provider_mode,
                "task_count": len(plan.tasks),
                "limitations": plan.limitations,
            },
            created_at=now,
        )
    )
    db.commit()
    db.refresh(job)
    return job


def create_reviewed_instagram_analysis(
    db: Session, actor: UserAccount, collection: ResearchJob, body: InstagramAnalysisRequest,
) -> ResearchJob:
    if not collection.company_context_id or (collection.context_snapshot or {}).get("reviewed_instagram"):
        raise HTTPException(status_code=422, detail="Select posts from an Instagram collection with a Company Context.")
    tasks = db.scalars(
        select(ResearchTask)
        .join(ResearchIteration, ResearchIteration.id == ResearchTask.iteration_id)
        .where(
            ResearchIteration.id == body.iteration_id,
            ResearchIteration.research_job_id == collection.id,
            ResearchIteration.owner_user_id == actor.id,
            ResearchTask.owner_user_id == actor.id,
            ResearchTask.agent_name == "instagram",
            ResearchTask.status == "COMPLETED",
        ).order_by(ResearchTask.id)
    ).all()
    raw = next((
        item.result["instagram_snapshot"] for item in tasks
        if item.permitted_sources == [INSTAGRAM_SOURCE_REF] and (item.result or {}).get("instagram_snapshot")
    ), None)
    if raw is None:
        raise HTTPException(status_code=409, detail="Fetch Instagram posts before starting the analysis.")
    snapshot = InstagramReviewSnapshot.model_validate(raw)
    posts = [
        post.model_copy(update={"post_type": body.selected_posts[post.id]})
        for post in snapshot.posts if post.id in body.selected_posts and post.permalink
    ]
    if len(posts) != len(body.selected_posts):
        raise HTTPException(status_code=422, detail="Every selected post must have a permalink in this collection.")
    if len({post.permalink for post in posts}) != len(posts):
        raise HTTPException(status_code=422, detail="Select each original Instagram post only once.")
    request = CreateResearchRequest(
        company_context_id=collection.company_context_id,
        objective=body.objective,
        instagram_username=snapshot.profile.username if snapshot.account_mode == "competitor" else None,
        research_focus=["Social media strategy", "Content patterns"],
    )
    return create_research_job(
        db, actor, request,
        independent_agent_name=POST_ANALYST,
        reviewed_instagram=snapshot.model_copy(update={"posts": posts, "insights": {}}),
        instagram_collection={"job_id": str(collection.id), "iteration_id": str(body.iteration_id)},
    )


def _make_task(
    *,
    owner_id: uuid.UUID,
    iteration_id: uuid.UUID,
    planned: PlanTask,
    definition: AgentDefinition,
    now: datetime,
) -> ResearchTask:
    skipped = planned.availability_status == "SKIPPED"
    return ResearchTask(
        owner_user_id=owner_id,
        iteration_id=iteration_id,
        task_key=planned.task_id,
        objective=planned.objective,
        agent_name=planned.selected_agent,
        input_requirements=planned.input_requirements,
        dependencies=planned.dependencies,
        focus_areas=planned.focus_areas,
        permitted_sources=planned.permitted_source_refs,
        execution_priority=planned.execution_priority,
        parallelizable=planned.parallel_execution_possible,
        approval_required=planned.user_approval_required,
        status="SKIPPED" if skipped else "PENDING",
        retry_count=0,
        max_retries=definition.max_retries,
        timeout_seconds=definition.timeout_seconds,
        error_message=planned.availability_reason if skipped else None,
        created_at=now,
        updated_at=now,
        completed_at=now if skipped else None,
    )


def serialize_job(
    db: Session,
    job: ResearchJob,
    *,
    include_detail: bool = False,
) -> dict[str, Any]:
    iterations = db.scalars(
        select(ResearchIteration)
        .where(
            ResearchIteration.owner_user_id == job.owner_user_id,
            ResearchIteration.research_job_id == job.id,
        )
        .order_by(ResearchIteration.iteration_number)
    ).all()
    result: dict[str, Any] = {
        "id": job.id,
        "objective": job.objective,
        "status": job.status,
        "company_context_id": job.company_context_id,
        "context_snapshot": job.context_snapshot,
        "competitor_ids": job.competitor_ids or [],
        "source_ids": job.source_ids or [],
        "geographic_scope": job.geographic_scope or {},
        "research_focus": job.research_focus or [],
        "user_constraints": job.user_constraints or [],
        "current_iteration": job.current_iteration,
        "current_agent": job.current_agent,
        "progress_percent": job.progress_percent,
        "provider_name": job.provider_name,
        "model_name": job.model_name,
        "provider_mode": job.provider_mode,
        "created_at": job.created_at,
        "updated_at": job.updated_at,
        "completed_at": job.completed_at,
        "iterations": [
            {
                "id": iteration.id,
                "iteration_number": iteration.iteration_number,
                "status": iteration.status,
                "provider_name": iteration.provider_name,
                "model_name": iteration.model_name,
                "provider_mode": iteration.provider_mode,
                "token_usage": iteration.token_usage or {},
                "created_at": iteration.created_at,
                "started_at": iteration.started_at,
                "completed_at": iteration.completed_at,
            }
            for iteration in iterations
        ],
    }
    if include_detail and iterations:
        current = next(
            (item for item in iterations if item.iteration_number == job.current_iteration),
            iterations[-1],
        )
        result["current_iteration_detail"] = _serialize_iteration(db, job, current)
    return result


def serialize_iteration_detail(
    db: Session,
    job: ResearchJob,
    iteration_id: uuid.UUID,
) -> dict[str, Any]:
    iteration = db.scalar(
        select(ResearchIteration).where(
            ResearchIteration.id == iteration_id,
            ResearchIteration.owner_user_id == job.owner_user_id,
            ResearchIteration.research_job_id == job.id,
        )
    )
    if iteration is None:
        raise HTTPException(status_code=404, detail="Research iteration not found")
    return _serialize_iteration(db, job, iteration)


def _serialize_iteration(
    db: Session,
    job: ResearchJob,
    iteration: ResearchIteration,
) -> dict[str, Any]:
    plan = ResearchPlan.model_validate(iteration.plan)
    tasks = db.scalars(
        select(ResearchTask)
        .where(
            ResearchTask.owner_user_id == job.owner_user_id,
            ResearchTask.iteration_id == iteration.id,
        )
        .order_by(ResearchTask.execution_priority, ResearchTask.created_at)
    ).all()
    plan_by_task = {item.task_id: item for item in plan.tasks}
    runs = db.scalars(
        select(ResearchAgentRun)
        .where(
            ResearchAgentRun.owner_user_id == job.owner_user_id,
            ResearchAgentRun.iteration_id == iteration.id,
        )
        .order_by(ResearchAgentRun.started_at, ResearchAgentRun.attempt)
    ).all()
    findings = db.scalars(
        select(ResearchFinding)
        .where(
            ResearchFinding.owner_user_id == job.owner_user_id,
            ResearchFinding.research_job_id == job.id,
            ResearchFinding.iteration_id == iteration.id,
        )
        .order_by(ResearchFinding.created_at, ResearchFinding.id)
    ).all()
    research_result = db.scalar(
        select(ResearchResult).where(
            ResearchResult.owner_user_id == job.owner_user_id,
            ResearchResult.research_job_id == job.id,
            ResearchResult.iteration_id == iteration.id,
        )
    )
    events = db.scalars(
        select(ResearchEvent)
        .where(
            ResearchEvent.owner_user_id == job.owner_user_id,
            ResearchEvent.research_job_id == job.id,
            ResearchEvent.iteration_id == iteration.id,
        )
        .order_by(ResearchEvent.id)
        .limit(500)
    ).all()
    checkpoints = db.scalars(
        select(ResearchCheckpoint)
        .where(
            ResearchCheckpoint.owner_user_id == job.owner_user_id,
            ResearchCheckpoint.research_job_id == job.id,
            ResearchCheckpoint.iteration_id == iteration.id,
        )
        .order_by(ResearchCheckpoint.created_at, ResearchCheckpoint.id)
        .limit(200)
    ).all()
    tool_runs = db.scalars(
        select(ResearchToolExecution)
        .where(
            ResearchToolExecution.owner_user_id == job.owner_user_id,
            ResearchToolExecution.research_job_id == job.id,
            ResearchToolExecution.iteration_id == iteration.id,
        )
        .order_by(ResearchToolExecution.started_at, ResearchToolExecution.id)
        .limit(500)
    ).all()
    return {
        "id": iteration.id,
        "iteration_number": iteration.iteration_number,
        "status": iteration.status,
        "plan": iteration.plan,
        "plan_explanation": plan.explanation,
        "limitations": plan.limitations,
        "provider_name": iteration.provider_name,
        "model_name": iteration.model_name,
        "provider_mode": iteration.provider_mode,
        "token_usage": iteration.token_usage or {},
        "created_at": iteration.created_at,
        "started_at": iteration.started_at,
        "completed_at": iteration.completed_at,
        "tasks": [
            {
                "id": task.id,
                "task_id": task.task_key,
                "objective": task.objective,
                "agent": task.agent_name,
                "explanation": plan_by_task[task.task_key].explanation,
                "status": task.status,
                "dependencies": task.dependencies or [],
                "focus_areas": task.focus_areas or [],
                "permitted_sources": task.permitted_sources or [],
                "execution_priority": task.execution_priority,
                "parallelizable": task.parallelizable,
                "approval_required": task.approval_required,
                "approved_by_user_id": task.approved_by_user_id,
                "retry_count": task.retry_count,
                "max_retries": task.max_retries,
                "result": task.result,
                "error_message": task.error_message,
                "started_at": task.started_at,
                "completed_at": task.completed_at,
            }
            for task in tasks
        ],
        "agent_runs": [
            {
                "id": run.id,
                "task_id": run.task_id,
                "agent": run.agent_name,
                "attempt": run.attempt,
                "status": run.status,
                "input": run.input_metadata,
                "output": run.output_metadata,
                "provider_name": run.provider_name,
                "model_name": run.model_name,
                "provider_mode": run.provider_mode,
                "token_usage": run.token_usage or {},
                "error_message": run.error_message,
                "started_at": run.started_at,
                "completed_at": run.completed_at,
            }
            for run in runs
        ],
        "findings": [
            {
                "id": finding.id,
                "task_id": finding.task_id,
                "title": finding.title,
                "summary": finding.summary,
                "statement": finding.summary,
                "explanation": finding.explanation,
                "category": finding.category,
                "finding_type": finding.finding_type,
                "competitor_id": finding.competitor_id,
                "evidence": finding.evidence or [],
                "source_refs": finding.source_refs or [],
                "confidence": finding.confidence,
                "confidence_level": finding.confidence_level,
                "confidence_explanation": finding.confidence_explanation,
                "evidence_strength": finding.evidence_strength,
                "independent_source_count": finding.independent_source_count,
                "is_simulated": finding.is_simulated,
                "review_status": finding.review_status,
                "reviewer_user_id": finding.reviewer_user_id,
                "reviewed_at": finding.reviewed_at,
                "first_observed_at": finding.first_observed_at,
                "last_observed_at": finding.last_observed_at,
                "created_at": finding.created_at,
            }
            for finding in findings
        ],
        "result": _serialize_result(research_result) if research_result else None,
        "events": [
            {
                "id": event.id,
                "event_type": event.event_type,
                "task_id": event.task_id,
                "message": event.message,
                "data": event.data or {},
                "created_at": event.created_at,
            }
            for event in events
        ],
        "checkpoints": [
            {
                "id": item.id,
                "checkpoint_node": item.checkpoint_node,
                "next_nodes": item.next_nodes or [],
                "state_summary": item.state_summary or {},
                "created_at": item.created_at,
            }
            for item in checkpoints
        ],
        "tool_executions": [
            {
                "id": item.id,
                "task_id": item.task_id,
                "tool_name": item.tool_name,
                "status": item.status,
                "error_message": item.error_message,
                "duration_ms": item.duration_ms,
                "started_at": item.started_at,
                "completed_at": item.completed_at,
            }
            for item in tool_runs
        ],
    }


def _serialize_result(row: ResearchResult) -> dict[str, Any]:
    return {
        "id": row.id,
        "summary": row.summary,
        "finding_ids": row.finding_ids or [],
        "source_refs": row.source_refs or [],
        "provider_name": row.provider_name,
        "model_name": row.model_name,
        "provider_mode": row.provider_mode,
        "is_simulated": row.is_simulated,
        "review_status": row.review_status,
        "reviewer_user_id": row.reviewer_user_id,
        "reviewed_at": row.reviewed_at,
        "created_at": row.created_at,
    }


def start_research_job(
    db: Session,
    actor: UserAccount,
    job: ResearchJob,
    background_tasks: BackgroundTasks,
) -> dict[str, Any]:
    require_research_feature(db, actor, "start")
    if job.status != "PLANNED":
        raise HTTPException(status_code=409, detail="Only a planned research job can be started")
    iteration = _current_iteration(db, job)
    prepare_research_dispatch(job)
    job.updated_at = utc_now()
    _add_event(db, job, iteration, "job.queued", "Research job was queued for execution.")
    db.commit()
    _queue_or_fail(db, actor, job, iteration, background_tasks)
    return serialize_job(db, job, include_detail=True)


def pause_research_job(db: Session, actor: UserAccount, job: ResearchJob) -> dict[str, Any]:
    require_research_feature(db, actor, "pause")
    if job.status != "RUNNING":
        raise HTTPException(status_code=409, detail="Only a running research job can be paused")
    iteration = _current_iteration(db, job)
    job.pause_requested = True
    job.updated_at = utc_now()
    _add_event(db, job, iteration, "job.pause_requested", "Pause requested; active tasks will finish first.")
    db.commit()
    return serialize_job(db, job)


def resume_research_job(
    db: Session,
    actor: UserAccount,
    job: ResearchJob,
    background_tasks: BackgroundTasks,
) -> dict[str, Any]:
    require_research_feature(db, actor, "resume")
    if job.status != "PAUSED":
        raise HTTPException(status_code=409, detail="Only a paused research job can be resumed")
    iteration = _current_iteration(db, job)
    job.pause_requested = False
    prepare_research_dispatch(job, {"action": "continue"})
    job.updated_at = utc_now()
    _add_event(db, job, iteration, "job.resume_requested", "Research job was queued to resume from its checkpoint.")
    db.commit()
    _queue_or_fail(db, actor, job, iteration, background_tasks)
    return serialize_job(db, job, include_detail=True)


def stop_research_job(
    db: Session,
    actor: UserAccount,
    job: ResearchJob,
    background_tasks: BackgroundTasks,
) -> dict[str, Any]:
    require_research_feature(db, actor, "stop")
    if job.status in {"COMPLETED", "PARTIAL", "FAILED", "STOPPED"}:
        raise HTTPException(status_code=409, detail="This research job is already finished")
    iteration = _current_iteration(db, job)
    job.stop_requested = True
    job.pause_requested = False
    job.updated_at = utc_now()
    if job.status == "PLANNED":
        tasks = db.scalars(
            select(ResearchTask).where(
                ResearchTask.owner_user_id == actor.id,
                ResearchTask.iteration_id == iteration.id,
            )
        ).all()
        for task in tasks:
            if task.status not in {"COMPLETED", "SKIPPED", "FAILED", "REJECTED", "STOPPED"}:
                task.status = "STOPPED"
                task.completed_at = utc_now()
        iteration.status = "STOPPED"
        iteration.completed_at = utc_now()
        job.status = "STOPPED"
        job.completed_at = utc_now()
        _add_event(db, job, iteration, "job.stopped", "Planned research job stopped by the user.")
        db.commit()
        return serialize_job(db, job, include_detail=True)

    _add_event(db, job, iteration, "job.stop_requested", "Stop requested; active tasks will stop at the next checkpoint.")
    waiting_resume: dict[str, Any] | None = None
    if job.status == "PAUSED":
        waiting_resume = {"action": "stop"}
    elif job.status == "WAITING_APPROVAL":
        waiting_resume = {
            "approved": False,
            "note": "The research job was stopped by the user.",
            "reviewer_user_id": str(actor.id),
        }
    if waiting_resume is not None:
        prepare_research_dispatch(job, waiting_resume)
    db.commit()
    if waiting_resume is not None:
        _queue_or_fail(db, actor, job, iteration, background_tasks)
    return serialize_job(db, job, include_detail=True)


def approve_research_task(
    db: Session,
    actor: UserAccount,
    job: ResearchJob,
    task_id: uuid.UUID,
    request: TaskApprovalRequest,
    background_tasks: BackgroundTasks,
) -> dict[str, Any]:
    require_research_feature(db, actor, "approve")
    if job.status != "WAITING_APPROVAL":
        raise HTTPException(status_code=409, detail="Research is not waiting for task approval")
    iteration = _current_iteration(db, job)
    task = db.scalar(
        select(ResearchTask).where(
            ResearchTask.id == task_id,
            ResearchTask.owner_user_id == actor.id,
            ResearchTask.iteration_id == iteration.id,
            ResearchTask.status == "WAITING_APPROVAL",
        )
    )
    if task is None:
        raise HTTPException(status_code=404, detail="Task awaiting approval not found")
    payload = {
        "approved": request.approved,
        "note": request.note,
        "reviewer_user_id": str(actor.id),
    }
    prepare_research_dispatch(job, payload)
    job.updated_at = utc_now()
    db.commit()
    _queue_or_fail(db, actor, job, iteration, background_tasks)
    return serialize_job(db, job, include_detail=True)


def retry_failed_task(
    db: Session,
    actor: UserAccount,
    job: ResearchJob,
    task_id: uuid.UUID,
    background_tasks: BackgroundTasks,
) -> dict[str, Any]:
    require_research_feature(db, actor, "retry")
    if job.status not in {"FAILED", "PARTIAL"}:
        raise HTTPException(status_code=409, detail="Only a failed or partial research job can retry a task")
    iteration = _current_iteration(db, job)
    tasks = db.scalars(
        select(ResearchTask).where(
            ResearchTask.owner_user_id == actor.id,
            ResearchTask.iteration_id == iteration.id,
        )
    ).all()
    by_id = {task.task_key: task for task in tasks}
    target = next((task for task in tasks if task.id == task_id), None)
    if target is None:
        raise HTTPException(status_code=404, detail="Research task not found")
    if target.status != "FAILED":
        raise HTTPException(status_code=409, detail="Only a failed task can be retried")

    reset_ids = {target.task_key}
    while True:
        dependent_ids = {
            task.task_key
            for task in tasks
            if task.task_key not in reset_ids
            and any(dependency in reset_ids for dependency in task.dependencies)
        }
        if not dependent_ids:
            break
        reset_ids.update(dependent_ids)

    for task_key in reset_ids:
        task = by_id[task_key]
        if task is target or task.status in {"SKIPPED", "FAILED", "RETRYING"}:
            task.status = "PENDING"
            task.error_message = None
            task.completed_at = None
            task.started_at = None
            task.retry_count = 0
            task.updated_at = utc_now()
        elif task.status == "COMPLETED":
            raise HTTPException(
                status_code=409,
                detail="A dependent task already completed; use a new analysis iteration instead.",
            )
    prepare_research_dispatch(job)
    job.pause_requested = False
    job.stop_requested = False
    job.completed_at = None
    job.current_agent = None
    job.updated_at = utc_now()
    iteration.status = "PLANNED"
    iteration.completed_at = None
    _add_event(
        db,
        job,
        iteration,
        "task.retry_requested",
        f"Failed task {target.task_key} and its unfinished dependents were queued for retry.",
        data={"task_id": str(target.id), "reset_task_ids": sorted(reset_ids)},
    )
    db.commit()
    _queue_or_fail(db, actor, job, iteration, background_tasks)
    return serialize_job(db, job, include_detail=True)


def reanalyze_research_job(
    db: Session,
    actor: UserAccount,
    job: ResearchJob,
    background_tasks: BackgroundTasks,
) -> dict[str, Any]:
    require_research_feature(db, actor, "create")
    if job.status not in {"COMPLETED", "PARTIAL", "FAILED", "STOPPED"}:
        raise HTTPException(status_code=409, detail="Only a finished research job can start a new iteration")
    previous = _current_iteration(db, job)
    plan = ResearchPlan.model_validate(previous.plan)
    settings = get_settings()
    registry = AgentRegistry(
        timeout_seconds=settings.RESEARCH_AGENT_TIMEOUT_SECONDS,
        max_retries=settings.RESEARCH_MAX_AGENT_RETRIES,
        db=db,
    )
    number = previous.iteration_number + 1
    now = utc_now()
    iteration = ResearchIteration(
        id=uuid.uuid4(),
        owner_user_id=actor.id,
        research_job_id=job.id,
        iteration_number=number,
        status="PLANNED",
        plan=plan.model_dump(mode="json"),
        provider_name=previous.provider_name,
        model_name=previous.model_name,
        provider_mode=previous.provider_mode,
        token_usage={},
        created_at=now,
    )
    db.add(iteration)
    db.flush()
    for planned in plan.tasks:
        definition = registry.get(planned.selected_agent)
        if definition is None:
            raise HTTPException(status_code=422, detail="A planned agent is no longer registered")
        db.add(_make_task(owner_id=actor.id, iteration_id=iteration.id, planned=planned, definition=definition, now=now))
    job.current_iteration = number
    prepare_research_dispatch(job)
    job.progress_percent = 0
    job.current_agent = None
    job.pause_requested = False
    job.stop_requested = False
    job.completed_at = None
    job.updated_at = now
    _add_event(
        db,
        job,
        iteration,
        "iteration.created",
        f"Reanalysis iteration {number} was created from the approved research plan.",
        data={"iteration_number": number},
    )
    db.commit()
    _queue_or_fail(db, actor, job, iteration, background_tasks)
    return serialize_job(db, job, include_detail=True)


def review_research_result(
    db: Session,
    actor: UserAccount,
    job: ResearchJob,
    result_id: uuid.UUID,
    request: ReviewRequest,
) -> dict[str, Any]:
    require_research_feature(db, actor, "review")
    row = db.scalar(
        select(ResearchResult).where(
            ResearchResult.id == result_id,
            ResearchResult.owner_user_id == actor.id,
            ResearchResult.research_job_id == job.id,
        )
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Research result not found")
    row.review_status = request.decision
    row.reviewer_user_id = actor.id
    row.reviewed_at = utc_now()
    iteration = db.scalar(
        select(ResearchIteration).where(
            ResearchIteration.id == row.iteration_id,
            ResearchIteration.owner_user_id == actor.id,
            ResearchIteration.research_job_id == job.id,
        )
    )
    if iteration is None:
        raise HTTPException(status_code=404, detail="Research iteration not found")
    _add_event(
        db,
        job,
        iteration,
        f"result.{request.decision.casefold()}",
        f"Research result was {request.decision.casefold()} by the user.",
        data={"result_id": str(row.id), "note": request.note},
    )
    db.commit()
    return _serialize_result(row)


def review_research_finding(
    db: Session,
    actor: UserAccount,
    job: ResearchJob,
    finding_id: uuid.UUID,
    request: FindingReviewRequest,
) -> dict[str, Any]:
    require_research_feature(db, actor, "review")
    from app.modules.research.finding_service import FindingReviewManager

    return FindingReviewManager().review(
        db,
        actor=actor,
        job=job,
        finding_id=finding_id,
        request=request,
    )


def set_agent_availability(
    db: Session,
    actor: UserAccount,
    agent_name: str,
    enabled: bool,
    reason: str | None,
    registry: AgentRegistry,
) -> dict[str, Any]:
    if actor.user_role != "SUPER_ADMIN":
        raise HTTPException(status_code=403, detail="Super Admin role required")
    definition = registry.get(agent_name)
    if definition is None:
        raise HTTPException(status_code=404, detail="Registered research agent not found")
    row = db.get(ResearchAgentAvailability, agent_name)
    if row is None:
        row = ResearchAgentAvailability(
            agent_name=agent_name,
            is_enabled=enabled,
            changed_by_user_id=actor.id,
            reason=reason,
            changed_at=utc_now(),
        )
        db.add(row)
    else:
        row.is_enabled = enabled
        row.changed_by_user_id = actor.id
        row.reason = reason
        row.changed_at = utc_now()
    db.commit()
    status_by_name = {
        item["name"]: item
        for item in registry.status(db)
    }
    return status_by_name[agent_name]


def research_options(db: Session, actor: UserAccount) -> dict[str, Any]:
    require_research_feature(db, actor, "read")
    require_context_feature(db, actor, "read")
    require_competitor_feature(db, actor, "read")
    contexts = db.scalars(
        select(CompanyContext)
        .where(CompanyContext.owner_user_id == actor.id)
        .order_by(CompanyContext.name)
    ).all()
    sources = db.scalars(
        select(CompanyWebsiteSource)
        .where(CompanyWebsiteSource.owner_user_id == actor.id)
        .order_by(CompanyWebsiteSource.source_url)
    ).all()
    competitors = db.scalars(
        select(Competitor)
        .where(
            Competitor.owner_user_id == actor.id,
            Competitor.approval_status == "APPROVED",
        )
        .order_by(Competitor.name)
    ).all()
    approved_crawl_urls: dict[uuid.UUID, list[dict[str, str]]] = {}
    for approval in db.scalars(
        select(SourceUrlApproval).where(
            SourceUrlApproval.owner_user_id == actor.id,
            SourceUrlApproval.competitor_id.in_([item.id for item in competitors]) if competitors else False,
            SourceUrlApproval.scope == "COMPETITOR_CRAWL",
            SourceUrlApproval.status == "APPROVED",
        )
    ).all():
        approved_crawl_urls.setdefault(approval.competitor_id, []).append(
            {"id": str(approval.id), "url": approval.url}
        )
    settings = get_settings()
    from app.modules.research.findings import get_finding_category_catalog

    registry = AgentRegistry(
        timeout_seconds=settings.RESEARCH_AGENT_TIMEOUT_SECONDS,
        max_retries=settings.RESEARCH_MAX_AGENT_RETRIES,
        db=db,
    )
    from app.modules.identity.keyring import instagram_source
    instagram, _, _ = instagram_source(db, get_settings())
    return {
        "connected_instagram_username": (instagram.config or {}).get("username") if instagram else None,
        "company_contexts": [
            {"id": row.id, "name": row.name, "industry": row.industry}
            for row in contexts
        ],
        "sources": [
            {
                "id": row.id,
                "company_context_id": row.company_context_id,
                "url": row.source_url,
                "status": row.status,
            }
            for row in sources
        ],
        "competitors": [
            {
                "id": row.id,
                "company_context_id": row.company_context_id,
                "name": row.name,
                "website": row.website,
                "industry": row.industry,
                "classification": row.classification,
                "instagram_username": (row.profile or {}).get("instagram_username"),
                "approved_crawl_urls": approved_crawl_urls.get(row.id, []),
            }
            for row in competitors
        ],
        "research_focus": list(RESEARCH_FOCUS_CATALOG),
        "discovery_provider": get_provider_availability(),
        "finding_categories": get_finding_category_catalog(),
        "agents": list_agent_availability(db, registry),
        "reddit_providers": reddit_providers(get_settings(), db, actor),
    }


def _current_iteration(db: Session, job: ResearchJob) -> ResearchIteration:
    iteration = db.scalar(
        select(ResearchIteration).where(
            ResearchIteration.owner_user_id == job.owner_user_id,
            ResearchIteration.research_job_id == job.id,
            ResearchIteration.iteration_number == job.current_iteration,
        )
    )
    if iteration is None:
        raise HTTPException(status_code=409, detail="Research job has no current iteration")
    return iteration


def _add_event(
    db: Session,
    job: ResearchJob,
    iteration: ResearchIteration,
    event_type: str,
    message: str,
    *,
    data: dict[str, Any] | None = None,
) -> None:
    db.add(
        ResearchEvent(
            owner_user_id=job.owner_user_id,
            research_job_id=job.id,
            iteration_id=iteration.id,
            event_type=event_type,
            message=message[:1000],
            data=data or {},
            created_at=utc_now(),
        )
    )


def _queue_or_fail(
    db: Session,
    actor: UserAccount,
    job: ResearchJob,
    iteration: ResearchIteration,
    background_tasks: BackgroundTasks,
) -> None:
    try:
        queue_research_graph(
            job_id=job.id,
            owner_user_id=actor.id,
            iteration_id=iteration.id,
            dispatch_id=job.dispatch_id,
            background_tasks=background_tasks,
        )
    except (ResearchExecutionError, RuntimeError) as exc:
        _add_event(
            db, job, iteration, "execution.queue_failed",
            "Research delivery failed. The queued command is available for operator recovery.",
        )
        db.commit()
        raise HTTPException(status_code=503, detail="Research delivery is unavailable. The job remains queued.") from exc
