"""Read-only table and column checks for the linear Revision 13 migration chain."""

from __future__ import annotations

import ast
from dataclasses import dataclass
from inspect import getsource

from alembic.script import ScriptDirectory
from sqlalchemy import column, inspect, select, table
from sqlalchemy.engine import Connection

from app.db.revision13.base import ALEMBIC_VERSION_TABLE, APPLICATION_TABLE_PREFIX, Revision13Base


class SchemaPreflightError(RuntimeError):
    """The visible schema is inconsistent with the recorded migration revision."""


@dataclass(frozen=True)
class SchemaState:
    current_revision: str | None
    expected_revision: str
    pending_revisions: tuple[str, ...]


def _literal_name(node: ast.expr) -> str:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    raise SchemaPreflightError("Revision 13 schema operations must use literal object names for preflight")


def _operation(node: ast.AST, target: str) -> str | None:
    if (
        isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name) and node.func.value.id == target
    ):
        return node.func.attr
    return None


def _column_name(node: ast.expr) -> str:
    if (
        isinstance(node, ast.Call) and node.args
        and (isinstance(node.func, ast.Name) and node.func.id == "Column"
             or isinstance(node.func, ast.Attribute) and node.func.attr == "Column")
    ):
        return _literal_name(node.args[0])
    raise SchemaPreflightError("Revision 13 preflight could not read a declared column")


def _check_supported_change(operation: str | None, node: ast.AST) -> None:
    if operation in {"drop_table", "rename_table", "drop_column"} or (
        operation == "alter_column" and isinstance(node, ast.Call)
        and any(keyword.arg == "new_column_name" for keyword in node.keywords)
    ):
        raise SchemaPreflightError("Revision 13 preflight requires review for removed or renamed schema objects")


def _expected_columns(revisions) -> dict[str, set[str]]:
    # Use literal DDL declarations from upgrade functions without running a migration.
    result: dict[str, set[str]] = {}
    for revision in revisions:
        # r13_0016 uses a frozen SQLAlchemy table factory, including during preflight.
        if revision.revision in {"r13_0016", "r13_0017", "r13_0018", "r13_0019", "r13_0020", "r13_0021"}:
            result.update({t.name: set(t.columns.keys()) for t in revision.module.tables()})
            continue
        tree = ast.parse(getsource(revision.module.upgrade))
        for node in ast.walk(tree):
            op = _operation(node, "op")
            _check_supported_change(op, node)
            if op == "create_table":
                table_name = _literal_name(node.args[0])
                result[table_name] = {
                    _column_name(arg) for arg in node.args[1:]
                    if isinstance(arg, ast.Call)
                    and (getattr(arg.func, "attr", None) or getattr(arg.func, "id", None)) == "Column"
                }
            elif op == "add_column":
                result[_literal_name(node.args[0])].add(_column_name(node.args[1]))
            elif isinstance(node, ast.With):
                for item in node.items:
                    batch = item.context_expr
                    if _operation(batch, "op") != "batch_alter_table" or not isinstance(item.optional_vars, ast.Name):
                        continue
                    table_name = _literal_name(batch.args[0])
                    for change in (nested for statement in node.body for nested in ast.walk(statement)):
                        batch_op = _operation(change, item.optional_vars.id)
                        _check_supported_change(batch_op, change)
                        if batch_op == "add_column":
                            result[table_name].add(_column_name(change.args[0]))
    return result


def inspect_schema_state(
    connection: Connection,
    scripts: ScriptDirectory,
    *,
    allow_unversioned_stamp: bool = False,
) -> SchemaState:
    inspector = inspect(connection)
    schema = inspector.default_schema_name
    tables = set(inspector.get_table_names(schema=schema))
    app_tables = {name for name in tables if name.startswith(APPLICATION_TABLE_PREFIX)} - {ALEMBIC_VERSION_TABLE}
    model_columns = {name: set(model.columns.keys()) for name, model in Revision13Base.metadata.tables.items()}
    suffixes = tuple("_" + name.removeprefix(APPLICATION_TABLE_PREFIX) for name in model_columns)
    other_namespace = sorted(
        name for name in tables
        if not name.startswith(APPLICATION_TABLE_PREFIX)
        and name.endswith(suffixes + ("_alembic_version",))
    )
    if other_namespace:
        raise SchemaPreflightError("Application-like tables exist outside the configured MISA namespace: " + ", ".join(other_namespace))

    current = None
    if ALEMBIC_VERSION_TABLE in tables:
        history_columns = {entry["name"] for entry in inspector.get_columns(ALEMBIC_VERSION_TABLE, schema=schema)}
        if "version_num" not in history_columns:
            raise SchemaPreflightError("MISA migration history is missing the version_num column")
        history = table(ALEMBIC_VERSION_TABLE, column("version_num"), schema=schema)
        versions = list(connection.scalars(select(history.c.version_num)))
        if len(versions) != 1 or not versions[0]:
            raise SchemaPreflightError("MISA migration history must contain exactly one recorded revision")
        current = versions[0]
    elif app_tables and not allow_unversioned_stamp:
        raise SchemaPreflightError(
            "Unversioned or partially installed MISA application tables exist. "
            "Review the database with the read-only doctor before continuing."
        )

    revisions = list(reversed(list(scripts.walk_revisions())))
    revision_ids = [revision.revision for revision in revisions]
    head = scripts.get_current_head()
    if not head:
        raise SchemaPreflightError("MISA migration chain has no head revision")
    if current is not None and current not in revision_ids:
        raise SchemaPreflightError(f"Unrecognized MISA migration revision: {current}")

    applied = revision_ids.index(current) + 1 if current else 0
    if current == head:
        expected = model_columns
    elif applied or app_tables:
        # Explicit adoption independently validates the r13_0001 baseline.
        expected = _expected_columns(revisions[:applied or 1])
    else:
        expected = {}

    missing = sorted(expected.keys() - app_tables)
    unexpected = sorted(app_tables - expected.keys())
    discrepancies = []
    if missing:
        discrepancies.append("missing tables: " + ", ".join(missing))
    if unexpected:
        discrepancies.append("unexpected tables: " + ", ".join(unexpected))
    # Avoid one network round trip per table on the hosted PostgreSQL tunnel.
    common = sorted(expected.keys() & app_tables)
    reflected = (
        inspector.get_multi_columns(schema=schema, filter_names=common)
        if common and connection.dialect.name == "postgresql" else None
    )
    for name in common:
        columns = (reflected.get((schema, name), []) if reflected is not None
                   else inspector.get_columns(name, schema=schema))
        actual_columns = {entry["name"] for entry in columns}
        missing_columns = sorted(expected[name] - actual_columns)
        extra_columns = sorted(actual_columns - expected[name])
        if missing_columns:
            discrepancies.append(f"{name} missing columns: " + ", ".join(missing_columns))
        if extra_columns:
            discrepancies.append(f"{name} unexpected columns: " + ", ".join(extra_columns))
    if discrepancies:
        raise SchemaPreflightError(f"MISA schema drift at {current or 'unversioned'}: " + "; ".join(discrepancies))
    return SchemaState(current, head, tuple(revision_ids[applied:]))
