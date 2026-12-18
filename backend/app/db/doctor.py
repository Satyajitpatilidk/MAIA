"""Read-only database inspection for the Revision 13 application namespace."""

from __future__ import annotations

from typing import Any

from alembic.script import ScriptDirectory
from sqlalchemy import Engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError

from app.db.revision13.base import ALEMBIC_VERSION_TABLE, APPLICATION_TABLE_PREFIX
from app.db.revision13.disposable_sqlserver import verify_disposable_sqlserver_connection
from app.db.session import verify_database_target
from app.db.revision13.schema_state import SchemaPreflightError, inspect_schema_state


LEGACY_TABLES = frozenset(
    {
        "organizations",
        "users",
        "organization_members",
        "invitations",
        "workspaces",
        "workspace_members",
        "companies",
        "company_products",
        "competitors",
        "competitor_profiles",
        "research_jobs",
        "collaborative_documents",
    }
)


class DatabaseDoctorError(RuntimeError):
    """A sanitized error raised when a read-only database inspection fails."""


def inspect_database(
    engine: Engine,
    *,
    table_prefix: str = APPLICATION_TABLE_PREFIX,
    version_table: str = ALEMBIC_VERSION_TABLE,
    expected_tables: set[str] | None = None,
    disposable_sqlserver_target: str | None = None,
    revision_scripts: ScriptDirectory | None = None,
) -> dict[str, Any]:
    """Return table structure and namespace status without changing database state."""
    if table_prefix and not table_prefix.replace("_", "").isalnum():
        raise ValueError("Database table prefix must contain only letters, digits, and underscores")
    if not version_table or not version_table.replace("_", "").isalnum():
        raise ValueError("Migration version table name is invalid")

    try:
        with engine.connect() as connection:
            if disposable_sqlserver_target is not None:
                verify_disposable_sqlserver_connection(connection, disposable_sqlserver_target)
            else:
                try:
                    verify_database_target(connection)
                except RuntimeError as exc:
                    raise DatabaseDoctorError(str(exc)) from exc
            connection.execute(text("SELECT 1"))
            inspector = inspect(connection)
            table_names = sorted(inspector.get_table_names())
            tables: dict[str, Any] = {}
            # Batch metadata reads across remote PostgreSQL connections.
            dialect = engine.dialect.name
            bulk = {}
            if dialect == "postgresql" and table_names:
                for kind in ("columns", "pk_constraint", "indexes", "foreign_keys", "unique_constraints", "check_constraints"):
                    bulk[kind] = getattr(inspector, "get_multi_" + kind)(filter_names=table_names)
            def reflect(kind, name):
                if (None, name) in bulk.get(kind, {}):
                    return bulk[kind][None, name]
                if kind == "unique_constraints":
                    return _unique_constraints(connection, inspector, name, dialect)
                if kind == "check_constraints":
                    return _check_constraints(connection, inspector, name, dialect)
                return getattr(inspector, "get_" + kind)(name)
            for table_name in table_names:
                columns = reflect("columns", table_name)
                tables[table_name] = {
                    "columns": [
                        {
                            "name": column["name"],
                            "type": str(column["type"]),
                            "nullable": bool(column["nullable"]),
                            "default": str(column["default"]) if column.get("default") is not None else None,
                        }
                        for column in columns
                    ],
                    "primary_key": reflect("pk_constraint", table_name),
                    "indexes": reflect("indexes", table_name),
                    "foreign_keys": reflect("foreign_keys", table_name),
                    "unique_constraints": reflect("unique_constraints", table_name),
                    "check_constraints": reflect("check_constraints", table_name),
                }

            detected_revisions: dict[str, list[str]] = {}
            for candidate in dict.fromkeys((version_table, "alembic_version")):
                if candidate in table_names:
                    quoted_table = engine.dialect.identifier_preparer.quote(candidate)
                    result = connection.execute(text(f"SELECT version_num FROM {quoted_table}"))
                    detected_revisions[candidate] = [str(row[0]) for row in result]
            version_rows = detected_revisions.get(version_table, [])

            legacy = sorted(set(table_names).intersection(LEGACY_TABLES))
            app_tables = sorted(
                name for name in table_names if name.startswith(table_prefix) and name != version_table
            )
            unrelated = sorted(
                name
                for name in table_names
                if not name.startswith(table_prefix) and name != version_table
            )
            expected = expected_tables or set()
            missing = sorted(expected.difference(table_names))
            report = {
                "connected": True,
                "dialect": engine.dialect.name,
                "server_version": _server_version(connection, engine.dialect.name),
                "namespace": {"table_prefix": table_prefix, "version_table": version_table},
                "migration_revisions": version_rows,
                "detected_migration_versions": detected_revisions,
                "application_tables": app_tables,
                "legacy_schema_conflicts": legacy,
                "unrelated_tables": unrelated,
                "missing_expected_tables": missing,
                "tables": tables,
                "permissions": {
                    "metadata_read": "available",
                    "write_privileges": "not_probed_read_only",
                },
                "mutated_database": False,
            }
            if revision_scripts is not None:
                try:
                    state = inspect_schema_state(connection, revision_scripts)
                except SchemaPreflightError as exc:
                    report["migration_preflight"] = {"status": "blocked", "detail": str(exc)}
                else:
                    report["migration_preflight"] = {
                        "status": "pending" if state.pending_revisions else "up_to_date",
                        "current_revision": state.current_revision,
                        "expected_revision": state.expected_revision,
                        "pending_revisions": list(state.pending_revisions),
                    }
            return report
    except SQLAlchemyError as exc:
        # SQLAlchemy exception messages commonly include a full URL. Do not forward them.
        dialect = engine.dialect.name
        raise DatabaseDoctorError(
            f"Could not inspect the configured {dialect} database; connection and read permissions were not verified."
        ) from exc


