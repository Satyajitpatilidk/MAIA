"""Database URL selection is validated without opening a database connection."""

import pytest
from pydantic import ValidationError
from sqlalchemy.engine import make_url

from app.core.config import Settings, get_database_url, verify_misa_database_name


@pytest.mark.parametrize(
    "database_url",
    [
        "mssql+pyodbc://operator:secret@db.example.test/MISA?driver=ODBC+Driver+18+for+SQL+Server&Encrypt=yes&TrustServerCertificate=no",
        "sqlite:///:memory:",
    ],
)
def test_supported_database_urls_parse_without_connecting(database_url: str) -> None:
    settings = Settings(
        DATABASE_URL=database_url,
        APP_SIGNING_SECRET="test-signing-secret-value-32-characters",
    )

    assert settings.DATABASE_URL == database_url


@pytest.mark.parametrize(
    "database_url",
    [
        "not-a-url",
        "oracle+cx_oracle://operator:secret@db.example.test/app",
        "mysql://operator:secret@db.example.test/app",
        "postgresql+psycopg2://operator:secret@db.example.test/app",
        "mssql+pyodbc://operator:secret@db.example.test/OTHER?driver=ODBC+Driver+18+for+SQL+Server&Encrypt=yes&TrustServerCertificate=no",
    ],
)
def test_unsupported_database_urls_fail_without_echoing_credentials(database_url: str) -> None:
    with pytest.raises(ValidationError) as error:
        Settings(
            DATABASE_URL=database_url,
            APP_SIGNING_SECRET="test-signing-secret-value-32-characters",
        )

    assert "secret" not in str(error.value)


def _set_sqlserver_environment(monkeypatch, **values: str) -> None:
    defaults = {
        "DATABASE_URL": "",
        "DATABASE_TYPE": "sqlserver",
        "DB_SERVER": "localhost\\SQLEXPRESS",
        "DB_DATABASE": "MISA",
        "DB_USERNAME": "test-user",
        "DB_PASSWORD": "test-password",
        "SQLSERVER_HOST": "localhost\\SQLEXPRESS",
        "SQLSERVER_PORT": "",
        "SQLSERVER_DATABASE": "MISA",
        "SQLSERVER_USERNAME": "test-user",
        "SQLSERVER_PASSWORD": "test-password",
        "SQLSERVER_DRIVER": "ODBC Driver 18 for SQL Server",
        "SQLSERVER_AUTH_MODE": "sql",
        "SQLSERVER_TRUST_SERVER_CERTIFICATE": "no",
        "APP_ENV": "development",
    }
    defaults.update(values)
    for name, value in defaults.items():
        monkeypatch.setenv(name, value)


def test_sqlserver_url_is_built_with_odbc18_and_tls_validation(monkeypatch) -> None:
    _set_sqlserver_environment(monkeypatch)

    url = make_url(get_database_url())

    assert url.drivername == "mssql+pyodbc"
    assert url.host == "localhost\\SQLEXPRESS"
    assert url.database == "MISA"
    assert url.query["driver"] == "ODBC Driver 18 for SQL Server"
    assert url.query["Encrypt"] == "yes"
    assert url.query["TrustServerCertificate"] == "no"
    assert url.password == "test-password"


def test_sqlserver_windows_integrated_auth_omits_password(monkeypatch) -> None:
    _set_sqlserver_environment(
        monkeypatch,
        SQLSERVER_AUTH_MODE="windows",
        SQLSERVER_USERNAME="",
        SQLSERVER_PASSWORD="",
    )

    url = make_url(get_database_url())

    assert url.username is None
    assert url.password is None
    assert url.query["Trusted_Connection"] == "yes"


def test_sqlserver_certificate_override_is_opt_in_for_development(monkeypatch) -> None:
    _set_sqlserver_environment(monkeypatch, SQLSERVER_TRUST_SERVER_CERTIFICATE="yes")
    assert make_url(get_database_url()).query["TrustServerCertificate"] == "yes"

    _set_sqlserver_environment(
        monkeypatch,
        SQLSERVER_TRUST_SERVER_CERTIFICATE="yes",
        APP_ENV="production",
    )
    with pytest.raises(ValueError, match="only in development"):
        get_database_url()


def test_db_environment_variables_are_trimmed_and_database_must_be_misa(monkeypatch) -> None:
    _set_sqlserver_environment(
        monkeypatch,
        DB_SERVER="  localhost\\SQLEXPRESS  ",
        DB_DATABASE="  MISA  ",
        DB_USERNAME="  test-user  ",
        DB_PASSWORD="  test-password  ",
    )
    url = make_url(get_database_url())
    assert url.host == "localhost\\SQLEXPRESS"
    assert url.database == "MISA"
    assert url.username == "test-user"
    assert url.password == "test-password"

    _set_sqlserver_environment(monkeypatch, DB_DATABASE="OTHER")
    with pytest.raises(ValueError, match="MISA exactly"):
        get_database_url()


