"""Local research dependency failures must not prevent ordinary API use."""
import builtins
import uuid

import pytest
from fastapi import BackgroundTasks

from app.modules.research import execution


def test_unavailable_graph_uses_local_runner_only_for_background_tasks(monkeypatch):
    real_import = builtins.__import__

    def missing_graph(name, *args, **kwargs):
        if name == "langgraph.types":
            raise ImportError("serializer unavailable")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", missing_graph)
    tasks = BackgroundTasks()
    assert execution._graph_runtime() is None
    execution.queue_research_graph(
        job_id=uuid.uuid4(), owner_user_id=uuid.uuid4(), iteration_id=uuid.uuid4(),
        dispatch_id=uuid.uuid4(), background_tasks=tasks,
    )
    assert tasks.tasks[0].func is execution.run_research_graph
    monkeypatch.setattr(execution.get_settings(), "RESEARCH_TASK_MODE", "celery")
    with pytest.raises(execution.ResearchExecutionError, match="Research runtime unavailable"):
        execution._graph_runtime()
