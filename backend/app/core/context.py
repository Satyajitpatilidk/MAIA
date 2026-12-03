# --- app/core/context.py: request id and simple metrics (module: core) ---
"""Request-scoped context plus tiny in-process counters exposed at /api/metrics.
Counters are per process; use a real metrics system (Prometheus) when you deploy."""
import contextvars
import time
import uuid
from collections import defaultdict
from threading import Lock

from starlette.middleware.base import BaseHTTPMiddleware

# Current request id (also available to log lines and audit rows)
request_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("request_id", default=None)

_lock = Lock()
_counters: dict[str, float] = defaultdict(float)


def inc(name: str, amount: float = 1.0) -> None:
    """Increase a named counter."""
    with _lock:
        _counters[name] += amount


def render_metrics() -> str:
    """Prometheus text format."""
    with _lock:
        return "".join(f"{k} {v}\n" for k, v in sorted(_counters.items()))


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Adds an X-Request-ID to every response and counts requests/errors/latency."""

    async def dispatch(self, request, call_next):
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:16]
        token = request_id_var.set(rid)
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            inc("http_requests_failed_total")
            raise
        finally:
            request_id_var.reset(token)
        elapsed = time.perf_counter() - started
        inc("http_requests_total")
        inc("http_request_seconds_sum", elapsed)
        if response.status_code >= 500:
            inc("http_responses_5xx_total")
        response.headers["X-Request-ID"] = rid
        return response
