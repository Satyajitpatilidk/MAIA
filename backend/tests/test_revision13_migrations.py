"""Revision 13 migration safety and cross-dialect test configuration."""

from __future__ import annotations

import os
import json
from datetime import timedelta
from io import StringIO
import uuid
from importlib.metadata import version
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session
from fastapi import HTTPException

from app.db.revision13.base import Revision13Base
import app.db.revision13.models  # noqa: F401
from app.db.revision13.adoption import (
    BASELINE_TABLES, SchemaAdoptionError, _baseline_for_dialect, validate_schema_for_adoption,
)
from app.db.revision13.base import utc_now
from app.db.revision13.disposable_sqlserver import (
    TEST_DATABASES, disposable_sqlserver_url, guard_disposable_sqlserver_engine,
)
from app.db.revision13.migration_lock import MigrationLockError, migration_lock
from app.db.revision13.models import (
    AdminAccessGrant, AuditEvent, CompanyContext, CompanyProduct, FeaturePermission, UserAccount,
)
from app.db.doctor import inspect_database
from app.api.v1.auth import login
from app.api.v1.schemas import LoginRequest
from app.core.security import create_access_token, hash_password
from app.modules.identity.access import authorize_owner_access
from app.modules.identity.access import provision_account


BACKEND_DIR = Path(__file__).resolve().parents[1]
ALEMBIC_CONFIG = BACKEND_DIR / "alembic_revision13.ini"
VERSION_TABLE = "misa_alembic_version"
APP_TABLES = set(Revision13Base.metadata.tables)
MIGRATION_HEAD = "r13_0021"
ADOPTION_GATE = {
    "confirmation": "r13_0001",
    "backup_reference": "BACKUP-TEST-123",
    "restore_test_reference": "RESTORE-TEST-123",
    "verified_by": "test-operator",
    "verified_at": "2025-01-01T00:00:00+00:00",
}


def _migrate(url: str, revision: str = "head", *, backup_verification: dict | None = None) -> None:
    config = Config(str(ALEMBIC_CONFIG))
    config.attributes["url"] = url
    sqlserver_target = _sqlserver_variable(url)
    if sqlserver_target is not None:
        config.attributes["disposable_sqlserver_target"] = sqlserver_target
    if backup_verification is not None:
        config.attributes["backup_verification"] = backup_verification
    command.upgrade(config, revision)


def test_sqlserver_baseline_matches_adapted_foreign_key_actions() -> None:
    def actions(dialect: str) -> dict:
        audit = _baseline_for_dialect(dialect).tables["misa_audit_events"]
        return {tuple(key.column_keys): key.ondelete for key in audit.foreign_key_constraints}

    assert actions("sqlite")[("subject_owner_id",)] == "SET NULL"
    assert actions("mssql")[("subject_owner_id",)] is None
    assert actions("mssql")[("actor_user_id",)] == "SET NULL"


def test_sqlserver_schema_fixes_emit_filtered_indexes_and_unicode() -> None:
    sql = StringIO()
    config = Config(str(ALEMBIC_CONFIG), output_buffer=sql)
    config.attributes["url"] = "mssql+pyodbc://localhost/MISA"
    command.upgrade(config, "r13_0009:r13_0010", sql=True)
    emitted = sql.getvalue()
    assert "DROP CONSTRAINT uq_misa_chat_message_idempotency" in emitted
    assert "CREATE UNIQUE INDEX ux_misa_chat_message_idempotency" in emitted
    assert "WHERE idempotency_key IS NOT NULL" in emitted

    sql.truncate(0)
    sql.seek(0)
    command.upgrade(config, "r13_0011:r13_0012", sql=True)
    emitted = sql.getvalue()
    assert "ALTER COLUMN content NVARCHAR(max) NOT NULL" in emitted
    assert "ALTER COLUMN name NVARCHAR(200) NOT NULL" in emitted
    assert "WHERE normalized_key IS NOT NULL" in emitted


def test_fresh_sqlite_migration_preserves_unrelated_tables_and_data(tmp_path) -> None:
    db_path = tmp_path / "fresh.sqlite3"
    url = f"sqlite:///{db_path.as_posix()}"
    engine = create_engine(url)
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE customer_notes (id INTEGER PRIMARY KEY, note TEXT NOT NULL)"))
        connection.execute(text("INSERT INTO customer_notes VALUES (1, 'keep')"))

    _migrate(url)

    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    assert APP_TABLES.issubset(tables)
    assert VERSION_TABLE in tables
    assert "customer_notes" in tables
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT note FROM customer_notes WHERE id=1")) == "keep"
        assert connection.scalar(text(f"SELECT version_num FROM {VERSION_TABLE}")) == MIGRATION_HEAD
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO misa_user_accounts "
                "(id, username, user_role, login_id, password_hash, is_active, datecreated, datetimepc) "
                "VALUES (:id, 'Test User', 'USER', 'test-user', 'test-hash', 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            ),
            {"id": "01" * 16},
        )
    _migrate(url)
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT count(*) FROM misa_user_accounts")) == 1
        assert connection.scalar(text("SELECT note FROM customer_notes WHERE id=1")) == "keep"
    engine.dispose()


def test_unversioned_application_tables_block_migration_without_changes(tmp_path) -> None:
    db_path = tmp_path / "unversioned.sqlite3"
    url = f"sqlite:///{db_path.as_posix()}"
    engine = create_engine(url)
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE misa_legacy_record (id INTEGER PRIMARY KEY, value TEXT)"))
        connection.execute(text("INSERT INTO misa_legacy_record VALUES (1, 'preserve')"))

    with pytest.raises(RuntimeError, match="Unversioned or partially installed"):
        _migrate(url)

    assert set(inspect(engine).get_table_names()) == {"misa_legacy_record"}
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT value FROM misa_legacy_record WHERE id=1")) == "preserve"
    engine.dispose()


