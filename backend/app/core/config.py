# --- app/core/config.py: central settings (module: core) ---
"""All settings come from environment variables or the project-root .env file.
Nothing secret is hardcoded here. Required values fail fast at startup."""
from functools import lru_cache
import os
from pathlib import Path
import re
from typing import Literal

from pydantic import AliasChoices, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError
from dotenv import dotenv_values

# Project root = the folder holding docker-compose.yml and .env
# (this file lives at backend/app/core/config.py, so the root is 3 levels up)
ROOT_DIR = Path(__file__).resolve().parents[3]


def _environment_value(name: str, default: str = "") -> str:
    value = os.environ.get(name)
    if value is not None:
        return value
    configured = dotenv_values(ROOT_DIR / ".env").get(name)
    return configured if isinstance(configured, str) else default


def _sqlserver_url() -> str:
    supplied_server = _environment_value("DB_SERVER").strip()
    supplied_database = _environment_value("DB_DATABASE").strip()
    supplied_username = _environment_value("DB_USERNAME").strip()
    supplied_password = _environment_value("DB_PASSWORD").strip()

    alias_host = _environment_value("SQLSERVER_HOST").strip()
    alias_database = _environment_value("SQLSERVER_DATABASE").strip()
    alias_username = _environment_value("SQLSERVER_USERNAME").strip()
    alias_password = _environment_value("SQLSERVER_PASSWORD").strip()

    host = supplied_server or alias_host
    database = supplied_database or alias_database
    if not host:
        raise ValueError("DB_SERVER is required for the SQL Server MISA connection")
    if not database:
        raise ValueError("DB_DATABASE must be MISA")
    if database.casefold() != "misa":
        raise ValueError("DB_DATABASE must be MISA exactly")
    if alias_database and alias_database.casefold() != "misa":
        raise ValueError("SQLSERVER_DATABASE must resolve to MISA")
    if supplied_database and alias_database and supplied_database.casefold() != alias_database.casefold():
        raise ValueError("DB_DATABASE and SQLSERVER_DATABASE conflict; both must resolve to MISA")
    if supplied_server and alias_host and supplied_server != alias_host:
        raise ValueError("DB_SERVER and SQLSERVER_HOST conflict")
    if supplied_username and alias_username and supplied_username != alias_username:
        raise ValueError("DB_USERNAME and SQLSERVER_USERNAME conflict")
    if supplied_password and alias_password and supplied_password != alias_password:
        raise ValueError("DB_PASSWORD and SQLSERVER_PASSWORD conflict")

    driver = _environment_value("SQLSERVER_DRIVER", "ODBC Driver 18 for SQL Server").strip()
    driver = driver or "ODBC Driver 18 for SQL Server"
    auth_mode = (_environment_value("SQLSERVER_AUTH_MODE", "sql").strip() or "sql").casefold()
    environment = (
        _environment_value("APP_ENV").strip()
        or _environment_value("ENVIRONMENT", "development").strip()
        or "development"
    ).casefold()
    trust_certificate = (
        _environment_value("SQLSERVER_TRUST_SERVER_CERTIFICATE", "no").strip().casefold()
        in {"1", "true", "yes"}
    )
    if trust_certificate and environment != "development":
        raise ValueError("SQLSERVER_TRUST_SERVER_CERTIFICATE is allowed only in development")

    query = {
        "driver": driver,
        "Encrypt": "yes",
        "TrustServerCertificate": "yes" if trust_certificate else "no",
    }
    expected_certificate_name = _environment_value("SQLSERVER_HOST_NAME_IN_CERTIFICATE").strip()
    if expected_certificate_name:
        query["HostNameInCertificate"] = expected_certificate_name
    query["APP"] = "MISA database operations"
    username: str | None = None
    password: str | None = None
    if auth_mode in {"windows", "integrated", "windows_integrated"}:
        query["Trusted_Connection"] = "yes"
    elif auth_mode in {"sql", "sql_server"}:
        username = supplied_username or alias_username
        password = supplied_password or alias_password
        if not username or not password:
            raise ValueError("DB_USERNAME and DB_PASSWORD are required for SQL authentication")
    else:
        raise ValueError("SQLSERVER_AUTH_MODE must be 'sql' or 'windows'")

    port_value = _environment_value("SQLSERVER_PORT").strip()
    try:
        port = int(port_value) if port_value else None
    except ValueError as exc:
        raise ValueError("SQLSERVER_PORT must be a valid TCP port") from exc
    if port is not None and not 1 <= port <= 65535:
        raise ValueError("SQLSERVER_PORT must be between 1 and 65535")

    return URL.create(
        "mssql+pyodbc",
        username=username,
        password=password,
        host=host,
        port=port,
        database=database,
        query=query,
    ).render_as_string(hide_password=False)


