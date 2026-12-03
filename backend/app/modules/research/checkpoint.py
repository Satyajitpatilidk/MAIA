"""LangGraph checkpointer configuration independent of the primary SQL database."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.sqlite import SqliteSaver
from sqlalchemy import select
from sqlalchemy.engine import make_url

from app.core.config import ROOT_DIR, Settings
from app.db.revision13.base import utc_now
from app.db.revision13.models import ResearchCheckpoint
from app.db.session import session_scope


class CheckpointConfigurationError(RuntimeError):
    pass


@contextmanager
def open_checkpointer(settings: Settings) -> Generator[BaseCheckpointSaver, None, None]:
    backend = settings.RESEARCH_CHECKPOINT_BACKEND
    if backend == "memory":
        if settings.ENVIRONMENT.casefold() in {"production", "prod"}:
            raise CheckpointConfigurationError(
                "The in-memory LangGraph checkpointer is not permitted in production."
            )
        yield InMemorySaver()
        return
    if backend != "sqlite":
        raise CheckpointConfigurationError("Unsupported LangGraph checkpoint backend.")

    raw_location = settings.RESEARCH_CHECKPOINT_URL.strip()
    if not raw_location or raw_location == ":memory:":
        raise CheckpointConfigurationError(
            "The SQLite LangGraph checkpointer requires a persistent file path."
        )
    if "://" in raw_location:
        try:
            parsed = make_url(raw_location)
        except (TypeError, ValueError) as exc:
            raise CheckpointConfigurationError(
                "RESEARCH_CHECKPOINT_URL must be a SQLite file path, not a primary database URL."
            ) from exc
        if parsed.drivername.partition("+")[0] != "sqlite" or not parsed.database:
            raise CheckpointConfigurationError(
                "LangGraph SQLite checkpoints require a separate SQLite file; MySQL is not a supported saver."
            )
        location = Path(parsed.database)
    else:
        location = Path(raw_location).expanduser()
    if not location.is_absolute():
        location = ROOT_DIR / location
    location.parent.mkdir(parents=True, exist_ok=True)

    with SqliteSaver.from_conn_string(str(location)) as saver:
        saver.setup()
        yield saver


class ResearchCheckpointManager:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def open(self) -> AbstractContextManager[BaseCheckpointSaver]:
        return open_checkpointer(self.settings)

    @staticmethod
    def graph_config(iteration_id: str) -> dict:
        return {"configurable": {"thread_id": iteration_id}}

    @staticmethod
    def persist_history(
        *,
        graph,
        config: dict,
        sessionmaker,
        owner_user_id,
        job_id,
        iteration_id,
    ) -> int:
        """Index LangGraph's durable snapshots for owner-authorized progress inspection."""
        snapshots = list(graph.get_state_history(config))
        if not snapshots:
            return 0
        inserted = 0
        with session_scope(sessionmaker) as db:
            for snapshot in reversed(snapshots):
                configurable = (snapshot.config or {}).get("configurable", {})
                checkpoint_id = configurable.get("checkpoint_id")
                if not checkpoint_id:
                    continue
                checkpoint_id = str(checkpoint_id)
                if len(checkpoint_id) > 255:
                    raise CheckpointConfigurationError("LangGraph checkpoint ID exceeds the supported length.")
                exists = db.scalar(
                    select(ResearchCheckpoint.id).where(
                        ResearchCheckpoint.owner_user_id == owner_user_id,
                        ResearchCheckpoint.iteration_id == iteration_id,
                        ResearchCheckpoint.checkpoint_id == checkpoint_id,
                    )
                )
                if exists:
                    continue
                values = snapshot.values or {}
                db.add(
                    ResearchCheckpoint(
                        owner_user_id=owner_user_id,
                        research_job_id=job_id,
                        iteration_id=iteration_id,
                        checkpoint_id=checkpoint_id,
                        checkpoint_node=(snapshot.next[0] if snapshot.next else None),
                        next_nodes=list(snapshot.next or ()),
                        state_summary={
                            "route": values.get("route"),
                            "pending_task_ids": values.get("pending_task_ids", []),
                            "completed_task_ids": values.get("completed_task_ids", []),
                            "current_agent": values.get("current_agent"),
                            "step": (snapshot.metadata or {}).get("step"),
                        },
                        created_at=utc_now(),
                    )
                )
                inserted += 1
            db.commit()
        return inserted