@pytest.mark.parametrize(
    ("revision", "ddl", "detail"),
    [
        ("r13_0001", "DROP TABLE misa_notifications", "missing tables: misa_notifications"),
        ("r13_0001", "ALTER TABLE misa_research_jobs ADD COLUMN dispatch_id VARCHAR(32)",
         "misa_research_jobs unexpected columns: dispatch_id"),
        (MIGRATION_HEAD, "DROP TABLE misa_notifications", "missing tables: misa_notifications"),
        (MIGRATION_HEAD, "ALTER TABLE misa_account_status_history DROP COLUMN reason",
         "misa_account_status_history missing columns: reason"),
    ],
)
def test_recorded_revision_does_not_hide_schema_drift(tmp_path, revision, ddl, detail) -> None:
    path = tmp_path / "drift.sqlite3"
    url = f"sqlite:///{path.as_posix()}"
    engine = create_engine(url)
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE unaffected (id INTEGER PRIMARY KEY)")
        connection.exec_driver_sql("INSERT INTO unaffected VALUES (1)")
    _migrate(url, revision)
    with engine.begin() as connection:
        connection.exec_driver_sql(ddl)
    with pytest.raises(RuntimeError, match=detail):
        _migrate(url)
    assert connection_version(engine) == revision
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT id FROM unaffected")) == 1
        assert connection.scalar(text("SELECT COUNT(*) FROM misa_audit_events")) == 0
    engine.dispose()


def test_migration_cli_skips_upgrade_when_schema_is_current(tmp_path, monkeypatch, capsys) -> None:
    from app import cli

    path = tmp_path / "current.sqlite3"
    url = f"sqlite:///{path.as_posix()}"
    _migrate(url)
    monkeypatch.setattr(cli, "get_database_url", lambda: url)

    def unexpected_upgrade(*args):
        pytest.fail("An up-to-date MISA schema should not invoke Alembic upgrade")

    monkeypatch.setattr(cli.command, "upgrade", unexpected_upgrade)
    assert cli.run_db_migrate(confirm_main_misa=True) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "database already up to date"
    assert result["revision"] == MIGRATION_HEAD


def test_application_tables_in_another_namespace_block_migration_without_changes(tmp_path) -> None:
    db_path = tmp_path / "other-namespace.sqlite3"
    url = f"sqlite:///{db_path.as_posix()}"
    engine = create_engine(url)
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE legacy_user_accounts (id INTEGER PRIMARY KEY, login_id TEXT NOT NULL)"))
        connection.execute(text("INSERT INTO legacy_user_accounts VALUES (1, 'preserve')"))

    with pytest.raises(RuntimeError, match="outside the configured MISA namespace"):
        _migrate(url)

    assert set(inspect(engine).get_table_names()) == {"legacy_user_accounts"}
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT login_id FROM legacy_user_accounts WHERE id=1")) == "preserve"
    engine.dispose()


def test_revision13_migration_preserves_legacy_history_and_tables(tmp_path) -> None:
    db_path = tmp_path / "legacy-history.sqlite3"
    url = f"sqlite:///{db_path.as_posix()}"
    engine = create_engine(url)
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)"))
        connection.execute(text("INSERT INTO alembic_version VALUES ('0003_row_level_security')"))
        connection.execute(text("CREATE TABLE organizations (id INTEGER PRIMARY KEY, name TEXT NOT NULL)"))
        connection.execute(text("INSERT INTO organizations VALUES (41, 'legacy customer')"))

    _migrate(url)
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == "0003_row_level_security"
        assert connection.scalar(text("SELECT name FROM organizations WHERE id=41")) == "legacy customer"
        assert connection.scalar(text(f"SELECT version_num FROM {VERSION_TABLE}")) == MIGRATION_HEAD
    engine.dispose()


def test_existing_schema_upgrade_requires_and_records_restore_verification(tmp_path) -> None:
    db_path = tmp_path / "upgrade-gate.sqlite3"
    url = f"sqlite:///{db_path.as_posix()}"
    engine = create_engine(url)
    _migrate(url, "r13_0001")
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO misa_user_accounts "
                "(id, username, user_role, login_id, password_hash, is_active, datecreated, datetimepc) "
                "VALUES (:id, 'Keep Existing', 'USER', 'keep-existing-user', 'test-hash', 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            ),
            {"id": "03" * 16},
        )
    with pytest.raises(RuntimeError, match="requires backup and restore-test reference"):
        _migrate(url)
    assert connection_version(engine) == "r13_0001"
    _migrate(url, backup_verification={k: v for k, v in ADOPTION_GATE.items() if k != "confirmation"})
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT username FROM misa_user_accounts WHERE login_id='keep-existing-user'")) == "Keep Existing"
        metadata = connection.scalar(text(
            "SELECT details FROM misa_audit_events WHERE action='database.migration_backup_restore_verified'"
        ))
        if isinstance(metadata, str):
            metadata = json.loads(metadata)
        assert metadata["restore_test_reference"] == ADOPTION_GATE["restore_test_reference"]
    engine.dispose()


def connection_version(engine) -> str | None:
    with engine.connect() as connection:
        if VERSION_TABLE not in inspect(connection).get_table_names():
            return None
        return connection.scalar(text(f"SELECT version_num FROM {VERSION_TABLE}"))


def _cleanup_live_identity_rows(engine, *, user_ids: tuple[uuid.UUID, ...], context_id: uuid.UUID | None = None, grant_id: uuid.UUID | None = None) -> None:
    with engine.connect() as connection:
        tables = set(inspect(connection).get_table_names())
    if not {"misa_user_accounts", "misa_audit_events"}.issubset(tables):
        return
    # SQLAlchemy Uuid uses CHAR(32) on MySQL and native uniqueidentifier on SQL Server.
    def stored_id(value):
        return value.hex if engine.dialect.name == "mysql" else str(value)

    params = {f"user_{index}": stored_id(value) for index, value in enumerate(user_ids)}
    binds = ", ".join(f":user_{index}" for index in range(len(user_ids)))
    with engine.begin() as connection:
        connection.execute(text(
            f"DELETE FROM misa_audit_events WHERE actor_user_id IN ({binds}) OR subject_owner_id IN ({binds})"
        ), params)
        if grant_id is not None and "misa_admin_access_grants" in tables:
            connection.execute(text("DELETE FROM misa_admin_access_grants WHERE id=:grant"), {"grant": stored_id(grant_id)})
        if context_id is not None and "misa_company_contexts" in tables:
            connection.execute(text("DELETE FROM misa_company_contexts WHERE id=:context"), {"context": stored_id(context_id)})
        for name in ("misa_account_sessions","misa_account_credentials"):
            if name in tables:
                connection.execute(text(f"DELETE FROM {name} WHERE user_id IN ({binds})"),params)
        connection.execute(text(f"DELETE FROM misa_user_accounts WHERE id IN ({binds})"), params)


