"""Shared scheduling and task execution for LangGraph and local research."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
from operator import add
from typing import Annotated, Any, NotRequired, TypedDict
import uuid

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select, update
from sqlalchemy.exc import SQLAlchemyError

from app.db.revision13.base import utc_now
from app.db.revision13.models import (
    ResearchAgentRun,
    ResearchCheckpoint,
    ResearchEvent,
    ResearchFinding,
    ResearchIteration,
    ResearchJob,
    ResearchResult,
    ResearchTask,
)
from app.db.session import session_scope
from app.modules.research.agents import (
    AgentExecutionContext,
    AgentResult,
    AgentUnavailable,
    execute_registered_agent,
)
from app.modules.research.findings import FindingExtractionService
from app.modules.research.registry import AgentRegistry
from app.modules.research.tools import ResearchScope, ResearchToolRegistry, ToolFailure
from app.modules.competitors.discovery_provider import (
    ProviderNotConfiguredError,
    ProviderUnavailableError,
    is_exa_evidence_reference,
)


_TERMINAL_TASKS = {"COMPLETED", "SKIPPED", "REJECTED", "FAILED", "STOPPED"}


class ResearchState(TypedDict):
    job_id: str
    owner_user_id: str
    iteration_id: str
    route: NotRequired[str]
    pending_task_ids: NotRequired[list[str]]
    current_agent: NotRequired[str | None]
    completed_task_ids: NotRequired[Annotated[list[str], add]]


class ApprovalResume(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approved: bool
    note: str | None = Field(default=None, max_length=500)
    reviewer_user_id: uuid.UUID


def _authorized_to_run(db, owner_id):
    from app.api.v1.deps import has_feature_permission
    from app.db.revision13.models import UserAccount
    owner = db.get(UserAccount, owner_id, populate_existing=True)
    return owner and owner.is_active and all(
        has_feature_permission(db, owner, "research", action) for action in ("read", "start")
    )


def _research_nodes(*, sessionmaker, registry: AgentRegistry, tools: ResearchToolRegistry, interrupt):
    def dispatch(state: ResearchState) -> dict[str, Any]:
        job_id = uuid.UUID(state["job_id"])
        owner_id = uuid.UUID(state["owner_user_id"])
        iteration_id = uuid.UUID(state["iteration_id"])

        while True:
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
                    return {"route": "DONE", "pending_task_ids": []}
                if job.stop_requested or not _authorized_to_run(db, owner_id):
                    _stop_job(db, job, iteration)
                    return {"route": "DONE", "pending_task_ids": []}
                should_pause = job.pause_requested
            if not should_pause:
                break
            interrupt(
                {"kind": "pause", "message": "Research is paused at a checkpoint and can be resumed."}
            )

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
                return {"route": "DONE", "pending_task_ids": []}
            tasks = db.scalars(
                select(ResearchTask)
                .where(
                    ResearchTask.owner_user_id == owner_id,
                    ResearchTask.iteration_id == iteration_id,
                )
                .order_by(ResearchTask.execution_priority, ResearchTask.created_at)
            ).all()
            status_by_key = {task.task_key: task.status for task in tasks}

            for task in tasks:
                if task.status not in {"PENDING", "READY"}:
                    continue
                failed_dependencies = [
                    dependency
                    for dependency in task.dependencies
                    if status_by_key.get(dependency) in {"FAILED", "STOPPED"}
                ]
                if failed_dependencies:
                    task.status = "SKIPPED"
                    task.error_message = "A required task failed or was stopped."
                    task.completed_at = utc_now()
                    _event(
                        db,
                        job,
                        iteration,
                        "task.skipped",
                        f"{task.agent_name} was skipped because a dependency did not complete.",
                        task=task,
                        data={"dependencies": failed_dependencies},
                    )
                    status_by_key[task.task_key] = task.status
            db.flush()

            terminal = [task for task in tasks if task.status in _TERMINAL_TASKS]
            if len(terminal) == len(tasks):
                _finish_job(db, job, iteration, tasks)
                return {
                    "route": "DONE",
                    "pending_task_ids": [],
                    "current_agent": None,
                }

            ready = [
                task
                for task in tasks
                if task.status in {"PENDING", "READY"}
                and all(status_by_key.get(dependency) in _TERMINAL_TASKS for dependency in task.dependencies)
            ]
            ready_without_approval = [
                task for task in ready
                if not task.approval_required or task.approved_by_user_id is not None
            ]
            if ready_without_approval:
                selected = _parallel_batch(ready_without_approval)
                for task in selected:
                    task.status = "READY"
                _set_progress(job, tasks)
                job.current_agent = ", ".join(dict.fromkeys(task.agent_name for task in selected))
                _event(
                    db,
                    job,
                    iteration,
                    "tasks.dispatched",
                    f"Dispatched {len(selected)} ready task(s).",
                    data={"task_ids": [str(task.id) for task in selected]},
                )
                db.commit()
                return {
                    "route": "EXECUTE",
                    "pending_task_ids": [str(task.id) for task in selected],
                    "current_agent": job.current_agent,
                }

            approval_task = next(
                (task for task in ready if task.approval_required and task.approved_by_user_id is None),
                None,
            )
            if approval_task is not None:
                approval_task.status = "WAITING_APPROVAL"
                # Publish the job's approval state only after the runner saves its checkpoint.
                job.current_agent = approval_task.agent_name
                _event(
                    db,
                    job,
                    iteration,
                    "task.awaiting_approval",
                    f"Approval is required before the {approval_task.agent_name} task can run.",
                    task=approval_task,
                    data={"task_id": str(approval_task.id)},
                )
                db.commit()
                return {
                    "route": "APPROVAL",
                    "pending_task_ids": [str(approval_task.id)],
                    "current_agent": approval_task.agent_name,
                }

            unresolved = [
                task for task in tasks
                if task.status not in _TERMINAL_TASKS and task.status != "WAITING_APPROVAL"
            ]
            if unresolved:
                for task in unresolved:
                    task.status = "SKIPPED"
                    task.error_message = "No runnable dependency path remains in the validated plan."
                    task.completed_at = utc_now()
                _event(
                    db,
                    job,
                    iteration,
                    "tasks.blocked",
                    "Tasks with unresolved dependencies were skipped.",
                    data={"task_ids": [str(task.id) for task in unresolved]},
                )
                db.commit()
                return {"route": "DISPATCH", "pending_task_ids": []}
            return {"route": "DONE", "pending_task_ids": []}

    def approval_gate(state: ResearchState) -> dict[str, Any]:
        task_id = _pending_task_id(state)
        owner_id = uuid.UUID(state["owner_user_id"])
        job_id = uuid.UUID(state["job_id"])
        iteration_id = uuid.UUID(state["iteration_id"])
        decision = ApprovalResume.model_validate(
            interrupt(
                {
                    "kind": "task_approval",
                    "task_id": str(task_id),
                    "agent": state.get("current_agent"),
                    "message": "Approve or reject this planned task before it executes.",
                },
                response_schema=ApprovalResume,
            )
        )
        with session_scope(sessionmaker) as db:
            job = _owned_job(db, job_id, owner_id)
            iteration = _owned_iteration(db, iteration_id, job_id, owner_id)
            task = db.scalar(
                select(ResearchTask).where(
                    ResearchTask.id == task_id,
                    ResearchTask.owner_user_id == owner_id,
                    ResearchTask.iteration_id == iteration_id,
                    ResearchTask.status == "WAITING_APPROVAL",
                )
            )
            if task is None:
                raise RuntimeError("The approved task is no longer waiting for review.")
            if decision.approved:
                task.status = "READY"
                task.approved_by_user_id = decision.reviewer_user_id
                task.approved_at = utc_now()
                message = f"The {task.agent_name} task was approved."
                event_type = "task.approved"
            else:
                task.status = "REJECTED"
                task.error_message = decision.note or "Rejected by the user."
                task.completed_at = utc_now()
                message = f"The {task.agent_name} task was rejected."
                event_type = "task.rejected"
            job.status = "RUNNING"
            iteration.status = "RUNNING"
            _event(db, job, iteration, event_type, message, task=task)
            db.commit()
        return {"route": "DISPATCH", "pending_task_ids": []}

    def execute_task(state: ResearchState) -> dict[str, Any]:
        job_id = uuid.UUID(state["job_id"])
        owner_id = uuid.UUID(state["owner_user_id"])
        iteration_id = uuid.UUID(state["iteration_id"])
        task_id = _pending_task_id(state)
        run_id: uuid.UUID | None = None
        job: ResearchJob | None = None
        task: ResearchTask | None = None
        iteration: ResearchIteration | None = None

        with session_scope(sessionmaker) as db:
            job = _owned_job(db, job_id, owner_id)
            iteration = _owned_iteration(db, iteration_id, job_id, owner_id)
            task = db.scalar(
                select(ResearchTask).where(
                    ResearchTask.id == task_id,
                    ResearchTask.owner_user_id == owner_id,
                    ResearchTask.iteration_id == iteration_id,
                )
            )
            if task is None or task.status == "COMPLETED":
                return {"completed_task_ids": []}
            if job.stop_requested or not _authorized_to_run(db, owner_id):
                task.status = "STOPPED"
                task.completed_at = utc_now()
                _event(db, job, iteration, "task.stopped", "Task was stopped before execution.", task=task)
                db.commit()
                return {"completed_task_ids": []}
            definition = registry.get(task.agent_name)
            if definition is None:
                _fail_task_without_run(db, job, iteration, task, "Unregistered agent.")
                return {"completed_task_ids": []}
            if not registry.is_available(
                db, definition, saved_instagram=bool((job.context_snapshot or {}).get("reviewed_instagram")),
            ):
                if definition.optional:
                    task.status = "SKIPPED"
                    task.error_message = (
                        "Reddit access was disabled or is no longer configured."
                        if task.agent_name == "reddit" else "Agent was disabled by Super Admin after planning."
                    )
                    task.completed_at = utc_now()
                    _event(db, job, iteration, "agent.skipped", task.error_message, task=task)
                    db.commit()
                    return {"completed_task_ids": [task.task_key]}
                _fail_task_without_run(
                    db,
                    job,
                    iteration,
                    task,
                    f"Essential agent '{task.agent_name}' became unavailable; ask a Super Admin to enable it.",
                )
                return {"completed_task_ids": []}

            claim = db.execute(
                update(ResearchTask)
                .where(
                    ResearchTask.id == task_id,
                    ResearchTask.owner_user_id == owner_id,
                    ResearchTask.status.in_(("READY", "PENDING")),
                )
                .values(status="RUNNING", started_at=utc_now(), updated_at=utc_now())
            )
            if claim.rowcount != 1:
                return {"completed_task_ids": []}
            latest_attempt = db.scalar(
                select(func.max(ResearchAgentRun.attempt)).where(
                    ResearchAgentRun.task_id == task_id
                )
            ) or 0
            run = ResearchAgentRun(
                owner_user_id=owner_id,
                iteration_id=iteration_id,
                task_id=task_id,
                agent_name=task.agent_name,
                attempt=latest_attempt + 1,
                status="RUNNING",
                input_metadata={
                    "objective": task.objective,
                    "permitted_source_refs": task.permitted_sources,
                    "focus_areas": task.focus_areas,
                },
                provider_name=task.permitted_sources[0] if task.agent_name == "reddit" else job.provider_name,
                model_name=None if task.agent_name == "reddit" else job.model_name,
                provider_mode="DIRECT_AGENT" if task.agent_name == "reddit" else job.provider_mode,
                token_usage={},
                started_at=utc_now(),
            )
            db.add(run)
            db.flush()
            run_id = run.id
            job.status = "RUNNING"
            iteration.status = "RUNNING"
            job.current_agent = task.agent_name
            _event(
                db,
                job,
                iteration,
                "agent.started",
                f"The {task.agent_name} agent started.",
                task=task,
                data={"attempt": run.attempt},
            )
            db.commit()

        if run_id is None or job is None or task is None or definition is None:
            raise RuntimeError("The research task could not be claimed for execution.")
        try:
            scope = ResearchScope(
                owner_user_id=owner_id,
                job_id=job_id,
                iteration_id=iteration_id,
                task_id=task_id,
                company_context_id=job.company_context_id,
                competitor_ids=tuple(uuid.UUID(value) for value in (job.competitor_ids or [])),
                source_ids=tuple(uuid.UUID(value) for value in (job.source_ids or [])),
            )
            execution_context = AgentExecutionContext(
                owner_user_id=owner_id,
                job=job,
                task=task,
                scope=scope,
                tools=tools,
            )
            executor = ThreadPoolExecutor(max_workers=1)
            future = executor.submit(
                execute_registered_agent,
                name=task.agent_name,
                context=execution_context,
                db_sessionmaker=sessionmaker,
            )
            try:
                output = future.result(timeout=task.timeout_seconds)
            finally:
                executor.shutdown(wait=False, cancel_futures=True)
            _validate_agent_output(task, output)
            _save_success(
                sessionmaker=sessionmaker,
                owner_id=owner_id,
                job_id=job_id,
                iteration_id=iteration_id,
                task_id=task_id,
                run_id=run_id,
                output=output,
            )
            return {"completed_task_ids": [task.task_key]}
        except (
            FutureTimeoutError,
            ToolFailure,
            AgentUnavailable,
            ProviderNotConfiguredError,
            ProviderUnavailableError,
            SQLAlchemyError,
            ValueError,
        ) as exc:
            _save_failure(
                sessionmaker=sessionmaker,
                owner_id=owner_id,
                job_id=job_id,
                iteration_id=iteration_id,
                task_id=task_id,
                run_id=run_id,
                error=exc,
                max_retries=task.max_retries,
            )
            return {"completed_task_ids": []}

    return dispatch, approval_gate, execute_task


def run_local_research(*, sessionmaker, registry, tools, state: ResearchState, resume) -> str | None:
    """Run ready tasks serially. Committed task rows are the resume cursor."""
    owner = uuid.UUID(state["owner_user_id"])
    iteration = uuid.UUID(state["iteration_id"])
    job = uuid.UUID(state["job_id"])

    class PauseRequested(Exception):
        pass

    def interrupt(value, **kwargs):
        if value["kind"] == "pause":
            raise PauseRequested
        return resume

    dispatch, approve, execute = _research_nodes(
        sessionmaker=sessionmaker, registry=registry, tools=tools, interrupt=interrupt
    )
    with session_scope(sessionmaker) as db:
        _owned_iteration(db, iteration, job, owner)
        tasks = db.execute(select(ResearchTask.id, ResearchTask.status, ResearchTask.task_key).where(
            ResearchTask.owner_user_id == owner, ResearchTask.iteration_id == iteration,
        )).all()
    waiting = [str(t.id) for t in tasks if t.status == "WAITING_APPROVAL"]
    if waiting:
        if len(waiting) != 1 or not resume or "approved" not in resume:
            raise RuntimeError("Missing or ambiguous research approval.")
        approve({**state, "pending_task_ids": waiting})

    completed = [t.task_key for t in tasks if t.status == "COMPLETED"]
    while True:
        try:
            step = dispatch(state)
        except PauseRequested:
            step = {"route": "PAUSE", "pending_task_ids": []}
        route = step["route"]
        node = {"EXECUTE": "execute_task", "APPROVAL": "approval_gate", "PAUSE": "dispatch",
                "DISPATCH": "dispatch"}.get(route)
        with session_scope(sessionmaker) as db:
            db.add(ResearchCheckpoint(
                owner_user_id=owner, research_job_id=job, iteration_id=iteration,
                checkpoint_id=f"local-{uuid.uuid4()}", checkpoint_node=node,
                next_nodes=[node] if node else [],
                state_summary={**step, "completed_task_ids": completed},
                created_at=utc_now(),
            ))
            db.commit()
        if route == "DONE":
            return None
        if route == "PAUSE":
            return "pause"
        if route == "APPROVAL":
            return "task_approval"
        for task_id in step["pending_task_ids"]:
            result = execute({**state, "pending_task_ids": [task_id]})
            completed.extend(result["completed_task_ids"])


def build_research_graph(*, sessionmaker, registry, tools, checkpointer):
    from langgraph.graph import START, StateGraph
    from langgraph.types import interrupt

    dispatch, approval_gate, execute_task = _research_nodes(
        sessionmaker=sessionmaker, registry=registry, tools=tools, interrupt=interrupt
    )
    graph_builder = StateGraph(ResearchState)
    graph_builder.add_node("dispatch", dispatch)
    graph_builder.add_node("approval_gate", approval_gate)
    graph_builder.add_node("execute_task", execute_task)
    graph_builder.add_edge(START, "dispatch")
    graph_builder.add_conditional_edges("dispatch", _route)
    graph_builder.add_edge("approval_gate", "dispatch")
    graph_builder.add_edge("execute_task", "dispatch")
    return graph_builder.compile(checkpointer=checkpointer)


def _route(state: ResearchState):
    from langgraph.graph import END
    from langgraph.types import Send
    route = state.get("route", "DONE")
    if route == "EXECUTE":
        return [
            Send(
                "execute_task",
                {
                    "job_id": state["job_id"],
                    "owner_user_id": state["owner_user_id"],
                    "iteration_id": state["iteration_id"],
                    "pending_task_ids": [task_id],
                    "current_agent": state.get("current_agent"),
                },
            )
            for task_id in state.get("pending_task_ids", [])
        ]
    if route == "APPROVAL":
        pending = state.get("pending_task_ids", [])
        if not pending:
            raise RuntimeError("The approval gate has no pending task.")
        return [
            Send(
                "approval_gate",
                {
                    "job_id": state["job_id"],
                    "owner_user_id": state["owner_user_id"],
                    "iteration_id": state["iteration_id"],
                    "pending_task_ids": pending,
                    "current_agent": state.get("current_agent"),
                },
            )
        ]
    if route == "DISPATCH":
        return "dispatch"
    return END


def _pending_task_id(state: ResearchState) -> uuid.UUID:
    pending = state.get("pending_task_ids", [])
    if not pending:
        raise RuntimeError("The research runner received no pending task.")
    return uuid.UUID(pending[0])


def _parallel_batch(ready: list[ResearchTask]) -> list[ResearchTask]:
    ordered = sorted(ready, key=lambda task: (task.execution_priority, task.created_at))
    first = ordered[0]
    if not first.parallelizable:
        return [first]
    return [task for task in ordered if task.parallelizable]


def _owned_job(db, job_id: uuid.UUID, owner_id: uuid.UUID) -> ResearchJob:
    job = db.scalar(
        select(ResearchJob).where(
            ResearchJob.id == job_id,
            ResearchJob.owner_user_id == owner_id,
        )
    )
    if job is None:
        raise RuntimeError("Research job is no longer available.")
    return job


def _owned_iteration(
    db,
    iteration_id: uuid.UUID,
    job_id: uuid.UUID,
    owner_id: uuid.UUID,
) -> ResearchIteration:
    iteration = db.scalar(
        select(ResearchIteration).where(
            ResearchIteration.id == iteration_id,
            ResearchIteration.owner_user_id == owner_id,
            ResearchIteration.research_job_id == job_id,
        )
    )
    if iteration is None:
        raise RuntimeError("Research iteration is no longer available.")
    return iteration


def _stop_job(db, job: ResearchJob, iteration: ResearchIteration) -> None:
    tasks = db.scalars(
        select(ResearchTask).where(
            ResearchTask.owner_user_id == job.owner_user_id,
            ResearchTask.iteration_id == iteration.id,
        )
    ).all()
    for task in tasks:
        if task.status not in _TERMINAL_TASKS:
            task.status = "STOPPED"
            task.completed_at = utc_now()
    job.status = "STOPPED"
    job.completed_at = utc_now()
    job.current_agent = None
    _set_progress(job, tasks)
    iteration.status = "STOPPED"
    iteration.completed_at = utc_now()
    _event(db, job, iteration, "job.stopped", "Research job stopped by the user.")
    db.commit()


def _finish_job(db, job: ResearchJob, iteration: ResearchIteration, tasks: list[ResearchTask]) -> None:
    partial = any(task.status in {"FAILED", "SKIPPED", "REJECTED"} for task in tasks)
    job.status = "PARTIAL" if partial else "COMPLETED"
    job.completed_at = utc_now()
    job.current_agent = None
    job.progress_percent = 100
    job.pause_requested = False
    iteration.status = "COMPLETED"
    iteration.completed_at = utc_now()
    _event(
        db,
        job,
        iteration,
        "job.completed",
        "Research completed with recorded limitations." if partial else "Research completed.",
        data={"status": job.status, "progress_percent": 100},
    )
    db.commit()


def _set_progress(job: ResearchJob, tasks: list[ResearchTask]) -> None:
    total = max(1, len(tasks))
    finished = sum(task.status in _TERMINAL_TASKS for task in tasks)
    job.progress_percent = min(100, int(finished * 100 / total))


def _event(
    db,
    job: ResearchJob,
    iteration: ResearchIteration,
    event_type: str,
    message: str,
    *,
    task: ResearchTask | None = None,
    data: dict[str, Any] | None = None,
) -> None:
    db.add(
        ResearchEvent(
            owner_user_id=job.owner_user_id,
            research_job_id=job.id,
            iteration_id=iteration.id,
            task_id=task.id if task else None,
            event_type=event_type,
            message=message[:1000],
            data=data or {},
            created_at=utc_now(),
        )
    )


def _fail_task_without_run(
    db,
    job: ResearchJob,
    iteration: ResearchIteration,
    task: ResearchTask,
    message: str,
) -> None:
    task.status = "FAILED"
    task.error_message = message
    task.completed_at = utc_now()
    _event(db, job, iteration, "agent.unavailable", message, task=task)
    db.commit()


def _validate_agent_output(task: ResearchTask, output: AgentResult) -> None:
    if task.agent_name == "reddit" and (output.findings or output.instagram_snapshot or output.post_analysis_report):
        raise ValueError("Reddit previews cannot be persisted or analyzed.")
    allowed = set(task.permitted_sources or [])
    for finding in output.findings:
        for reference in finding.source_refs:
            if reference in allowed:
                continue
            if task.agent_name == "discover" and reference.startswith("mock://discovery/"):
                continue
            if task.agent_name == "discover" and is_exa_evidence_reference(reference):
                continue
            raise ValueError("Agent output referenced a source outside the approved research scope.")


def _save_success(
    *,
    sessionmaker,
    owner_id: uuid.UUID,
    job_id: uuid.UUID,
    iteration_id: uuid.UUID,
    task_id: uuid.UUID,
    run_id: uuid.UUID,
    output: AgentResult,
) -> None:
    with session_scope(sessionmaker) as db:
        job = _owned_job(db, job_id, owner_id)
        iteration = _owned_iteration(db, iteration_id, job_id, owner_id)
        task = db.scalar(
            select(ResearchTask).where(
                ResearchTask.id == task_id,
                ResearchTask.owner_user_id == owner_id,
                ResearchTask.iteration_id == iteration_id,
            )
        )
        run = db.scalar(
            select(ResearchAgentRun).where(
                ResearchAgentRun.id == run_id,
                ResearchAgentRun.owner_user_id == owner_id,
                ResearchAgentRun.task_id == task_id,
            )
        )
        if task is None or run is None:
            raise RuntimeError("Research task execution state is no longer available.")
        if task.status == "COMPLETED" and run.status == "COMPLETED":
            return
        now = utc_now()
        if job.stop_requested or not _authorized_to_run(db, owner_id):
            run.status = "FAILED"
            run.completed_at = now
            _stop_job(db, job, iteration)
            return
        FindingExtractionService().persist_agent_output(
            db,
            owner_id=owner_id,
            job=job,
            iteration=iteration,
            task=task,
            output=output,
        )
        db.flush()
        serialized = output.model_dump(
            mode="json",
            exclude={
                field for field in ("instagram_snapshot", "post_analysis_report")
                if getattr(output, field) is None
            },
        )
        task.status = "COMPLETED"
        task.result = serialized
        task.error_message = None
        task.completed_at = now
        task.updated_at = now
        run.status = "COMPLETED"
        run.output_metadata = serialized
        run.completed_at = now
        _set_progress(
            job,
            db.scalars(
                select(ResearchTask).where(
                    ResearchTask.owner_user_id == owner_id,
                    ResearchTask.iteration_id == iteration_id,
                )
            ).all(),
        )
        job.current_agent = None
        _event(
            db,
            job,
            iteration,
            "agent.completed",
            f"The {task.agent_name} agent completed with {len(output.findings)} finding(s).",
            task=task,
            data={
                "finding_count": len(output.findings),
                "limitations": output.limitations,
                "is_simulated": output.is_simulated,
            },
        )

        if task.agent_name == "synthesizer":
            all_findings = db.scalars(
                select(ResearchFinding)
                .where(
                    ResearchFinding.owner_user_id == owner_id,
                    ResearchFinding.research_job_id == job_id,
                    ResearchFinding.iteration_id == iteration_id,
                )
                .order_by(ResearchFinding.created_at, ResearchFinding.id)
            ).all()
            synthesis = output.findings[0].summary if output.findings else "No findings are available."
            db.add(
                ResearchResult(
                    owner_user_id=owner_id,
                    research_job_id=job_id,
                    iteration_id=iteration_id,
                    summary=synthesis,
                    finding_ids=[str(item.id) for item in all_findings],
                    source_refs=list(
                        dict.fromkeys(
                            source_ref
                            for finding in all_findings
                            for source_ref in (finding.source_refs or [])
                        )
                    ),
                    provider_name=job.provider_name or "deterministic_fake",
                    model_name=job.model_name or "deterministic-v1",
                    provider_mode=job.provider_mode or "DETERMINISTIC_FAKE",
                    is_simulated=any(item.is_simulated for item in all_findings),
                    review_status="PENDING",
                    created_at=now,
                )
            )
            _event(db, job, iteration, "result.created", "A research result is ready for user review.")
        db.commit()


def _save_failure(
    *,
    sessionmaker,
    owner_id: uuid.UUID,
    job_id: uuid.UUID,
    iteration_id: uuid.UUID,
    task_id: uuid.UUID,
    run_id: uuid.UUID,
    error: Exception,
    max_retries: int,
) -> None:
    message = str(error)[:1000] or type(error).__name__
    with session_scope(sessionmaker) as db:
        job = _owned_job(db, job_id, owner_id)
        iteration = _owned_iteration(db, iteration_id, job_id, owner_id)
        task = db.scalar(
            select(ResearchTask).where(
                ResearchTask.id == task_id,
                ResearchTask.owner_user_id == owner_id,
                ResearchTask.iteration_id == iteration_id,
            )
        )
        run = db.scalar(
            select(ResearchAgentRun).where(
                ResearchAgentRun.id == run_id,
                ResearchAgentRun.owner_user_id == owner_id,
                ResearchAgentRun.task_id == task_id,
            )
        )
        if task is None or run is None:
            raise RuntimeError("Research task execution state is no longer available.")
        task.retry_count += 1
        task.error_message = message
        task.updated_at = utc_now()
        task.status = "PENDING" if task.retry_count <= max_retries else "FAILED"
        if task.status == "FAILED":
            task.completed_at = utc_now()
        run.status = "RETRYING" if task.status == "PENDING" else "FAILED"
        run.error_message = message
        run.completed_at = utc_now()
        _event(
            db,
            job,
            iteration,
            "task.retrying" if task.status == "PENDING" else "task.failed",
            f"{task.agent_name} failed: {message}",
            task=task,
            data={"retry_count": task.retry_count, "status": task.status},
        )
        db.commit()
