# --- app/db/session.py: engine and session handling (module: db) ---
"""Engine and sessions are created lazily, so importing this file never
needs a live database (useful for tests)."""
from contextlib import contextmanager
from functools import lru_cache
from threading import RLock
from typing import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.engine import make_url

from app.core.config import (
    POSTGRESQL_DRIVER, _validate_database_url, _validate_postgresql_url, get_settings,
    verify_misa_database_name,
)


def verify_database_target(connection: Connection) -> None:
    """Confirm that management commands landed on the configured application target."""
    if connection.dialect.name == "mssql":
        verify_misa_database_name(connection.exec_driver_sql("SELECT DB_NAME()").scalar())
    elif connection.dialect.name == "postgresql":
        database, schema = connection.exec_driver_sql("SELECT current_database(), current_schema()").one()
        if (database, schema) != (connection.engine.url.database, "public"):
            raise RuntimeError("PostgreSQL must connect to the configured database and public schema")


def _postgresql_engine(migration_url: str, runtime_url: str | None) -> Engine:
    if not runtime_url:
        raise RuntimeError("Set APP_DATABASE_URL to the restricted PostgreSQL runtime connection")
    runtime = make_url(_validate_postgresql_url(runtime_url))
    if migration_url:
        migration = make_url(migration_url)
        if (runtime.host.casefold(), runtime.port or 5432, runtime.database) != (
            migration.host.casefold(), migration.port or 5432, migration.database,
        ):
            raise RuntimeError("PostgreSQL runtime and migration URLs must target the same database and endpoint")
        if runtime.username == migration.username:
            raise RuntimeError("Use a PostgreSQL runtime role separate from the migration role")
    # A local SSH listener may accept TCP while its upstream database is unavailable.
    # Respect deployment-specific connection settings. Never replay a failed write.
    if "connect_timeout" not in runtime.query:
        runtime = runtime.update_query_dict({"connect_timeout": "8"})
    engine = create_engine(runtime, pool_pre_ping=True, pool_timeout=8, pool_recycle=300)

    @event.listens_for(engine, "connect")
    def verify_runtime_role(dbapi_connection, connection_record):
        with dbapi_connection.cursor() as cursor:
            cursor.execute(
                "SELECT current_database(), current_schema(), current_user, "
                "rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls, "
                "has_database_privilege(current_database(), 'CREATE'), "
                "has_schema_privilege('public', 'CREATE') "
                "FROM pg_roles WHERE rolname = current_user"
            )
            identity = cursor.fetchone()
            if not identity or identity[:3] != (runtime.database, "public", runtime.username):
                raise RuntimeError("PostgreSQL runtime did not connect as the configured role to the expected database and schema")
            if any(identity[3:]):
                raise RuntimeError("The PostgreSQL runtime role must have data privileges only")
        dbapi_connection.rollback()

    return engine


@lru_cache
def get_engine() -> Engine:
    """Create the shared engine using the restricted application connection."""
    # DB: pre-ping drops dead connections, e.g. after the database restarts
    settings = get_settings()
    url = make_url(settings.DATABASE_URL or settings.APP_DATABASE_URL)
    if url.drivername == POSTGRESQL_DRIVER:
        return _postgresql_engine(settings.DATABASE_URL, settings.APP_DATABASE_URL)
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
        raise RuntimeError("Unsupported application database connection")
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