def test_explicit_adoption_stamps_only_exact_schema_and_keeps_records(tmp_path, monkeypatch, capsys) -> None:
    from app import cli

    db_path = tmp_path / "adopt.sqlite3"
    url = f"sqlite:///{db_path.as_posix()}"
    engine = create_engine(url)
    _migrate(url, "r13_0001")
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO misa_user_accounts "
                "(id, username, user_role, login_id, password_hash, is_active, datecreated, datetimepc) "
                "VALUES (:id, 'Adopted User', 'USER', 'adopted-user', 'test-hash', 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            ),
            {"id": "02" * 16},
        )
        connection.execute(text(f"DROP TABLE {VERSION_TABLE}"))
    with engine.connect() as connection:
        validated = validate_schema_for_adoption(connection)
    assert set(validated) == BASELINE_TABLES

    monkeypatch.setattr(cli, "get_database_url", lambda: url)
    assert cli.run_db_adoption(**ADOPTION_GATE) == 0
    output = capsys.readouterr().out
    assert "application_records_rewritten\": false" in output
    assert "backup_restore_verification_recorded\": true" in output
    with engine.connect() as connection:
        assert connection.scalar(text(f"SELECT version_num FROM {VERSION_TABLE}")) == MIGRATION_HEAD
        assert "misa_system_state" in inspect(engine).get_table_names()
        assert connection.scalar(text("SELECT username FROM misa_user_accounts WHERE login_id='adopted-user'")) == "Adopted User"
        metadata = connection.scalar(text(
            "SELECT details FROM misa_audit_events WHERE action='database.adoption_backup_restore_verified'"
        ))
        if isinstance(metadata, str):
            metadata = json.loads(metadata)
        assert metadata["backup_reference"] == ADOPTION_GATE["backup_reference"]
        assert metadata["restore_test_reference"] == ADOPTION_GATE["restore_test_reference"]
    engine.dispose()


def test_incompatible_schema_is_never_stamped(tmp_path, monkeypatch, capsys) -> None:
    from app import cli

    db_path = tmp_path / "incompatible.sqlite3"
    url = f"sqlite:///{db_path.as_posix()}"
    engine = create_engine(url)
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE misa_user_accounts (id INTEGER PRIMARY KEY, login_id TEXT)"))

    monkeypatch.setattr(cli, "get_database_url", lambda: url)
    assert cli.run_db_adoption(**ADOPTION_GATE) == 2
    assert "Schema adoption refused" in capsys.readouterr().err
    assert VERSION_TABLE not in inspect(engine).get_table_names()
    assert inspect(engine).get_columns("misa_user_accounts")[0]["name"] == "id"
    engine.dispose()


def test_adoption_refuses_missing_restore_verification(tmp_path, monkeypatch, capsys) -> None:
    from app import cli

    db_path = tmp_path / "no-backup-evidence.sqlite3"
    url = f"sqlite:///{db_path.as_posix()}"
    monkeypatch.setattr(cli, "get_database_url", lambda: url)
    engine = create_engine(url)
    try:
        assert cli.run_db_adoption(
            confirmation="r13_0001",
            backup_reference="BACKUP-TEST-123",
            restore_test_reference="",
            verified_by="test-operator",
            verified_at="2025-01-01T00:00:00+00:00",
        ) == 2
        assert "backup and restore-test reference" in capsys.readouterr().err
        assert inspect(engine).get_table_names() == []
    finally:
        engine.dispose()


def test_super_admin_bootstrap_is_hidden_one_time_and_audited(tmp_path, monkeypatch, capsys) -> None:
    import builtins
    import getpass
    from app import cli
    from app.core.security import verify_password
    from app.db.revision13.models import SystemState

    db_path = tmp_path / "bootstrap.sqlite3"
    url = f"sqlite:///{db_path.as_posix()}"
    _migrate(url)
    monkeypatch.setattr(cli, "get_database_url", lambda: url)
    prompts = iter(["Platform Operator", "initial-root"])
    passwords = iter(["a-long-initial-password", "a-long-initial-password"])
    monkeypatch.setattr(builtins, "input", lambda _prompt: next(prompts))
    monkeypatch.setattr(getpass, "getpass", lambda _prompt: next(passwords))

    assert cli.run_bootstrap_super_admin() == 0
    output = capsys.readouterr().out
    assert "created\": true" in output
    assert "a-long-initial-password" not in output
    engine = create_engine(url)
    try:
        with Session(engine) as db:
            account = db.scalar(select(UserAccount).where(UserAccount.user_role == "SUPER_ADMIN"))
            assert account is not None and account.login_id == "initial-root"
            account_id = account.id
            assert verify_password("a-long-initial-password", account.password_hash)
            assert db.get(SystemState, "bootstrap.super_admin_id").value == str(account_id)
            assert db.scalar(select(AuditEvent.id).where(
                AuditEvent.action == "account.super_admin_bootstrapped",
                AuditEvent.actor_user_id == account_id,
            )) is not None

        prompts = iter(["Second Operator", "second-root"])
        passwords = iter(["another-long-password", "another-long-password"])
        assert cli.run_bootstrap_super_admin() == 2
        assert "already been completed" in capsys.readouterr().err
        with Session(engine) as db:
            assert db.scalar(select(UserAccount.id).where(UserAccount.user_role == "SUPER_ADMIN")) == account_id
    finally:
        engine.dispose()


