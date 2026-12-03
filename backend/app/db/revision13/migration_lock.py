"""Database-scoped migration locks for supported application databases."""

from __future__ import annotations

from contextlib import contextmanager
import hashlib
from time import monotonic, sleep
from typing import Iterator

from sqlalchemy import text
from sqlalchemy.engine import Connection

_POSTGRESQL_LOCK_KEY = int.from_bytes(hashlib.sha256(b"misa:alembic:r13").digest()[:8], signed=True)


class MigrationLockError(RuntimeError):
    """Raised when a migration lock cannot be acquired or released safely."""


def _mysql_lock_name(connection: Connection) -> str:
    database = connection.engine.url.database or "default"
    suffix = hashlib.sha256(database.encode("utf-8")).hexdigest()[:16]
    return f"misa:alembic:r13:{suffix}"


def _sqlserver_lock_name() -> str:
    return "misa:alembic:r13"


def _acquire_postgresql_lock(connection: Connection, timeout_seconds: int) -> None:
    deadline = monotonic() + timeout_seconds
    while not connection.execute(
        text("SELECT pg_try_advisory_lock(:key)"), {"key": _POSTGRESQL_LOCK_KEY}
    ).scalar_one():
        connection.rollback()
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise MigrationLockError("Timed out waiting for the PostgreSQL migration lock")
        sleep(min(0.1, remaining))


@contextmanager
def migration_lock(connection: Connection, *, timeout_seconds: int = 60) -> Iterator[None]:
    """Hold a session-level engine lock for the complete Alembic migration.

    SQL Server application locks and PostgreSQL advisory locks are database-scoped.
    MySQL named locks include the database name because
    their namespace is server-wide.
    SQLite is retained for isolated tests/dev and relies on SQLite's own writer
    serialization.
    """
    if timeout_seconds < 0:
        raise ValueError("Migration lock timeout cannot be negative")
    dialect = connection.dialect.name
    acquired = False
    lock_name: str | None = None
    if dialect == "mysql":
        lock_name = _mysql_lock_name(connection)
        acquired = connection.execute(
            text("SELECT GET_LOCK(:lock_name, :timeout_seconds)"),
            {"lock_name": lock_name, "timeout_seconds": timeout_seconds},
        ).scalar() == 1
        if not acquired:
            raise MigrationLockError("Timed out waiting for the MySQL migration lock")
    elif dialect == "mssql":
        lock_name = _sqlserver_lock_name()
        lock_result = connection.execute(
            text(
                "DECLARE @lock_result int; "
                "EXEC @lock_result = sys.sp_getapplock "
                "@Resource=:lock_name, @LockMode='Exclusive', "
                "@LockOwner='Session', @LockTimeout=:timeout_ms, "
                "@DbPrincipal='public'; "
                "SELECT @lock_result"
            ),
            {"lock_name": lock_name, "timeout_ms": timeout_seconds * 1000},
        ).scalar()
        if lock_result is None or lock_result < 0:
            if lock_result == -1:
                raise MigrationLockError("Timed out waiting for the SQL Server migration lock")
            raise MigrationLockError("Could not acquire the SQL Server migration lock")
        acquired = True
    elif dialect == "postgresql":
        _acquire_postgresql_lock(connection, timeout_seconds)
        acquired = True
    elif dialect != "sqlite":
        raise MigrationLockError(f"Migration locking is unsupported for dialect {dialect}")

    try:
        # End SQLAlchemy's autobegin transaction created by acquisition; these
        # lock types are session-scoped and survive this rollback. Keep this
        # inside try so a rollback failure still attempts release/invalidation.
        if dialect in {"mysql", "mssql", "postgresql"}:
            connection.rollback()
        yield
    finally:
        if acquired and dialect == "postgresql":
            try:
                connection.rollback()
                released = connection.execute(
                    text("SELECT pg_advisory_unlock(:key)"), {"key": _POSTGRESQL_LOCK_KEY}
                ).scalar_one()
                connection.rollback()
                if not released:
                    raise RuntimeError("PostgreSQL did not hold the migration lock")
            except Exception as exc:
                connection.invalidate()
                raise MigrationLockError("Could not release PostgreSQL migration lock; connection invalidated") from exc
        elif acquired and dialect == "mysql" and lock_name is not None:
            try:
                released = connection.execute(
                    text("SELECT RELEASE_LOCK(:lock_name)"), {"lock_name": lock_name}
                ).scalar()
                connection.rollback()
                if released != 1:
                    connection.invalidate()
                    raise MigrationLockError("Could not release MySQL migration lock; connection invalidated")
            except MigrationLockError:
                raise
            except Exception as exc:
                connection.invalidate()
                raise MigrationLockError("Could not release MySQL migration lock; connection invalidated") from exc
        elif acquired and dialect == "mssql" and lock_name is not None:
            try:
                released = connection.execute(
                    text(
                        "DECLARE @release_result int; "
                        "EXEC @release_result = sys.sp_releaseapplock "
                        "@Resource=:lock_name, @LockOwner='Session', "
                        "@DbPrincipal='public'; "
                        "SELECT @release_result"
                    ),
                    {"lock_name": lock_name},
                ).scalar()
                connection.rollback()
                if released is None or released < 0:
                    connection.invalidate()
                    raise MigrationLockError("Could not release SQL Server migration lock; connection invalidated")
            except MigrationLockError:
                raise
            except Exception as exc:
                connection.invalidate()
                raise MigrationLockError("Could not release SQL Server migration lock; connection invalidated") from exc