def _validate_database_url(value: str) -> str:
    try:
        url = make_url(value)
    except (ArgumentError, TypeError, ValueError):
        raise ValueError("DATABASE_URL must be a valid SQLAlchemy database URL") from None
    dialect = url.drivername.partition("+")[0]
    if dialect not in {"sqlite", "mssql"}:
        raise ValueError("DATABASE_URL is not allowed for application database access; SQL Server MISA is required")
    if dialect == "mssql":
        if url.drivername != "mssql+pyodbc":
            raise ValueError("SQL Server DATABASE_URL must use the pyodbc driver")
        if (url.database or "").casefold() != "misa":
            raise ValueError("SQL Server DATABASE_URL must target MISA exactly")
        query = {key.casefold(): str(item).casefold() for key, item in url.query.items()}
        if len(query) != len(url.query) or any(not isinstance(item, str) for item in url.query.values()):
            raise ValueError("SQL Server URL cannot repeat connection options")
        if set(query) - {
            "driver", "encrypt", "trustservercertificate", "trusted_connection",
            "hostnameincertificate", "authentication", "app",
        }:
            raise ValueError("SQL Server URL contains an unsupported connection option")
        if query.get("driver") != "odbc driver 18 for sql server":
            raise ValueError("SQL Server DATABASE_URL must use ODBC Driver 18")
        if query.get("encrypt") not in {"yes", "true", "1"}:
            raise ValueError("SQL Server DATABASE_URL must enable encryption")
        if query.get("trustservercertificate") not in {"no", "false", "0"}:
            environment = (
                _environment_value("APP_ENV").strip()
                or _environment_value("ENVIRONMENT", "development").strip()
                or "development"
            ).casefold()
            opted_in = _environment_value("SQLSERVER_TRUST_SERVER_CERTIFICATE", "no").strip().casefold() in {"1", "true", "yes"}
            if not (environment == "development" and opted_in and query.get("trustservercertificate") in {"yes", "true", "1"}):
                raise ValueError("SQL Server DATABASE_URL must validate the server certificate")
        integrated = query.get("trusted_connection") in {"yes", "true", "1"} or query.get("authentication") == "activedirectoryintegrated"
        if not integrated and (not url.username or not url.password):
            raise ValueError("SQL Server DATABASE_URL must use SQL authentication or Windows Integrated Authentication")
    if dialect == "sqlite" and not url.database:
        raise ValueError("SQLite DATABASE_URL must name a database")
    return value


def get_database_url() -> str:
    """Resolve only the explicitly validated SQL Server MISA target."""
    database_type = (_environment_value("DATABASE_TYPE", "sqlserver").strip() or "sqlserver").casefold()
    if database_type not in {"sqlserver", "mssql"}:
        raise ValueError("The application database must be SQL Server MISA")
    value = _sqlserver_url()
    return _validate_database_url(value)


def verify_misa_database_name(current_database: str | None) -> None:
    """Reject any connection that is not currently in the MISA database."""
    if str(current_database).casefold() != "misa":
        raise RuntimeError("Database connection verification failed: current database is not MISA")


