"""One-off guarded PostgreSQL backup and restore rehearsal for an existing MISA database.

Run from ``backend`` after creating a separate, empty PostgreSQL database whose name
starts with ``misa_restore_test``. Set ``MISA_RESTORE_TEST_DATABASE_URL`` to that
database's connection URL. The source is the configured ``DATABASE_URL``. This helper
requires the native ``pg_dump`` and ``pg_restore`` commands and never drops or cleans
the restore target.

Example (PowerShell, from backend)::

    $env:MISA_RESTORE_TEST_DATABASE_URL = "postgresql+psycopg://.../misa_restore_test"
    .\venv\Scripts\python.exe .\scripts\hostinger_migration_backup_check.py --verified-by "Your Name"

The restore-test URL and source URL are read from process/environment configuration;
they are never included in command-line arguments or printed by this script.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import uuid

from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import URL, make_url

from app.core.config import get_database_url


def _pg_environment(url: URL) -> dict[str, str]:
    environment = os.environ.copy()
    if url.password:
        environment["PGPASSWORD"] = url.password
    for option, variable in (
        ("sslmode", "PGSSLMODE"),
        ("sslrootcert", "PGSSLROOTCERT"),
        ("sslcert", "PGSSLCERT"),
        ("sslkey", "PGSSLKEY"),
        ("sslcrl", "PGSSLCRL"),
        ("gssencmode", "PGGSSENCMODE"),
        ("connect_timeout", "PGCONNECT_TIMEOUT"),
    ):
        value = url.query.get(option)
        if value is not None:
            environment[variable] = str(value)
    environment.setdefault("PGCONNECT_TIMEOUT", "15")
    return environment


def _pg_args(url: URL) -> list[str]:
    if url.get_backend_name() != "postgresql":
        raise ValueError("Both database URLs must use PostgreSQL.")
    if not url.host or not url.database:
        raise ValueError("Database URL must include a host and database name.")
    args = ["--no-password", "--host", url.host, "--port", str(url.port or 5432)]
    if url.username:
        args.extend(("--username", url.username))
    args.extend(("--dbname", url.database))
    return args


def _run(command: list[str], *, environment: dict[str, str], action: str) -> None:
    result = subprocess.run(command, env=environment, capture_output=True, text=True, check=False)
    if result.returncode:
        # Native client stderr can include operational details; avoid echoing it into
        # automation logs where shell-provided URLs or connection settings may leak.
        raise RuntimeError(f"{action} failed (exit code {result.returncode}); inspect the local PostgreSQL client log.")


def run(*, verified_by: str, backup_dir: Path | None = None) -> dict:
    pg_dump = shutil.which("pg_dump")
    pg_restore = shutil.which("pg_restore")
    if not pg_dump or not pg_restore:
        raise RuntimeError("Install PostgreSQL client tools that provide pg_dump and pg_restore, then retry.")

    source = make_url(get_database_url())
    target_text = os.environ.get("MISA_RESTORE_TEST_DATABASE_URL", "").strip()
    if not target_text:
        raise RuntimeError("Set MISA_RESTORE_TEST_DATABASE_URL to a separate empty restore-test database.")
    target = make_url(target_text)
    source_args = _pg_args(source)
    target_args = _pg_args(target)
    target_name = str(target.database or "")
    if not target_name.startswith("misa_restore_test"):
        raise RuntimeError("Restore target database name must start with misa_restore_test.")
    if (source.host.casefold(), source.port or 5432, source.database) == (
        target.host.casefold(), target.port or 5432, target.database,
    ):
        raise RuntimeError("Restore target resolves to the live source database; refusing to continue.")
    verifier = verified_by.strip()
    if not verifier or len(verifier) > 120:
        raise ValueError("Provide the backup verifier's name (1 to 120 characters).")

    target_engine = create_engine(target, pool_pre_ping=True, connect_args={"connect_timeout": 15})
    try:
        with target_engine.connect() as connection:
            current_database = connection.exec_driver_sql("SELECT current_database()").scalar_one()
            if current_database != target.database:
                raise RuntimeError("Restore connection reached an unexpected database.")
            existing = inspect(connection).get_table_names(schema="public")
            if existing:
                raise RuntimeError("Restore target is not empty; refusing to overwrite or clean existing tables.")
    finally:
        target_engine.dispose()

    destination = backup_dir or Path(tempfile.gettempdir()) / "misa-hostinger-backups"
    destination.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_id = uuid.uuid4().hex[:10]
    archive = destination / f"misa-hostinger-{stamp}-{run_id}.dump"
    metadata = destination / f"misa-hostinger-{stamp}-{run_id}.verification.json"
    def snapshot(connection):
        names = sorted(t for t in inspect(connection).get_table_names(schema="public") if t.startswith("misa_"))
        quote = connection.dialect.identifier_preparer.quote
        version = connection.exec_driver_sql("SELECT version_num FROM public.misa_alembic_version").scalar_one()
        counts = {name: connection.exec_driver_sql(f"SELECT count(*) FROM public.{quote(name)}").scalar_one() for name in names}
        return version, counts

    source_env = _pg_environment(source)
    target_env = _pg_environment(target)

    source_engine = create_engine(source, isolation_level="REPEATABLE READ")
    try:
        with source_engine.connect() as connection:
            token = connection.exec_driver_sql("SELECT pg_export_snapshot()").scalar_one()
            source_revision, counts = snapshot(connection)
            _run(
                [pg_dump, *source_args, "--snapshot", token, "--format=custom", "--no-owner", "--no-privileges", "--file", str(archive)],
                environment=source_env, action="Native PostgreSQL backup",
            )
    finally:
        source_engine.dispose()
    if not archive.is_file() or archive.stat().st_size == 0:
        raise RuntimeError("pg_dump did not produce a non-empty backup archive.")
    _run([pg_restore, "--list", str(archive)], environment=source_env, action="Backup archive verification")
    _run(
        [pg_restore, *target_args, "--no-owner", "--no-privileges", "--exit-on-error", "--single-transaction", str(archive)],
        environment=target_env,
        action="Restore rehearsal",
    )

    target_engine = create_engine(target, pool_pre_ping=True, connect_args={"connect_timeout": 15})
    try:
        with target_engine.connect() as connection:
            restored_tables = inspect(connection).get_table_names(schema="public")
            if not restored_tables:
                raise RuntimeError("Restore completed but no public tables were found in the test database.")
            if snapshot(connection) != (source_revision, counts):
                raise RuntimeError("Restored revision or MISA table counts differ from the backup snapshot.")
    finally:
        target_engine.dispose()

    verified_at = datetime.now(timezone.utc).isoformat()
    result = {
        "backup_reference": archive.name,
        "restore_test_reference": f"restore-tested-{run_id}",
        "verified_by": verifier,
        "verified_at": verified_at,
        "source_revision": source_revision,
        "counts": counts,
        "restored_table_count": str(len(restored_tables)),
        "backup_path": str(archive.resolve()),
    }
    metadata.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verified-by", required=True, help="Operator who ran and verified the restore rehearsal")
    parser.add_argument("--backup-dir", type=Path, help="Secure local directory for the private backup and verification record")
    args = parser.parse_args()
    try:
        result = run(verified_by=args.verified_by, backup_dir=args.backup_dir)
    except Exception as exc:
        print(f"Backup/restore rehearsal did not complete: {exc}", file=sys.stderr)
        return 2

    print(json.dumps(result, indent=2))
    print("\nPowerShell migration evidence variables:")
    for name in ("backup_reference", "restore_test_reference", "verified_by", "verified_at"):
        env_name = ("MISA_BACKUP_" if name.startswith("verified_") else "MISA_") + name.upper()
        print(f'$env:{env_name} = "{result[name]}"')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
