# --- app/api/routes/health.py: health check and metrics (module: api) ---
"""Liveness/readiness check and a simple Prometheus-style metrics page."""
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.context import render_metrics
from app.api.v1.deps import require_feature
from app.db.session import get_db

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health")
def health(db: Session = Depends(get_db)) -> dict:
    """Return ok if the API is up and the database answers."""
    try:
        # DB: the cheapest possible query
        db.execute(text("SELECT 1"))
    except Exception:
        raise HTTPException(503, "Database unavailable")
    return {"status": "ok"}


@router.get("/metrics", dependencies=[Depends(require_feature("admin.monitoring", "read"))])
def metrics() -> Response:
    """Request counters in Prometheus text format (per process)."""
    return Response(render_metrics(), media_type="text/plain")