def test_super_admin_password_reset_is_confirmed_and_audited(tmp_path, monkeypatch, capsys) -> None:
    import builtins
    import getpass
    from app import cli
    from app.core.security import verify_password

    db_path = tmp_path / "super-admin-reset.sqlite3"
    url = f"sqlite:///{db_path.as_posix()}"
    _migrate(url)
    monkeypatch.setattr(cli, "get_database_url", lambda: url)
    engine = create_engine(url)
    with Session(engine) as db:
        db.add(
            UserAccount(
                username="Platform Operator",
                user_role="SUPER_ADMIN",
                login_id="misa-admin",
                password_hash=hash_password("old-super-admin-password"),
                is_active=1,
                datecreated=utc_now(),
                datetimepc=utc_now(),
            )
        )
        db.commit()
    engine.dispose()

    prompts = iter(["misa-admin", "RESET"])
    passwords = iter(["new-super-admin-password", "new-super-admin-password"])
    monkeypatch.setattr(builtins, "input", lambda _prompt: next(prompts))
    monkeypatch.setattr(getpass, "getpass", lambda _prompt: next(passwords))

    assert cli.run_reset_super_admin_password() == 0
    output = capsys.readouterr().out
    assert '"reset": true' in output
    assert "new-super-admin-password" not in output

    engine = create_engine(url)
    try:
        with Session(engine) as db:
            account = db.scalar(select(UserAccount).where(UserAccount.login_id == "misa-admin"))
            assert account is not None
            assert verify_password("new-super-admin-password", account.password_hash)
            assert not verify_password("old-super-admin-password", account.password_hash)
            assert db.scalar(
                select(AuditEvent.id).where(
                    AuditEvent.action == "account.super_admin_password_reset",
                    AuditEvent.actor_user_id.is_(None),
                    AuditEvent.subject_owner_id == account.id,
                )
            ) is not None
    finally:
        engine.dispose()


def _sqlserver_variable(url: str) -> str | None:
    parsed = make_url(url)
    if parsed.get_backend_name() != "mssql":
        return None
    for variable, database in TEST_DATABASES.items():
        if parsed.database == database:
            return variable
    raise ValueError("SQL Server integration URL is outside the approved test databases")


def _live_engine(url: str):
    engine = create_engine(url, pool_pre_ping=True, hide_parameters=True)
    target = _sqlserver_variable(url)
    if target is not None:
        guard_disposable_sqlserver_engine(engine, target)
    return engine


def _safe_disposable_url(name: str, url: str) -> str:
    if name in TEST_DATABASES:
        disposable_sqlserver_url(name, url)
        return url
    parsed = make_url(url)
    host = (parsed.host or "").lower()
    if host not in {"localhost", "127.0.0.1", "::1"} and not (
        host.startswith("localhost\\") and len(host.split("\\", 1)[1]) > 0
    ):
        raise ValueError(f"{name} must point to a loopback disposable database")
    expected_databases = {
        "TEST_MYSQL_URL": ("misa_phase1_test_mysql", "mysql+pymysql"),
        "TEST_MYSQL_ADOPTION_URL": ("misa_phase1_adoption_test_mysql", "mysql+pymysql"),
        "TEST_MYSQL_INCOMPATIBLE_URL": ("misa_phase1_incompatible_test_mysql", "mysql+pymysql"),
    }
    expected = expected_databases.get(name)
    if expected is None:
        raise ValueError(f"{name} is not an approved integration-test URL variable")
    expected_database, expected_driver = expected
    if parsed.database != expected_database:
        raise ValueError(f"{name} must target the dedicated database {expected_database}")
    if parsed.drivername != expected_driver:
        raise ValueError(f"{name} must use the {expected_driver} SQLAlchemy driver")
    return url


def _test_url_variable(engine_name: str, suffix: str = "") -> str:
    engine_name_for_environment = {
        "mssql": "SQLSERVER",
        "mysql": "MYSQL",
    }[engine_name]
    return f"TEST_{engine_name_for_environment}{suffix}_URL"


def _test_url(engine_name: str) -> tuple[str, str] | None:
    name = _test_url_variable(engine_name)
    value = os.environ.get(name)
    return (name, value) if value else None


@pytest.mark.parametrize(
    ("variable", "valid_url"),
    [
        (
            "TEST_SQLSERVER_URL",
            "mssql+pyodbc://test:test@localhost/misa_phase1_test_sqlserver?driver=ODBC+Driver+18+for+SQL+Server&Encrypt=yes&TrustServerCertificate=no",
        ),
        ("TEST_MYSQL_URL", "mysql+pymysql://test:test@127.0.0.1:3306/misa_phase1_test_mysql"),
    ],
)
def test_test_url_guard_requires_exact_loopback_disposable_database(variable: str, valid_url: str) -> None:
    assert _safe_disposable_url(variable, valid_url) == valid_url
    wrong_name = valid_url.rsplit("/", 1)[0] + "/customer_production"
    with pytest.raises(ValueError):
        _safe_disposable_url(variable, wrong_name)
    remote = valid_url.replace("@127.0.0.1", "@db.example.invalid").replace(
        "@localhost", "@db.example.invalid"
    )
    with pytest.raises(ValueError):
        _safe_disposable_url(variable, remote)
    if variable == "TEST_SQLSERVER_URL":
        production = valid_url.replace("/misa_phase1_test_sqlserver?", "/MISA?")
        with pytest.raises(ValueError, match="exact disposable"):
            _safe_disposable_url(variable, production)
        untrusted_certificate = valid_url.replace(
            "TrustServerCertificate=no",
            "TrustServerCertificate=yes",
        )
        with pytest.raises(ValueError, match="validate the SQL Server certificate"):
            _safe_disposable_url(variable, untrusted_certificate)


