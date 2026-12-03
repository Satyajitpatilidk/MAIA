"""Isolated SQLite defaults for the active MISA API tests."""
import os
from pathlib import Path

os.environ["DATABASE_URL"] = "sqlite:///:memory:"
for name in (
    "DB_SERVER", "DB_DATABASE", "DB_USERNAME", "DB_PASSWORD",
    "SQLSERVER_HOST", "SQLSERVER_DATABASE", "SQLSERVER_USERNAME", "SQLSERVER_PASSWORD",
    "APP_DATABASE_URL",
):
    os.environ[name] = ""
os.environ["APP_SIGNING_SECRET"] = "test-secret-key-test-secret-key-1234567890"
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
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.db.session import use_sessionmaker  # noqa: E402
from app.db.revision13.base import Revision13Base  # noqa: E402
import app.db.revision13.models  # noqa: E402,F401
from app.main import app  # noqa: E402

BACKEND_DIR = Path(__file__).resolve().parent.parent


@pytest.fixture()
def engine():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Revision13Base.metadata.create_all(engine)
    try:
        yield engine
    finally:
        engine.dispose()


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
