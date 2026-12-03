import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.revision13.migration_lock import MigrationLockError, migration_lock
from app.db.session import _default_sessionmaker, _postgresql_engine, get_engine, get_sessionmaker
from app.main import app
from tests.test_chat import _user


def test_postgresql_advisory_lock_survives_rollback_and_releases(postgresql_engines):
    operator, _ = postgresql_engines
    with operator.connect() as first, operator.connect() as second:
        with migration_lock(first, timeout_seconds=0):
            first.rollback()
            with pytest.raises(MigrationLockError, match="Timed out"):
                with migration_lock(second, timeout_seconds=0):
                    pytest.fail("A second connection acquired the migration lock")
        with migration_lock(second, timeout_seconds=0):
            pass


def test_postgresql_runtime_role_rejects_migration_role(postgresql_engines):
    operator, _ = postgresql_engines
    engine = _postgresql_engine("", operator.url.render_as_string(hide_password=False))
    try:
        with pytest.raises(RuntimeError, match="data privileges only"):
            with engine.connect():
                pytest.fail("A schema owner connected as the runtime role")
    finally:
        engine.dispose()


def test_postgresql_runtime_can_sign_in_with_no_migration_credentials(engine, monkeypatch):
    if engine.dialect.name != "postgresql":
        pytest.skip("The disposable PostgreSQL test URLs are not configured")
    monkeypatch.setenv("DATABASE_TYPE", "postgresql")
    monkeypatch.setenv("DATABASE_URL", "")
    monkeypatch.setenv("APP_DATABASE_URL", engine.url.render_as_string(hide_password=False))
    get_settings.cache_clear()
    get_engine.cache_clear()
    _default_sessionmaker.cache_clear()
    runtime_engine = get_engine()
    try:
        with Session(engine) as db:
            _user(db, "postgres-runtime")
        with TestClient(app) as client:
            response = client.post("/api/v1/auth/login", json={
                "login_id": "postgres-runtime", "password": "chat-test-password",
            })
        assert response.status_code == 200
        assert get_sessionmaker().kw["bind"].url == engine.url
    finally:
        runtime_engine.dispose()
        _default_sessionmaker.cache_clear()
        get_engine.cache_clear()
        get_settings.cache_clear()
