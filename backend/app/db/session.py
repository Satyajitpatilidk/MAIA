# --- app/db/session.py: engine and session handling (module: db) ---
"""Engine and sessions are created lazily, so importing this file never
needs a live database (useful for tests)."""
from contextlib import contextmanager
from functools import lru_cache
from threading import RLock
from typing import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.engine import make_url

from app.core.config import _validate_database_url, get_settings, verify_misa_database_name


@lru_cache
def get_engine() -> Engine:
    """Create the shared engine only for the validated SQL Server MISA target."""
    # DB: pre-ping drops dead connections, e.g. after the database restarts
    settings = get_settings()
    url = make_url(settings.DATABASE_URL)
    if url.drivername not in {"mssql+pyodbc"}:
        if (
            url.get_backend_name() == "sqlite"
            and url.database
            and not any((settings.DB_SERVER, settings.DB_DATABASE, settings.DB_USERNAME, settings.DB_PASSWORD))
        ):
            if settings.APP_DATABASE_URL:
                app_url = make_url(settings.APP_DATABASE_URL)
                if app_url.get_backend_name() != "sqlite":
                    raise RuntimeError("Restricted application database access is restricted to isolated SQLite tests")
            return create_engine(settings.APP_DATABASE_URL or settings.DATABASE_URL, pool_pre_ping=True)
        raise RuntimeError("Application database access is restricted to SQL Server MISA")
    if (url.database or "").casefold() != "misa":
        raise RuntimeError("Database connection is restricted to MISA")
    if not settings.APP_DATABASE_URL:
        raise RuntimeError("Configure APP_DATABASE_URL with the restricted MISA runtime login")
    app_url = make_url(_validate_database_url(settings.APP_DATABASE_URL))
    if app_url.drivername != url.drivername or (
        (app_url.host or "").casefold(), app_url.port
    ) != ((url.host or "").casefold(), url.port):
        raise RuntimeError("MISA runtime and migration URLs must target the same SQL Server endpoint")
    if (app_url.username or "").casefold() == "sa" or (
        app_url.username and app_url.username.casefold() == (url.username or "").casefold()
    ):
        raise RuntimeError("Use a SQL Server runtime login separate from the migration login")
    engine = create_engine(app_url, pool_pre_ping=True)

    @event.listens_for(engine, "connect")
    def _verify_misa_database(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("SELECT DB_NAME()")
            row = cursor.fetchone()
            verify_misa_database_name(row[0] if row else None)
            cursor.execute(
                "SELECT IS_SRVROLEMEMBER('sysadmin'), IS_ROLEMEMBER('db_owner'), "
                "HAS_PERMS_BY_NAME(DB_NAME(), 'DATABASE', 'CREATE TABLE'), "
                "HAS_PERMS_BY_NAME(DB_NAME(), 'DATABASE', 'ALTER ANY SCHEMA'), "
                "HAS_PERMS_BY_NAME(DB_NAME(), 'DATABASE', 'CONTROL')"
            )
            permissions = cursor.fetchone()
            if not permissions or any(flag != 0 for flag in permissions):
                raise RuntimeError("The MISA runtime login must not have administrative or schema privileges")
        finally:
            cursor.close()

    return engine


_override: sessionmaker | None = None
_research_sqlite_lock = RLock()


def use_sessionmaker(factory: sessionmaker | None) -> None:
    """Tests: make background code (Celery tasks, WebSocket auth) use the test database."""
    global _override
    _override = factory


@lru_cache
def _default_sessionmaker() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), autoflush=False, expire_on_commit=False)


def get_sessionmaker() -> sessionmaker[Session]:
    """Return the session factory (the override in tests, otherwise bound to the shared engine)."""
    return _override or _default_sessionmaker()


@contextmanager
def session_scope(factory: sessionmaker | None = None) -> Iterator[Session]:
    """Open a session; serialize SQLite research workers sharing a single connection."""
    factory = factory or get_sessionmaker()
    bind = factory.kw.get("bind")
    if bind is not None and bind.dialect.name == "sqlite":
        _research_sqlite_lock.acquire()
    try:
        db = factory()
        try:
            yield db
        finally:
            db.close()
    finally:
        if bind is not None and bind.dialect.name == "sqlite":
            _research_sqlite_lock.release()


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one session per request, always closed afterwards."""
    db = get_sessionmaker()()
    try:
        yield db
    finally:
        db.close()
