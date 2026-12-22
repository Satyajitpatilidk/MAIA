"""Run API tests on SQLite or an explicitly selected local PostgreSQL test database."""
import os
from pathlib import Path

os.environ["ROLE_ROLLOUT"] = "delegation"
os.environ["ROLE_DELEGATED_ACTIONS"] = "*"
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["DATABASE_TYPE"] = ""
os.environ["APP_ENV"] = "development"
for name in (
    "DB_SERVER", "DB_DATABASE", "DB_USERNAME", "DB_PASSWORD",
    "SQLSERVER_HOST", "SQLSERVER_DATABASE", "SQLSERVER_USERNAME", "SQLSERVER_PASSWORD",
    "APP_DATABASE_URL",
):
    os.environ[name] = ""
os.environ["APP_SIGNING_SECRET"] = "test-secret-key-test-secret-key-1234567890"
os.environ["GEO_CRAWLER_FEEDS"] = "false"
os.environ["REDIS_URL"] = ""
os.environ["RESEARCH_TASK_MODE"] = "background"
os.environ["DISCOVERY_PROVIDER"] = "mock"
os.environ["CHAT_PROVIDER"] = "deterministic_fake"
os.environ["CHAT_MODEL"] = "deterministic-v1"
os.environ["DEFAULT_LLM_PROVIDER"] = ""
os.environ["DEFAULT_LLM_MODEL"] = ""
os.environ["LLM_PROVIDER"] = ""
os.environ["LLM_MODEL"] = ""
os.environ["GEMINI_API_KEY"] = ""
os.environ["FIRECRAWL_API_KEY"] = ""
os.environ["WEBSITE_FETCH_PROVIDER"] = "safe_http"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.db.session import _postgresql_engine, use_sessionmaker, verify_database_target  # noqa: E402
from app.db.revision13.base import Revision13Base  # noqa: E402
import app.db.revision13.models  # noqa: E402,F401
from app.main import app  # noqa: E402

BACKEND_DIR = Path(__file__).resolve().parent.parent


@pytest.fixture()
def sqlite_engine():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Revision13Base.metadata.create_all(engine)
    try:
        yield engine
    finally:
        engine.dispose()


def _postgresql_test_urls():
    names = ("TEST_POSTGRESQL_URL", "TEST_POSTGRESQL_APP_URL")
    urls = tuple(os.environ.get(name) for name in names)
    if not any(urls):
        return None
    for name, url in zip(names, urls):
        if not url:
            pytest.fail(f"Set both PostgreSQL test URLs, including {name}")
        parsed = make_url(url)
        if (parsed.drivername != "postgresql+psycopg" or parsed.host not in {"localhost", "127.0.0.1", "::1"}
                or parsed.database != "misa_postgres_test"):
            pytest.fail(f"{name} must target the disposable loopback database misa_postgres_test")
    return urls


@pytest.fixture(scope="session")
def postgresql_engines():
    urls = _postgresql_test_urls()
    if urls is None:
        pytest.skip("The disposable PostgreSQL test URLs are not configured")
    from app.cli import run_db_migrate
    from app.core.config import _validate_postgresql_url

    migration_url, runtime_url = urls
    operator = create_engine(_validate_postgresql_url(migration_url))
    runtime = _postgresql_engine(migration_url, runtime_url)
    try:
        with runtime.connect() as connection:
            verify_database_target(connection)
        with pytest.MonkeyPatch.context() as patch:
            patch.setenv("DATABASE_TYPE", "postgresql")
            patch.setenv("DATABASE_URL", migration_url)
            assert run_db_migrate(confirm_main_misa=True) == 0
        yield operator, runtime
    finally:
        runtime.dispose()
        operator.dispose()


@pytest.fixture()
def engine(request):
    if _postgresql_test_urls() is None:
        return request.getfixturevalue("sqlite_engine")
    operator, runtime = request.getfixturevalue("postgresql_engines")
    tables = ", ".join(f'public."{name}"' for name in Revision13Base.metadata.tables)
    with operator.begin() as connection:
        verify_database_target(connection)
        connection.exec_driver_sql(f"TRUNCATE TABLE {tables} RESTART IDENTITY")
    return runtime


@pytest.fixture()
def db_session(engine):
    with sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)() as session:
        yield session


@pytest.fixture()
def client(engine):
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    use_sessionmaker(factory)
    try:
        with TestClient(app) as client:
            yield client
    finally:
        use_sessionmaker(None)


@pytest.fixture(autouse=True)
def isolate_linkedin_storage(monkeypatch, tmp_path):
    from app.modules.competitors import linkedin_store
    monkeypatch.setattr(linkedin_store, "storage_root", lambda: tmp_path)
