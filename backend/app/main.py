# --- app/main.py: FastAPI application entry point (module: app) ---
"""Create the MISA API."""
from urllib.parse import parse_qsl, urlsplit, urlunsplit

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import health
from app.api.v1 import accounts as v13_accounts
from app.api.v1 import company_contexts as v13_company_contexts
from app.api.v1 import competitors as v13_competitors
from app.api.v1 import discovery as v13_discovery
from app.api.v1 import chat as v13_chat
from app.api.v1 import research as v13_research
from app.api.v1 import reports as v13_reports
from app.api.v1 import auth as v13_auth
from app.api.v1 import admin as v13_admin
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


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    application = FastAPI(title=settings.APP_NAME)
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
    application.include_router(v13_accounts.router)
    application.include_router(v13_company_contexts.router)
    application.include_router(v13_competitors.router)
    application.include_router(v13_discovery.router)
    application.include_router(v13_chat.router)
    application.include_router(v13_research.router)
    application.include_router(v13_reports.router)
    application.include_router(v13_admin.router)

    return application


app = create_app()
