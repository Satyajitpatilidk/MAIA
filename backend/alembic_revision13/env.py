"""Isolated, prefix-scoped Alembic environment for Revision 13."""

from __future__ import annotations

import sys
import os
import re
from datetime import datetime, timezone
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from alembic.script import ScriptDirectory
from sqlalchemy import engine_from_config, event, pool, text

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_database_url  # noqa: E402
from app.db.revision13.base import (  # noqa: E402
    ALEMBIC_VERSION_TABLE,
    Revision13Base,
)
from app.db.revision13.disposable_sqlserver import (
    disposable_sqlserver_url, guard_disposable_sqlserver_engine,
)  # noqa: E402
from app.db.revision13.migration_lock import migration_lock  # noqa: E402
from app.db.revision13.migration_compat import adapt_migration_statement  # noqa: E402
from app.db.revision13.schema_state import inspect_schema_state  # noqa: E402
from app.db.revision13.models import AuditEvent  # noqa: E402
from sqlalchemy import insert  # noqa: E402
import app.db.revision13.models  # noqa: E402,F401

config = context.config
version_table = ALEMBIC_VERSION_TABLE
target_metadata = Revision13Base.metadata

if config.config_file_name is not None:
    fileConfig(config.config_file_name)


def _backup_verification() -> dict[str, str]:
    supplied = config.attributes.get("backup_verification") or {}
    result = {
        "backup_reference": str(supplied.get("backup_reference") or os.environ.get("MISA_BACKUP_REFERENCE", "")),
        "restore_test_reference": str(supplied.get("restore_test_reference") or os.environ.get("MISA_RESTORE_TEST_REFERENCE", "")),
        "verified_by": str(supplied.get("verified_by") or os.environ.get("MISA_BACKUP_VERIFIED_BY", "")).strip(),
        "verified_at": str(supplied.get("verified_at") or os.environ.get("MISA_BACKUP_VERIFIED_AT", "")),
    }
    reference_pattern = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{2,199}$")
    if not reference_pattern.fullmatch(result["backup_reference"]) or not reference_pattern.fullmatch(result["restore_test_reference"]):
        raise RuntimeError("Existing-schema migration requires backup and restore-test reference IDs")
    if not result["verified_by"] or len(result["verified_by"]) > 120:
        raise RuntimeError("Existing-schema migration requires a backup verifier identity")
    try:
        stamp = datetime.fromisoformat(result["verified_at"].replace("Z", "+00:00"))
    except ValueError as exc:
        raise RuntimeError("Existing-schema migration requires an ISO-8601 verification timestamp") from exc
    if stamp.tzinfo is None or stamp > datetime.now(timezone.utc):
        raise RuntimeError("Backup verification timestamp must include timezone and not be in the future")
    result["verified_at"] = stamp.astimezone(timezone.utc).isoformat()
    return result


def run_migrations_offline() -> None:
    url = config.attributes.get("url") or get_database_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        version_table=version_table,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    url = config.attributes.get("url") or get_database_url()
    test_target = config.attributes.get("disposable_sqlserver_target")
    if test_target is not None:
        disposable_sqlserver_url(test_target, url)
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    if test_target is not None:
        guard_disposable_sqlserver_engine(connectable, test_target)
    with connectable.connect() as connection:
        if connection.dialect.name == "mssql" and test_target is None:
            current_database = connection.execute(text("SELECT DB_NAME()")).scalar()
            if str(current_database).casefold() != "misa":
                raise RuntimeError("Database connection verification failed: current database is not MISA")
        timeout_seconds = int(os.environ.get("MISA_MIGRATION_LOCK_TIMEOUT_SECONDS", "60"))
        listener = None
        if connection.dialect.name == "mssql":
            def listener(conn, cursor, statement, parameters, context_, executemany):
                return adapt_migration_statement(statement, conn.dialect.name), parameters

            event.listen(connection, "before_cursor_execute", listener, retval=True)
        try:
            with migration_lock(connection, timeout_seconds=timeout_seconds):
                # Preflight must run after lock acquisition to avoid two first-time
                # installers both observing an empty namespace before either DDL.
                state = inspect_schema_state(
                    connection, ScriptDirectory.from_config(config),
                    allow_unversioned_stamp=bool(config.attributes.get("allow_unversioned_stamp")),
                )
                current = state.current_revision
                connection.rollback()
                pending = bool(state.pending_revisions)
                main_sqlserver = connection.dialect.name == "mssql" and test_target is None
                if main_sqlserver and pending and not config.attributes.get("allow_main_misa_migration"):
                    raise RuntimeError("Use the dedicated MISA migration command with explicit approval")
                if pending and (current is not None or main_sqlserver):
                    verification = _backup_verification()
                    if current is not None and not config.attributes.get("backup_verification_recorded"):
                        with connection.begin():
                            connection.execute(
                                insert(AuditEvent).values(
                                    actor_user_id=None,
                                    action="database.migration_backup_restore_verified",
                                    entity_type="database_migration",
                                    details=verification,
                                    created_at=datetime.fromisoformat(verification["verified_at"]),
                                )
                            )
                context.configure(
                    connection=connection,
                    target_metadata=target_metadata,
                    compare_type=True,
                    version_table=version_table,
                )
                with context.begin_transaction():
                    context.run_migrations()
        finally:
            if listener is not None:
                event.remove(connection, "before_cursor_execute", listener)


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