def test_sqlserver_lan_target_requires_exact_approval(monkeypatch) -> None:
    name = "TEST_SQLSERVER_URL"
    url = (
        "mssql+pyodbc://test:test@db.example.test:14330/misa_phase1_test_sqlserver"
        "?driver=ODBC+Driver+18+for+SQL+Server&Encrypt=yes&TrustServerCertificate=no"
    )
    monkeypatch.setenv("TEST_SQLSERVER_LAN_ENDPOINT", "db.example.test:1433")
    with pytest.raises(ValueError, match="exact approved LAN endpoint"):
        _safe_disposable_url(name, url)
    monkeypatch.setenv("TEST_SQLSERVER_LAN_ENDPOINT", "db.example.test:14330")
    assert _safe_disposable_url(name, url) == url
    with pytest.raises(ValueError, match="restricted test login"):
        _safe_disposable_url(name, url.replace("test:test@", "sa:test@", 1))
    with pytest.raises(ValueError, match="unsupported connection option"):
        _safe_disposable_url(name, url + "&odbc_connect=forbidden")


def test_test_url_configuration_never_falls_back_to_application_database(monkeypatch) -> None:
    monkeypatch.delenv("TEST_MYSQL_URL", raising=False)
    monkeypatch.setenv("DATABASE_URL", "mysql+pymysql://app:secret@127.0.0.1:3306/misa_phase1_test_mysql")
    assert _test_url("mysql") is None


@pytest.mark.parametrize("dialect_name", ["mssql", "mysql"])
def test_live_revision13_fresh_database_migrations(dialect_name: str) -> None:
    configured = _test_url(dialect_name)
    if configured is None:
        pytest.skip(f"{_test_url_variable(dialect_name)} not configured; requires a disposable local {dialect_name} database")
    environment_name, raw_url = configured
    url = _safe_disposable_url(environment_name, raw_url)
    engine = _live_engine(url)
    try:
        inspector = inspect(engine)
        tables = set(inspector.get_table_names())
        app_tables = tables.intersection(APP_TABLES)
        versioned = VERSION_TABLE in tables
        if app_tables and not versioned:
            pytest.fail("Unversioned misa_ tables found; refusing migration. Inspect and adopt explicitly.")
        if versioned:
            with engine.connect() as connection:
                revision = connection.scalar(text(f"SELECT version_num FROM {VERSION_TABLE}"))
            if revision != MIGRATION_HEAD:
                pytest.fail("Use an empty disposable database or one already at the active migration head")

        _migrate(url)

        inspector = inspect(engine)
        assert APP_TABLES.issubset(set(inspector.get_table_names()))
        assert VERSION_TABLE in inspector.get_table_names()
        assert inspector.get_foreign_keys("misa_research_jobs")
        report = inspect_database(
            engine, expected_tables=APP_TABLES, disposable_sqlserver_target=_sqlserver_variable(url),
        )
        assert report["dialect"] == dialect_name
        assert report["migration_revisions"] == [MIGRATION_HEAD]
        assert report["missing_expected_tables"] == []
        assert report["mutated_database"] is False
        driver_distribution = {
            "mssql": "pyodbc",
            "mysql": "PyMySQL",
        }[dialect_name]
        print(
            f"Live {dialect_name}: server={report['server_version']}; "
            f"dialect_driver={engine.dialect.driver}; package={driver_distribution} {version(driver_distribution)}; "
            f"revision={report['migration_revisions'][0]}"
        )
    finally:
        engine.dispose()


@pytest.mark.parametrize("dialect_name", ["mssql", "mysql"])
def test_live_compatible_schema_adoption_preserves_records(dialect_name: str, monkeypatch, capsys) -> None:
    name = _test_url_variable(dialect_name, "_ADOPTION")
    configured = os.environ.get(name)
    if not configured:
        pytest.skip(f"{name} not configured; requires a separate empty disposable database")
    url = _safe_disposable_url(name, configured)
    engine = _live_engine(url)
    try:
        if inspect(engine).get_table_names():
            pytest.fail("Adoption test database must be empty; refusing to change existing tables")
        _migrate(url, "r13_0001")
        user_id = uuid.uuid4()
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO misa_user_accounts "
                    "(id, username, user_role, login_id, password_hash, is_active, datecreated, datetimepc) "
                    "VALUES (:id, 'Adopt Live', 'USER', :login, 'test-hash', 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
                ),
                {"id": user_id.hex if dialect_name == "mysql" else str(user_id), "login": f"adopt-{user_id.hex}"},
            )
        with pytest.raises(RuntimeError, match="requires backup and restore-test reference"):
            _migrate(url)
        assert connection_version(engine) == "r13_0001"
        with engine.begin() as connection:
            connection.execute(text(f"DROP TABLE {VERSION_TABLE}"))
        from app import cli

        monkeypatch.setattr(cli, "get_database_url", lambda: url)
        assert cli.run_db_adoption(**ADOPTION_GATE, _disposable_sqlserver_target=_sqlserver_variable(url)) == 0
        capsys.readouterr()
        with engine.connect() as connection:
            assert connection.scalar(text(f"SELECT version_num FROM {VERSION_TABLE}")) == MIGRATION_HEAD
            assert connection.scalar(text("SELECT username FROM misa_user_accounts WHERE id=:id"), {"id": user_id.hex if dialect_name == "mysql" else str(user_id)}) == "Adopt Live"
    finally:
        engine.dispose()


