"""Job lifecycle and durable research execution entry point."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import Settings, get_settings
from app.db.revision13.base import utc_now
from app.db.revision13.models import ResearchAgentRun, ResearchCheckpoint, ResearchEvent, ResearchIteration, ResearchJob, ResearchTask
from app.db.session import get_sessionmaker, session_scope
from app.modules.research.agents import AgentUnavailable
from app.modules.research.registry import AgentRegistry
from app.modules.research.tools import ResearchToolRegistry


class ResearchExecutionError(RuntimeError):
    pass


def _graph_runtime():
    """Only the process executing research needs LangGraph and its native serializer."""
    try:
        from langgraph.types import Command
        from app.modules.research.checkpoint import ResearchCheckpointManager
        from app.modules.research.graph import build_research_graph
    except ImportError as exc:
        if get_settings().RESEARCH_TASK_MODE == "background":
            return None
        raise ResearchExecutionError(
            "Research runtime unavailable. Check LangGraph and its serializer dependencies."
        ) from exc
    return Command, ResearchCheckpointManager, build_research_graph


def prepare_research_dispatch(job: ResearchJob, payload: dict[str, Any] | None = None) -> None:
    """Persist a new dispatch together with the job transition before publishing it."""
    job.status = "QUEUED"
    job.dispatch_id = uuid.uuid4()
    job.dispatch_payload = payload


def run_research_graph(
    job_id: str,
    owner_user_id: str,
    iteration_id: str,
    dispatch_id: str,
) -> None:
    """Claim and run one durable command for the current iteration."""
    runtime = _graph_runtime()
    settings = get_settings()
    sessionmaker = get_sessionmaker()
    job_uuid = uuid.UUID(job_id)
    owner_uuid = uuid.UUID(owner_user_id)
    iteration_uuid = uuid.UUID(iteration_id)
    dispatch_uuid = uuid.UUID(dispatch_id)
    with session_scope(sessionmaker) as db:
        iteration = db.scalar(
            select(ResearchIteration).where(
                ResearchIteration.id == iteration_uuid,
                ResearchIteration.owner_user_id == owner_uuid,
                ResearchIteration.research_job_id == job_uuid,
            )
        )
        if iteration is None:
            return
        claim = db.execute(
            update(ResearchJob).where(
                ResearchJob.id == job_uuid,
                ResearchJob.owner_user_id == owner_uuid,
                ResearchJob.current_iteration == iteration.iteration_number,
                ResearchJob.status == "QUEUED",
                ResearchJob.dispatch_id == dispatch_uuid,
            ).values(status="RUNNING", updated_at=utc_now())
        )
        if claim.rowcount != 1:
            return
        job = db.get(ResearchJob, job_uuid)
        resume_payload = job.dispatch_payload
        if resume_payload and db.scalar(select(ResearchCheckpoint.id).where(
            ResearchCheckpoint.iteration_id == iteration_uuid,
            ResearchCheckpoint.owner_user_id == owner_uuid,
            ResearchCheckpoint.checkpoint_id.like("local-%"),
        ).limit(1)):
            runtime = None
        iteration.status = "RUNNING"
        iteration.started_at = iteration.started_at or utc_now()
        db.add(
            ResearchEvent(
                owner_user_id=owner_uuid,
                research_job_id=job_uuid,
                iteration_id=iteration_uuid,
                event_type="execution.resumed" if resume_payload is not None else "execution.started",
                message="Research execution resumed." if resume_payload is not None else "Research execution started.",
                data={"iteration": iteration.iteration_number, "runner": "langgraph" if runtime else "local"},
                created_at=utc_now(),
            )
        )
        db.commit()

    with session_scope(sessionmaker) as db:
        registry = AgentRegistry(
            timeout_seconds=settings.RESEARCH_AGENT_TIMEOUT_SECONDS,
            max_retries=settings.RESEARCH_MAX_AGENT_RETRIES,
            db=db,
        )
    tools = ResearchToolRegistry(timeout_seconds=settings.CHAT_TOOL_TIMEOUT_SECONDS)
    try:
        if runtime is None:
            from app.modules.research.graph import run_local_research

            kind = run_local_research(
                sessionmaker=sessionmaker, registry=registry, tools=tools, resume=resume_payload,
                state={"job_id": job_id, "owner_user_id": owner_user_id, "iteration_id": iteration_id},
            )
            if kind:
                _apply_graph_outcome(sessionmaker=sessionmaker, job_id=job_uuid, owner_id=owner_uuid,
                                     iteration_id=iteration_uuid, kind=kind)
            return
        Command, ResearchCheckpointManager, build_research_graph = runtime
        manager = ResearchCheckpointManager(settings)
        config = manager.graph_config(str(iteration_uuid))
        with manager.open() as checkpointer:
            graph = build_research_graph(
                sessionmaker=sessionmaker,
                registry=registry,
                tools=tools,
                checkpointer=checkpointer,
            )
            if resume_payload is None:
                graph_input: dict[str, Any] | Command = {
                    "job_id": str(job_uuid),
                    "owner_user_id": str(owner_uuid),
                    "iteration_id": str(iteration_uuid),
                    "completed_task_ids": [],
                }
            else:
                graph_input = Command(resume=resume_payload)
            result = graph.invoke(graph_input, config=config)
            manager.persist_history(
                graph=graph,
                config=config,
                sessionmaker=sessionmaker,
                owner_user_id=owner_uuid,
                job_id=job_uuid,
                iteration_id=iteration_uuid,
            )
        _apply_graph_outcome(
            sessionmaker=sessionmaker,
            job_id=job_uuid,
            owner_id=owner_uuid,
            iteration_id=iteration_uuid,
            kind=result["__interrupt__"][0].value["kind"] if result.get("__interrupt__") else None,
        )
    except (
        AgentUnavailable,
        ResearchExecutionError,
        SQLAlchemyError,
        ValueError,
        RuntimeError,
    ) as exc:
        _mark_execution_failed(
            sessionmaker=sessionmaker,
            job_id=job_uuid,
            owner_id=owner_uuid,
            iteration_id=iteration_uuid,
            error=exc,
        )
        raise


def _apply_graph_outcome(
    *,
    sessionmaker,
    job_id: uuid.UUID,
    owner_id: uuid.UUID,
    iteration_id: uuid.UUID,
    kind: str | None,
) -> None:
    with session_scope(sessionmaker) as db:
        job = db.scalar(
            select(ResearchJob).where(
                ResearchJob.id == job_id,
                ResearchJob.owner_user_id == owner_id,
            )
        )
        iteration = db.scalar(
            select(ResearchIteration).where(
                ResearchIteration.id == iteration_id,
                ResearchIteration.owner_user_id == owner_id,
                ResearchIteration.research_job_id == job_id,
            )
        )
        if job is None or iteration is None:
            raise ResearchExecutionError("The authorized research job disappeared during execution.")
        if kind is None:
            return
        if job.stop_requested:
            from app.modules.research.graph import _stop_job

            _stop_job(db, job, iteration)
            return
        if kind == "pause":
            job.status = "PAUSED"
            iteration.status = "PAUSED"
            job.pause_requested = False
            message = "Research paused at a durable checkpoint."
            event_type = "execution.paused"
        elif kind == "task_approval":
            job.status = "WAITING_APPROVAL"
            iteration.status = "WAITING_APPROVAL"
            message = "Research is waiting for user approval."
            event_type = "execution.awaiting_approval"
        else:
            raise ResearchExecutionError("LangGraph returned an unsupported interrupt type.")
        job.updated_at = utc_now()
        db.add(
            ResearchEvent(
                owner_user_id=owner_id,
                research_job_id=job_id,
                iteration_id=iteration_id,
                event_type=event_type,
                message=message,
                data={"kind": kind},
                created_at=utc_now(),
            )
        )
        db.commit()


def _mark_execution_failed(
    *,
    sessionmaker,
    job_id: uuid.UUID,
    owner_id: uuid.UUID,
    iteration_id: uuid.UUID,
    error: Exception,
    expected_status: str = "RUNNING",
) -> None:
    message = "Research execution was interrupted or failed. Review the run before retrying."
    with session_scope(sessionmaker) as db:
        job = db.scalar(
            select(ResearchJob).where(
                ResearchJob.id == job_id,
                ResearchJob.owner_user_id == owner_id,
            )
        )
        iteration = db.scalar(
            select(ResearchIteration).where(
                ResearchIteration.id == iteration_id,
                ResearchIteration.owner_user_id == owner_id,
                ResearchIteration.research_job_id == job_id,
            )
        )
        if job is None or iteration is None:
            raise ResearchExecutionError("Could not persist the research execution failure.")
        claim = db.execute(update(ResearchJob).where(
            ResearchJob.id == job_id,
            ResearchJob.owner_user_id == owner_id,
            ResearchJob.current_iteration == iteration.iteration_number,
            ResearchJob.status == expected_status,
        ).values(status="FAILED"))
        if claim.rowcount != 1:
            return
        job.current_agent = None
        job.completed_at = utc_now()
        iteration.status = "FAILED"
        iteration.completed_at = utc_now()
        running_tasks = db.scalars(
            select(ResearchTask).where(
                ResearchTask.owner_user_id == owner_id,
                ResearchTask.iteration_id == iteration_id,
                ResearchTask.status == "RUNNING",
            )
        ).all()
        for task in running_tasks:
            task.status = "FAILED"
            task.error_message = message
            task.completed_at = utc_now()
        db.execute(update(ResearchAgentRun).where(
            ResearchAgentRun.owner_user_id == owner_id,
            ResearchAgentRun.iteration_id == iteration_id,
            ResearchAgentRun.status == "RUNNING",
        ).values(status="FAILED", error_message=message, completed_at=utc_now()))
        db.add(
            ResearchEvent(
                owner_user_id=owner_id,
                research_job_id=job_id,
                iteration_id=iteration_id,
                event_type="execution.failed",
                message=f"Research execution failed: {message}",
                data={"error_type": type(error).__name__},
                created_at=utc_now(),
            )
        )
        db.commit()


def queue_research_graph(
    *,
    job_id: uuid.UUID,
    owner_user_id: uuid.UUID,
    iteration_id: uuid.UUID,
    dispatch_id: uuid.UUID,
    background_tasks=None,
) -> None:
    """Use Celery for configured deployments or FastAPI's local task runner."""
    settings: Settings = get_settings()
    if settings.RESEARCH_TASK_MODE == "celery":
        from app.modules.research.worker import enqueue_research_task

        enqueue_research_task(
            job_id=str(job_id),
            owner_user_id=str(owner_user_id),
            iteration_id=str(iteration_id),
            dispatch_id=str(dispatch_id),
        )
        return
    if background_tasks is None:
        raise ResearchExecutionError("FastAPI BackgroundTasks is required in local task mode.")
    # The background worker selects its runtime when it claims the dispatch.
    background_tasks.add_task(
        run_research_graph,
        str(job_id),
        str(owner_user_id),
        str(iteration_id),
        str(dispatch_id),
    )


