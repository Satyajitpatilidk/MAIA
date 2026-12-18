"""Celery delivery for durable research graph execution."""

from __future__ import annotations

from celery import Celery
from celery.exceptions import CeleryError

from app.core.config import get_settings
from app.modules.research.execution import run_research_graph


settings = get_settings()
celery_app = Celery(
    "marketing_intelligence_research",
    broker=settings.REDIS_URL or None,
)
celery_app.conf.update(
    imports=("app.modules.brand_intelligence.worker",),
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    task_track_started=True,
    broker_connection_retry_on_startup=True,
)


@celery_app.task(name="research.execute_graph")
def execute_research_task(
    job_id: str,
    owner_user_id: str,
    iteration_id: str,
    dispatch_id: str,
) -> None:
    run_research_graph(job_id, owner_user_id, iteration_id, dispatch_id)


def enqueue_research_task(
    *,
    job_id: str,
    owner_user_id: str,
    iteration_id: str,
    dispatch_id: str,
) -> None:
    if not settings.REDIS_URL:
        raise RuntimeError("RESEARCH_TASK_MODE=celery requires REDIS_URL.")
    try:
        execute_research_task.apply_async(
            args=[job_id, owner_user_id, iteration_id, dispatch_id]
        )
    except CeleryError as exc:
        raise RuntimeError("The research task could not be submitted to the configured broker.") from exc