@pytest.mark.parametrize("dialect_name", ["mssql", "mysql"])
def test_live_incompatible_schema_adoption_is_refused_without_data_loss(dialect_name: str, monkeypatch, capsys) -> None:
    name = _test_url_variable(dialect_name, "_INCOMPATIBLE")
    configured = os.environ.get(name)
    if not configured:
        pytest.skip(f"{name} not configured; requires a separate empty disposable database")
    url = _safe_disposable_url(name, configured)
    engine = _live_engine(url)
    try:
        if inspect(engine).get_table_names():
            pytest.fail("Incompatible-schema test database must be empty; refusing to change existing tables")
        with engine.begin() as connection:
            connection.execute(text("CREATE TABLE misa_user_accounts (id INTEGER PRIMARY KEY, login_id VARCHAR(80))"))
            connection.execute(text("INSERT INTO misa_user_accounts VALUES (7, 'preserve-this')"))
        from app import cli

        monkeypatch.setattr(cli, "get_database_url", lambda: url)
        assert cli.run_db_adoption(**ADOPTION_GATE, _disposable_sqlserver_target=_sqlserver_variable(url)) == 2
        assert "Schema adoption refused" in capsys.readouterr().err
        with engine.connect() as connection:
            assert connection.scalar(text("SELECT login_id FROM misa_user_accounts WHERE id=7")) == "preserve-this"
            assert VERSION_TABLE not in inspect(connection).get_table_names()
    finally:
        engine.dispose()


@pytest.mark.parametrize("dialect_name", ["mssql", "mysql"])
def test_live_revision13_types_constraints_and_transactions(dialect_name: str) -> None:
    configured = _test_url(dialect_name)
    if configured is None:
        pytest.skip(f"{_test_url_variable(dialect_name)} not configured; disposable database required")
    environment_name, raw_url = configured
    url = _safe_disposable_url(environment_name, raw_url)
    engine = _live_engine(url)
    try:
        _migrate(url)
        now = utc_now()
        owner_id, other_id, context_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
        login_a = f"dbtest-{owner_id.hex}"
        login_b = f"dbtest-{other_id.hex}"
        with engine.connect() as connection:
            outer = connection.begin()
            try:
                with Session(bind=connection, join_transaction_mode="create_savepoint") as db:
                    owner = UserAccount(
                        id=owner_id, username="DB Test Owner", user_role="USER", login_id=login_a,
                        password_hash="test-hash", is_active=1, datecreated=now, datetimepc=now,
                    )
                    other = UserAccount(
                        id=other_id, username="DB Test Other", user_role="USER", login_id=login_b,
                        password_hash="test-hash", is_active=1, datecreated=now, datetimepc=now,
                    )
                    context = CompanyContext(
                        id=context_id, owner_user_id=owner_id, name="DB test context",
                        profile={"region": "UTC-test", "labels": ["portable", "json"]},
                        created_at=now, updated_at=now,
                    )
                    db.add_all([owner, other])
                    db.flush()
                    db.add(context)
                    db.flush()
                    db.expire_all()
                    round_trip = db.get(UserAccount, owner_id)
                    loaded_context = db.get(CompanyContext, context_id)
                    assert round_trip is not None and round_trip.id == owner_id
                    assert loaded_context.profile == {"region": "UTC-test", "labels": ["portable", "json"]}
                    assert loaded_context.created_at.tzinfo is not None
                    assert loaded_context.created_at.utcoffset().total_seconds() == 0

                    permission = FeaturePermission(
                        principal_role="ADMIN", feature=f"test-{owner_id.hex}", action="read",
                        is_enabled=True, changed_by_user_id=owner_id, changed_at=now,
                    )
                    db.add(permission)
                    db.flush()
                    assert db.get(FeaturePermission, permission.id).is_enabled is True

                    # PyMySQL classifies MySQL CHECK violations as OperationalError.
                    role_error = OperationalError if dialect_name == "mysql" else IntegrityError
                    with pytest.raises(role_error) as rejected:
                        with db.begin_nested():
                            db.add(UserAccount(
                                username="bad role", user_role="ROOT", login_id=f"bad-{owner_id.hex}",
                                password_hash="x", is_active=1, datecreated=now, datetimepc=now,
                            ))
                            db.flush()
                    if dialect_name == "mysql":
                        assert rejected.value.orig.args[0] == 3819
                        assert "ck_misa_user_role" in str(rejected.value.orig)
                    with pytest.raises(IntegrityError):
                        with db.begin_nested():
                            db.add(UserAccount(
                                username="duplicate", user_role="USER", login_id=login_a,
                                password_hash="x", is_active=1, datecreated=now, datetimepc=now,
                            ))
                            db.flush()
                    with pytest.raises(IntegrityError):
                        with db.begin_nested():
                            db.add(CompanyProduct(
                                owner_user_id=other_id, company_context_id=context_id, name="cross-owner",
                            ))
                            db.flush()

                    rolled_back_id = uuid.uuid4()
                    with db.begin_nested():
                        db.add(UserAccount(
                            id=rolled_back_id, username="rollback", user_role="USER",
                            login_id=f"rollback-{rolled_back_id.hex}", password_hash="x",
                            is_active=1, datecreated=now, datetimepc=now,
                        ))
                        db.flush()
                    db.expire_all()
                    assert db.get(UserAccount, rolled_back_id) is not None
                    db.rollback()
                    assert connection.scalar(
                        select(UserAccount.id).where(UserAccount.id == rolled_back_id)
                    ) is None
                outer.rollback()
            finally:
                if outer.is_active:
                    outer.rollback()

        inspector = inspect(engine)
        assert inspector.get_foreign_keys("misa_company_products")
        assert any(index.get("column_names") == ["owner_user_id"] for index in inspector.get_indexes("misa_company_contexts"))
        assert "uq_misa_permission_key" in {item["name"] for item in inspector.get_unique_constraints("misa_feature_permissions")}
    finally:
        engine.dispose()


@pytest.mark.parametrize("dialect_name", ["mssql", "mysql"])
def test_live_migration_lock_exclusion_release_and_disconnect_recovery(dialect_name: str) -> None:
    configured = _test_url(dialect_name)
    if configured is None:
        pytest.skip(f"{_test_url_variable(dialect_name)} not configured; disposable database required")
    environment_name, raw_url = configured
    url = _safe_disposable_url(environment_name, raw_url)
    engine = _live_engine(url)
    try:
        with engine.connect() as holder, engine.connect() as contender:
            with migration_lock(holder, timeout_seconds=0):
                with pytest.raises(MigrationLockError):
                    with migration_lock(contender, timeout_seconds=0):
                        pass
            with migration_lock(contender, timeout_seconds=2):
                pass
            with pytest.raises(RuntimeError, match="migration body failed"):
                with migration_lock(holder, timeout_seconds=1):
                    raise RuntimeError("migration body failed")
            with migration_lock(contender, timeout_seconds=2):
                pass
        stale = engine.connect()
        with pytest.raises(MigrationLockError):
            with migration_lock(stale, timeout_seconds=1):
                stale.invalidate()
        stale.close()
        with engine.connect() as recovered:
            with migration_lock(recovered, timeout_seconds=2):
                pass
    finally:
        engine.dispose()