def test_database_url_does_not_fallback_and_conflicting_alias_is_rejected(monkeypatch) -> None:
    _set_sqlserver_environment(
        monkeypatch,
        DB_DATABASE="MISA",
        SQLSERVER_DATABASE="OTHER",
        DATABASE_URL="sqlite:///:memory:",
    )
    with pytest.raises(ValueError, match="SQLSERVER_DATABASE"):
        get_database_url()

    monkeypatch.setenv("DB_SERVER", "")
    monkeypatch.setenv("DB_DATABASE", "")
    monkeypatch.setenv("DB_USERNAME", "")
    monkeypatch.setenv("DB_PASSWORD", "")
    monkeypatch.setenv("SQLSERVER_DATABASE", "")
    monkeypatch.setenv("SQLSERVER_HOST", "")
    monkeypatch.setenv("SQLSERVER_USERNAME", "")
    monkeypatch.setenv("SQLSERVER_PASSWORD", "")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///:memory:")
    with pytest.raises(ValueError, match="DB_SERVER"):
        get_database_url()


def test_sqlserver_requires_encryption_and_certificate_validation(monkeypatch) -> None:
    _set_sqlserver_environment(monkeypatch, DATABASE_URL="mssql+pyodbc://user:pass@localhost/MISA?driver=ODBC+Driver+18+for+SQL+Server")
    for name in (
        "DB_SERVER",
        "DB_DATABASE",
        "DB_USERNAME",
        "DB_PASSWORD",
        "SQLSERVER_HOST",
        "SQLSERVER_DATABASE",
        "SQLSERVER_USERNAME",
        "SQLSERVER_PASSWORD",
    ):
        monkeypatch.setenv(name, "")
    with pytest.raises(ValidationError, match="enable encryption"):
        Settings(
            DATABASE_URL="mssql+pyodbc://user:pass@localhost/MISA?driver=ODBC+Driver+18+for+SQL+Server",
            APP_SIGNING_SECRET="test-signing-secret-value-32-characters",
        )


def test_db_name_verification_accepts_only_misa_case_insensitively() -> None:
    verify_misa_database_name("MISA")
    verify_misa_database_name("misa")
    for wrong in (None, "", "master", "tempdb", "OTHER"):
        with pytest.raises(RuntimeError, match="not MISA"):
            verify_misa_database_name(wrong)


def test_main_migration_requires_approval_before_resolving_connection(monkeypatch):
    from app import cli

    def unexpected_connection():
        pytest.fail("Migration must stop before reading connection settings")

    monkeypatch.setattr(cli, "get_database_url", unexpected_connection)
    assert cli.run_db_migrate() == 2


def test_postgresql_runtime_settings_need_only_the_app_role(monkeypatch):
    monkeypatch.setenv("DATABASE_TYPE", "postgresql")
    url = "postgresql+psycopg://misa_app:secret@db.example.test/misa?sslmode=verify-full"
    settings = Settings(DATABASE_URL="", APP_DATABASE_URL=url)

    assert settings.APP_DATABASE_URL == url
    assert settings.DATABASE_URL == ""
    monkeypatch.setenv("DATABASE_URL", "")
    with pytest.raises(ValueError, match="PostgreSQL migration connection"):
        get_database_url()


@pytest.mark.parametrize("options", ["sslmode=require", "sslmode=verify-full&host=elsewhere", "sslmode=verify-full&sslmode=disable"])
def test_postgresql_rejects_unverified_or_ambiguous_server_urls(monkeypatch, options):
    monkeypatch.setenv("DATABASE_TYPE", "postgresql")
    with pytest.raises(ValidationError) as error:
        Settings(DATABASE_URL=f"postgresql+psycopg://misa_migrator:private-password@db.example.test/misa?{options}")

    assert "private-password" not in str(error.value)


@pytest.mark.parametrize("query,expected", [("", "8"), ("?connect_timeout=4", "4")])
def test_runtime_postgres_bounds_connection_wait_without_overriding_deployment(query, expected):
    from app.db.session import _postgresql_engine
    engine = _postgresql_engine("", "postgresql+psycopg://app:secret@localhost/misa" + query)
    try:
        assert engine.url.query["connect_timeout"] == expected
        assert engine.pool.timeout() == 8
    finally:
        engine.dispose()