class Settings(BaseSettings):
    """Typed application settings loaded from .env."""

    # Absolute .env path, so it works no matter which folder you run from
    model_config = SettingsConfigDict(
        env_file=ROOT_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,
    )

    APP_NAME: str = "MISA"
    DB_SERVER: str = ""
    DB_DATABASE: str = ""
    DB_USERNAME: str = ""
    DB_PASSWORD: str = ""
    # SQL Server is primary; explicit SQLite URLs remain available for isolated tests.
    DATABASE_URL: str = ""
    # Redis is only needed from Phase 3 (Celery); default points at local Docker
    REDIS_URL: str = "redis://localhost:6379/0"
    # SECURITY: signing key for login tokens; must be long and random
    # Revision 13 names this APP_SIGNING_SECRET; retain the earlier setting as
    # an alias so existing local installations can migrate without code edits.
    JWT_SECRET_KEY: str = Field(
        min_length=32,
        validation_alias=AliasChoices("APP_SIGNING_SECRET", "JWT_SECRET_KEY"),
    )
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    # Angular dev server origin allowed to call the API
    CORS_ORIGINS: list[str] = ["http://localhost:4200"]
    # Files go to a local folder until object storage is added (Phase 7)
    STORAGE_LOCAL_DIR: str = "storage_data"
    FILE_MAX_UPLOAD_BYTES: int = Field(default=25 * 1024 * 1024, ge=1024, le=1024 * 1024 * 1024)
    # Separate least-privilege runtime connection. DB_* settings are for database operations.
    APP_DATABASE_URL: str | None = None
    ENVIRONMENT: str = Field(
        default="development",
        validation_alias=AliasChoices("APP_ENV", "ENVIRONMENT"),
    )
    CREDENTIAL_ENCRYPTION_KEY: str = ""
    META_APP_ID: str = ""
    META_APP_SECRET: SecretStr = SecretStr("")
    META_GRAPH_API_VERSION: str = "v27.0"
    META_OAUTH_REDIRECT_URI: str = ""
    META_INSTAGRAM_ACCOUNT_ID: str = ""
    CHAT_PROVIDER: str = "deterministic_fake"
    CHAT_MODEL: str = "deterministic-v1"
    CHAT_MAX_MESSAGE_CHARS: int = Field(default=12000, ge=1, le=50000)
    CHAT_MAX_HISTORY_TOKENS: int = Field(default=12000, ge=1000, le=100000)
    CHAT_MAX_OUTPUT_TOKENS: int = Field(default=2048, ge=64, le=16000)
    CHAT_REQUEST_TIMEOUT_SECONDS: int = Field(default=60, ge=1, le=300)
    CHAT_MAX_RETRIES: int = Field(default=2, ge=0, le=5)
    CHAT_MAX_TOOL_ROUNDS: int = Field(default=4, ge=0, le=12)
    CHAT_TOOL_TIMEOUT_SECONDS: int = Field(default=3, ge=1, le=30)
    CHAT_RATE_LIMIT_PER_MINUTE: int = Field(default=20, ge=1, le=1000)
    RESEARCH_TASK_MODE: Literal["background", "celery"] = "background"
    RESEARCH_CHECKPOINT_BACKEND: Literal["sqlite", "memory"] = "sqlite"
    RESEARCH_CHECKPOINT_URL: str = "research_checkpoints.sqlite3"
    RESEARCH_AGENT_TIMEOUT_SECONDS: int = Field(default=30, ge=1, le=300)
    RESEARCH_MAX_AGENT_RETRIES: int = Field(default=1, ge=0, le=5)

    @field_validator("META_GRAPH_API_VERSION")
    @classmethod
    def validate_meta_graph_api_version(cls, value: str) -> str:
        if not re.fullmatch(r"v\d+\.\d+", value.strip()):
            raise ValueError("META_GRAPH_API_VERSION must use the format vNN.N")
        return value.strip()

    @field_validator("DATABASE_URL")
    @classmethod
    def validate_database_url(cls, value: str) -> str:
        """Validate without echoing credentials or connecting to the database."""
        explicit_misa_keys = any(
            _environment_value(name)
            for name in ("DB_SERVER", "DB_DATABASE", "DB_USERNAME", "DB_PASSWORD")
        )
        if explicit_misa_keys:
            return get_database_url()
        if not value.strip():
            return get_database_url()
        return _validate_database_url(value)


@lru_cache
def get_settings() -> Settings:
    """Return the cached Settings object (read once per process)."""
    return Settings()