@pytest.mark.parametrize("dialect_name", ["mssql", "mysql"])
def test_live_owner_authorization_and_expired_grant(dialect_name: str, monkeypatch) -> None:
    configured = _test_url(dialect_name)
    if configured is None:
        pytest.skip(f"{_test_url_variable(dialect_name)} not configured; disposable database required")
    environment_name, raw_url = configured
    url = _safe_disposable_url(environment_name, raw_url)
    engine = _live_engine(url)
    owner_id, admin_id, context_id, grant_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    issuer_id = uuid.uuid4()
    # MySQL DATETIME can round fractions up. Test equality at a timestamp
    # representable on every backend, independent of database round-trip time.
    now = utc_now().replace(microsecond=0)
    monkeypatch.setattr("app.modules.identity.access.utc_now", lambda: now)
    try:
        _migrate(url)
        with Session(engine) as db:
            owner = UserAccount(
                id=owner_id, username="Portable Owner", user_role="USER", login_id=f"owner-{owner_id.hex}",
                password_hash="test-hash", is_active=1, datecreated=now, datetimepc=now,
            )
            admin = UserAccount(
                id=admin_id, username="Portable Admin", user_role="ADMIN", login_id=f"admin-{admin_id.hex}",
                password_hash="test-hash", is_active=1, datecreated=now, datetimepc=now,
            )
            issuer = UserAccount(
                id=issuer_id, username="Independent issuer", user_role="SUPER_ADMIN",
                login_id=f"issuer-{issuer_id.hex}", password_hash="test-hash",
                is_active=1, datecreated=now, datetimepc=now,
            )
            db.add_all([owner, admin, issuer])
            db.flush()
            context = CompanyContext(id=context_id, owner_user_id=owner_id, name="private portable context")
            db.add(context)
            db.commit()
            context_id = context.id

            authorize_owner_access(
                db, actor=owner, target_owner_id=owner_id, scope="company_context:read",
                entity_type="company_context", entity_id=context_id,
            )
            with pytest.raises(HTTPException) as no_grant:
                authorize_owner_access(
                    db, actor=admin, target_owner_id=owner_id, scope="company_context:read",
                    entity_type="company_context", entity_id=context_id,
                )
            assert no_grant.value.status_code == 404

            db.add(AdminAccessGrant(
                id=grant_id, grantee_user_id=admin_id, grantee_role="ADMIN", target_user_id=owner_id,
                granted_by_user_id=issuer_id, scopes=["company_context:read"],
                created_at=now - timedelta(hours=1), expires_at=now,
            ))
            db.commit()
            assert db.get(AdminAccessGrant, grant_id).expires_at == now
            with pytest.raises(HTTPException) as expired:
                authorize_owner_access(
                    db, actor=admin, target_owner_id=owner_id, scope="company_context:read",
                    entity_type="company_context", entity_id=context_id,
                )
            assert expired.value.status_code == 404

            grant = db.get(AdminAccessGrant, grant_id)
            grant.expires_at = now + timedelta(hours=1)
            db.commit()
            authorize_owner_access(
                db, actor=admin, target_owner_id=owner_id, scope="company_context:read",
                entity_type="company_context", entity_id=context_id,
            )
            assert db.scalar(select(AuditEvent.id).where(
                AuditEvent.action == "owner_access.granted",
                AuditEvent.actor_user_id == admin_id,
                AuditEvent.entity_id == context_id,
            )) is not None
    finally:
        # Remove only rows created by this test from its explicitly disposable DB.
        _cleanup_live_identity_rows(engine, user_ids=(owner_id, admin_id, issuer_id), context_id=context_id, grant_id=grant_id)
        engine.dispose()


@pytest.mark.parametrize("dialect_name", ["mssql", "mysql"])
def test_live_super_admin_provision_and_password_authentication(dialect_name: str) -> None:
    configured = _test_url(dialect_name)
    if configured is None:
        pytest.skip(f"{_test_url_variable(dialect_name)} not configured; disposable database required")
    environment_name, raw_url = configured
    url = _safe_disposable_url(environment_name, raw_url)
    engine = _live_engine(url)
    root_id, account_id = uuid.uuid4(), uuid.uuid4()
    now = utc_now()
    try:
        _migrate(url)
        with Session(engine) as db:
            root = UserAccount(
                id=root_id, username="Identity Test Root", user_role="SUPER_ADMIN",
                login_id=f"root-{root_id.hex}", password_hash=hash_password("root-long-integration-password"),
                is_active=1, datecreated=now, datetimepc=now,
            )
            db.add(root)
            db.commit()
            account = provision_account(
                db, username="Live Provisioned", login_id=f"live-user-{account_id.hex}",
                user_role="USER", initial_password="user-long-integration-password", actor=root,
            )
            account_id = account.id
            from fastapi import Request
            token = login(
                LoginRequest(login_id=account.login_id, password="user-long-integration-password"),
                request=Request({"type":"http","headers":[]}),db=db,
            )
            assert token["user"].id == account_id
            assert token["user"].user_role == "USER"
            assert create_access_token(account_id, account.password_hash, uuid.uuid4())
    finally:
        _cleanup_live_identity_rows(engine, user_ids=(root_id, account_id))
        engine.dispose()


