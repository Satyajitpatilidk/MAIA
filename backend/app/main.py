# --- app/main.py: FastAPI application entry point (module: app) ---
"""Create the MISA API."""
from urllib.parse import parse_qsl, urlsplit, urlunsplit

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError, TimeoutError as DatabaseTimeout
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import health
from app.api.v1 import accounts as v13_accounts
from app.api.v1 import company_contexts as v13_company_contexts
from app.api.v1 import explorer
from app.api.v1 import competitors as v13_competitors
from app.api.v1 import discovery as v13_discovery
from app.api.v1 import chat as v13_chat
from app.api.v1 import research as v13_research
from app.api.v1 import reports as v13_reports
from app.api.v1 import auth as v13_auth
from app.api.v1 import admin as v13_admin
from app.api.v1 import linkedin as v13_linkedin
from app.api.v1 import opportunities
from app.core.config import Settings, get_settings
from app.core.context import RequestContextMiddleware
from app.core.logging import setup_logging

setup_logging()

_META_INSTAGRAM_CALLBACK_PATH = "/api/v1/admin/integrations/instagram/facebook-login/callback"


def _cors_origins(settings: Settings) -> list[str]:
    origins = list(dict.fromkeys(settings.CORS_ORIGINS))
    if settings.ENVIRONMENT.strip().casefold() not in {"development", "dev", "local"}:
        return origins

    aliases = {"localhost": "127.0.0.1", "127.0.0.1": "localhost"}
    for origin in tuple(origins):
        try:
            parsed = urlsplit(origin)
            hostname = parsed.hostname
            port = parsed.port
        except ValueError:
            continue
        if (
            hostname not in aliases
            or parsed.scheme not in {"http", "https"}
            or parsed.path not in {"", "/"}
            or parsed.query
            or parsed.fragment
            or parsed.username
            or parsed.password
        ):
            continue
        netloc = aliases[hostname] + (f":{port}" if port is not None else "")
        origins.append(urlunsplit((parsed.scheme, netloc, "", "", "")))
    return list(dict.fromkeys(origins))


class MetaOAuthCallbackLogRedactionMiddleware:
    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] == "http" and scope.get("path") == _META_INSTAGRAM_CALLBACK_PATH:
            captured: dict[str, str | None] = {"code": None, "state": None, "error": None}
            raw_query = scope.get("query_string", b"")
            if len(raw_query) <= 8192:
                for key, value in parse_qsl(raw_query.decode("utf-8", errors="replace"), keep_blank_values=True):
                    if key in captured and captured[key] is None:
                        maximum = {"code": 4096, "state": 80, "error": 200}[key]
                        captured[key] = value if len(value) <= maximum else None
            scope.setdefault("state", {})["misa_meta_instagram_oauth"] = captured
            scope["query_string"] = b""
        await self.app(scope, receive, send)


from contextlib import asynccontextmanager


@asynccontextmanager
async def lifespan(app):
    from app.modules.geo_locator.jobs import maintenance
    from app.api.v1.key_monitor import monitoring
    async with explorer.lifespan(app), maintenance(), monitoring():
        yield


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    application = FastAPI(title=settings.APP_NAME, lifespan=lifespan)
    from fastapi.exceptions import RequestValidationError
    from fastapi.exception_handlers import request_validation_exception_handler

    @application.exception_handler(RequestValidationError)
    async def private_validation(request: Request, exc: RequestValidationError):
        if request.url.path.startswith(("/api/v1/auth/", "/api/v1/accounts", "/api/v1/admin/keys")):
            return JSONResponse({"detail":"Check the supplied fields and try again."},status_code=422)
        return await request_validation_exception_handler(request,exc)

    @application.middleware("http")
    async def private_headers(request: Request,call_next):
        response=await call_next(request)
        if request.url.path.startswith(("/api/v1/auth/", "/api/v1/accounts", "/api/v1/admin/keys")):
            response.headers["Cache-Control"]="no-store"
        return response

    @application.exception_handler(OperationalError)
    @application.exception_handler(DatabaseTimeout)
    async def database_unavailable(request: Request, exc: Exception):
        # The client must reconcile writes before resubmitting a request.
        return JSONResponse(status_code=503, content={
            "detail": "Database temporarily unavailable. Check the connection and reload before retrying."
        })

    application.add_middleware(RequestContextMiddleware)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=_cors_origins(settings),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )
    application.add_middleware(MetaOAuthCallbackLogRedactionMiddleware)
    application.include_router(health.router)
    application.include_router(v13_auth.router)
    from app.api.v1 import account_security
    application.include_router(account_security.router)
    application.include_router(v13_accounts.router)
    application.include_router(v13_company_contexts.router)
    application.include_router(explorer.router, prefix="/api/v1/competitors/{competitor_id:uuid}/website-intelligence")
    application.include_router(explorer.router, prefix="/api/v1/company-contexts/{context_id:uuid}/website-intelligence")
    application.include_router(v13_competitors.router)
    application.include_router(v13_discovery.router)
    application.include_router(v13_chat.router)
    application.include_router(v13_research.router)
    application.include_router(v13_reports.router)
    from app.api.v1 import keys
    from app.api.v1 import roles
    application.include_router(roles.router)
    application.include_router(keys.router)
    application.include_router(v13_admin.router)
    application.include_router(v13_linkedin.router)
    from app.api.v1 import brands
    from app.api.v1 import geo
    application.include_router(geo.router)
    application.include_router(brands.router)
    from app.api.v1 import publications
    application.include_router(publications.router)
    application.include_router(opportunities.router)

    return application


app = create_app()