def _server_version(connection, dialect: str) -> str | None:
    """Get a non-sensitive server version using a dialect-safe metadata query."""
    try:
        if dialect == "postgresql":
            return str(connection.execute(text("SHOW server_version")).scalar_one())
        if dialect == "mysql":
            return str(connection.execute(text("SELECT VERSION()")).scalar_one())
        if dialect == "mssql":
            return str(
                connection.execute(
                    text("SELECT CAST(SERVERPROPERTY('ProductVersion') AS nvarchar(128))")
                ).scalar_one()
            )
        if dialect == "sqlite":
            return str(connection.execute(text("SELECT sqlite_version()")).scalar_one())
    except SQLAlchemyError:
        return None
    return None


def _check_constraints(connection, inspector, table_name: str, dialect: str) -> list[dict[str, Any]]:
    """Read SQL Server check constraints from the current database's catalog."""
    if dialect != "mssql":
        return inspector.get_check_constraints(table_name)
    rows = connection.execute(
        text(
            "SELECT cc.name, cc.definition AS sqltext "
            "FROM sys.check_constraints AS cc "
            "JOIN sys.tables AS t ON t.object_id = cc.parent_object_id "
            "JOIN sys.schemas AS s ON s.schema_id = t.schema_id "
            "WHERE s.name = :schema_name AND t.name = :table_name "
            "ORDER BY cc.name"
        ),
        {
            "schema_name": inspector.default_schema_name or "dbo",
            "table_name": table_name,
        },
    )
    return [{"name": row.name, "sqltext": row.sqltext} for row in rows]


def _unique_constraints(connection, inspector, table_name: str, dialect: str) -> list[dict[str, Any]]:
    """Read SQL Server unique constraints from the current database's catalog."""
    if dialect != "mssql":
        return inspector.get_unique_constraints(table_name)
    rows = connection.execute(
        text(
            "SELECT kc.name, c.name AS column_name "
            "FROM sys.key_constraints AS kc "
            "JOIN sys.tables AS t ON t.object_id = kc.parent_object_id "
            "JOIN sys.schemas AS s ON s.schema_id = t.schema_id "
            "JOIN sys.index_columns AS ic "
            "ON ic.object_id = kc.parent_object_id AND ic.index_id = kc.unique_index_id "
            "JOIN sys.columns AS c "
            "ON c.object_id = ic.object_id AND c.column_id = ic.column_id "
            "WHERE kc.type = 'UQ' AND s.name = :schema_name AND t.name = :table_name "
            "ORDER BY kc.name, ic.key_ordinal"
        ),
        {
            "schema_name": inspector.default_schema_name or "dbo",
            "table_name": table_name,
        },
    )
    grouped: dict[str, list[str]] = {}
    for row in rows:
        grouped.setdefault(row.name, []).append(row.column_name)
    return [{"name": name, "column_names": columns} for name, columns in grouped.items()]


def database_dialect(url: str) -> str:
    """Return a credential-free dialect label for display in CLI output."""
    return make_url(url).get_backend_name()