@pytest.mark.parametrize("dialect", ["sqlite", "mssql"])
def test_sqlserver_api_workflows(dialect, request, monkeypatch, tmp_path) -> None:
    """Run the same acceptance flow locally and on an authorized SQL Server fixture."""
    if dialect == "mssql":
        configured = _test_url("mssql")
        if configured is None:
            pytest.skip("TEST_SQLSERVER_URL not configured; an authorized disposable database is required")
        variable, raw_url = configured
        url = _safe_disposable_url(variable, raw_url)
        engine = _live_engine(url)
    else:
        engine = request.getfixturevalue("sqlite_engine")
        with engine.connect() as connection:
            connection.exec_driver_sql("PRAGMA foreign_keys=ON")
            assert connection.exec_driver_sql("PRAGMA foreign_keys").scalar_one() == 1
    from fastapi.testclient import TestClient
    from sqlalchemy.orm import sessionmaker

    from app.api.v1.chat import get_chat_provider
    from app.db.session import use_sessionmaker
    from app.main import app
    from app.modules.chat.providers import DeterministicFakeChatProvider
    from app.modules.files.storage import LocalPrivateFileStorage
    from tests.test_research_orchestration import _competitor, _configure_research, _create_job
    from tests.test_reports import _research_fixture, _user

    _configure_research(monkeypatch, tmp_path)
    monkeypatch.setattr(
        "app.modules.reports.service.get_file_storage", lambda: LocalPrivateFileStorage(tmp_path / "private")
    )
    login_suffix = uuid.uuid4().hex[:12]
    password = "isolated-workflow-password"
    try:
        if dialect == "mssql":
            inspect_database(engine, disposable_sqlserver_target=variable)
            _migrate(url)
        factory = sessionmaker(bind=engine, expire_on_commit=False)
        use_sessionmaker(factory)
        app.dependency_overrides[get_chat_provider] = DeterministicFakeChatProvider
        with factory() as db, TestClient(app) as client:
            _, root_headers = _user(db, f"sqlserver-root-{login_suffix}")

            def provision(role: str) -> tuple[str, dict[str, str]]:
                login_id = f"sqlserver-{role.lower()}-{login_suffix}"
                result = client.post("/api/v1/accounts", headers=root_headers, json={
                    "login_id": login_id, "username": login_id, "user_role": role,
                    "hours": 24,
                })
                assert result.status_code == 201, result.text
                setup = client.post("/api/v1/auth/login", json={"login_id":login_id,"password":result.json()["temporary_password"]})
                assert client.post("/api/v1/auth/password-setup", json={"setup_token":setup.json()["setup_token"],"password":password,"confirmation":password}).status_code==200
                logged_in = client.post("/api/v1/auth/login", json={"login_id": login_id, "password": password})
                assert logged_in.status_code == 200, logged_in.text
                return result.json()["id"], {"Authorization": f"Bearer {logged_in.json()['access_token']}"}

            owner_id, owner_headers = provision("USER")
            admin_id, admin_headers = provision("ADMIN")
            owner_path = f"/api/v1/accounts/{owner_id}"
            assert client.get(owner_path, headers=admin_headers).status_code == 404
            grant = client.post("/api/v1/admin/access-grants", headers=root_headers, json={
                "grantee_user_id": admin_id, "target_user_id": owner_id, "reason": "Scoped support test", "scopes": ["account:read"],
            })
            assert grant.status_code == 201, grant.text
            assert client.get(owner_path, headers=admin_headers).status_code == 200
            assert client.get("/api/v1/admin/monitoring", headers=admin_headers).status_code == 200

            conversation = client.post("/api/v1/chat/conversations", headers=owner_headers, json={})
            assert conversation.status_code == 201, conversation.text
            messages_url = f"/api/v1/chat/conversations/{conversation.json()['id']}/messages"
            first_request = {"content": "First question \u4e16\u754c", "idempotency_key": "sqlserver-first-test-key"}
            first = client.post(f"{messages_url}/stream", headers=owner_headers, json=first_request)
            second = client.post(f"{messages_url}/stream", headers=owner_headers, json={
                "content": "Second test question", "idempotency_key": "sqlserver-second-test-key",
            })
            assert first.status_code == second.status_code == 200, second.text
            assert "event: done" in first.text and "event: done" in second.text
            replay = client.post(f"{messages_url}/stream", headers=owner_headers, json=first_request)
            assert replay.status_code == 200
            messages = client.get(messages_url, headers=owner_headers).json()
            assert [message["role"] for message in messages] == ["USER", "ASSISTANT", "USER", "ASSISTANT"]
            assert messages[0]["content"] == first_request["content"]
            assert messages[1]["id"] in replay.text

            owner = db.get(UserAccount, uuid.UUID(owner_id))
            competitor = _competitor(db, owner.id)
            created = _create_job(client, owner_headers, competitor)
            assert created.status_code == 201, created.text
            job_url = f"/api/v1/research/jobs/{created.json()['id']}"
            started = client.post(f"{job_url}/start", headers=owner_headers)
            assert started.status_code == 200, started.text
            assert client.get(job_url, headers=owner_headers).json()["status"] == "COMPLETED"

            reanalysis = client.post(f"{job_url}/iterations", headers=owner_headers)
            assert reanalysis.status_code == 200, reanalysis.text
            latest = client.get(job_url, headers=owner_headers).json()
            assert latest["status"] == "COMPLETED"
            assert latest["current_iteration"] == 2

            _, job, iteration, finding, _ = _research_fixture(db, owner)
            report = client.post("/api/v1/reports", headers=owner_headers, json={
                "title": "SQL Server workflow report", "report_type": "COMPANY_RESEARCH",
                "research_job_id": str(job.id), "iteration_id": str(iteration.id),
                "finding_ids": [str(finding.id)], "formats": ["CSV"],
            })
            assert report.status_code == 201, report.text
            exported = report.json()["latest_version"]["files"][0]
            return_file = client.get(f"/api/v1/files/{exported['id']}/download", headers=owner_headers)
            assert return_file.status_code == 200 and return_file.content
    finally:
        app.dependency_overrides.pop(get_chat_provider, None)
        use_sessionmaker(None)
        engine.dispose()