def recover_interrupted_research_job(job_id: uuid.UUID) -> str:
    """Recover a specific job after the operator has stopped the previous executors."""
    factory = get_sessionmaker()
    with session_scope(factory) as db:
        job = db.get(ResearchJob, job_id)
        if job is None or job.status not in {"QUEUED", "RUNNING"}:
            raise ResearchExecutionError("Only a queued or running research job can be recovered")
        iteration = db.scalar(select(ResearchIteration).where(
            ResearchIteration.research_job_id == job.id,
            ResearchIteration.owner_user_id == job.owner_user_id,
            ResearchIteration.iteration_number == job.current_iteration,
        ))
        if iteration is None:
            raise ResearchExecutionError("The job has no current iteration")
        owner_id, iteration_id, dispatch_id = job.owner_user_id, iteration.id, job.dispatch_id
        status = job.status
        recover_queue = status == "QUEUED" and dispatch_id is not None

    if not recover_queue:
        _mark_execution_failed(
            sessionmaker=factory,
            job_id=job_id,
            owner_id=owner_id,
            iteration_id=iteration_id,
            error=ResearchExecutionError("Interrupted execution"),
            expected_status=status,
        )
        return "Marked interrupted execution failed. Completed work was preserved."
    if get_settings().RESEARCH_TASK_MODE == "celery":
        queue_research_graph(job_id=job_id, owner_user_id=owner_id, iteration_id=iteration_id, dispatch_id=dispatch_id)
        return "Resubmitted the persisted research command."
    run_research_graph(str(job_id), str(owner_id), str(iteration_id), str(dispatch_id))
    return "Processed the persisted research command."
