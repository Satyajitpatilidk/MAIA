"""Operational commands that are safe to run against existing databases."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

from dotenv import dotenv_values
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, insert, inspect, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import get_database_url
from app.db.doctor import DatabaseDoctorError, inspect_database
from app.db.revision13.adoption import SchemaAdoptionError, validate_schema_for_adoption
from app.db.revision13.disposable_sqlserver import guard_disposable_sqlserver_engine
from app.db.revision13.schema_state import SchemaPreflightError, inspect_schema_state
from app.db.session import verify_database_target
from app.db.revision13.base import Revision13Base
import app.db.revision13.models  # noqa: F401
from app.db.revision13.models import AuditEvent, SystemState, UserAccount
from app.core.security import hash_password
from app.db.revision13.base import utc_now

ROOT_DIR = Path(__file__).resolve().parents[2]
REVISION13_CONFIG = ROOT_DIR / "backend" / "alembic_revision13.ini"


def _environment_value(name: str, default: str = "") -> str:
    """Read one setting with process environment taking precedence over root .env."""
    value = os.environ.get(name)
    if value is not None:
        return value
    return str(dotenv_values(ROOT_DIR / ".env").get(name) or default)


def run_db_doctor() -> int:
    try:
        url = get_database_url()
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    prefix = _environment_value("DB_TABLE_PREFIX", "misa_")
    version_table = _environment_value("DB_VERSION_TABLE", f"{prefix}alembic_version")
    engine = None
    try:
        engine = create_engine(url, pool_pre_ping=True)
        report = inspect_database(
            engine,
            table_prefix=prefix,
            version_table=version_table,
            expected_tables=set(Revision13Base.metadata.tables),
            revision_scripts=ScriptDirectory.from_config(Config(str(REVISION13_CONFIG))),
        )
    except (DatabaseDoctorError, SQLAlchemyError, ValueError) as exc:
        # Never print driver messages or URLs: they may include credentials.
        print(str(exc) if isinstance(exc, DatabaseDoctorError) else "Database inspection failed; verify the selected engine and read permissions.", file=sys.stderr)
        return 2
    finally:
        if engine is not None:
            engine.dispose()

    print(json.dumps(report, indent=2, default=str))
    return 0


def run_db_migrate(*, confirm_main_misa: bool = False) -> int:
    """Apply pending revisions only after the operator has approved the main target."""
    if not confirm_main_misa:
        print("MISA migration requires explicit approval with --confirm-main-misa.", file=sys.stderr)
        return 2
    try:
        url = get_database_url()
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    engine = None
    try:
        config = Config(str(REVISION13_CONFIG))
        scripts = ScriptDirectory.from_config(config)
        engine = create_engine(url, pool_pre_ping=True)
        with engine.connect() as connection:
            verify_database_target(connection)
            state = inspect_schema_state(connection, scripts)
        if not state.pending_revisions:
            print(json.dumps({
                "database": engine.url.database,
                "revision": state.current_revision,
                "status": "database already up to date",
            }))
            return 0
        config.attributes["url"] = url
        config.attributes["allow_main_misa_migration"] = True
        command.upgrade(config, "head")
        with engine.connect() as connection:
            verify_database_target(connection)
            result = inspect_schema_state(connection, scripts)
        if result.pending_revisions:
            raise SchemaPreflightError("The upgrade did not reach the expected MISA revision")
        print(
            json.dumps(
                {
                    "database": engine.url.database,
                    "revision": result.current_revision,
                    "status": "migration completed",
                }
            )
        )
        return 0
    except SchemaPreflightError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except SQLAlchemyError:
        print("MISA database connection or migration failed; database details and credentials were not emitted.", file=sys.stderr)
        return 2
    except Exception:
        print("MISA migration refused or failed safely; no credential or database error details were emitted.", file=sys.stderr)
        return 2
    finally:
        if engine is not None:
            engine.dispose()


def run_db_adoption(
    *, confirmation: str, backup_reference: str, restore_test_reference: str,
    verified_by: str, verified_at: str, _disposable_sqlserver_target: str | None = None,
) -> int:
    """Stamp only after schema validation and an auditable backup/restore gate."""
    reference_pattern = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{2,199}$")
    if confirmation != "r13_0001":
        print("Adoption requires --confirm r13_0001.", file=sys.stderr)
        return 2
    if not reference_pattern.fullmatch(backup_reference) or not reference_pattern.fullmatch(restore_test_reference):
        print("Adoption requires non-secret backup and restore-test reference IDs (not paths, URLs, or credentials).", file=sys.stderr)
        return 2
    if not verified_by.strip() or len(verified_by.strip()) > 120:
        print("Adoption requires --verified-by with an operator identity.", file=sys.stderr)
        return 2
    try:
        verification_time = datetime.fromisoformat(verified_at.replace("Z", "+00:00"))
    except ValueError:
        print("--verified-at must be an ISO-8601 timestamp with timezone.", file=sys.stderr)
        return 2
    if verification_time.tzinfo is None or verification_time > datetime.now(timezone.utc):
        print("--verified-at must be a timezone-aware timestamp no later than now.", file=sys.stderr)
        return 2
    verification_time = verification_time.astimezone(timezone.utc)
    try:
        url = get_database_url()
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    engine = None
    try:
        engine = create_engine(url, pool_pre_ping=True)
        if _disposable_sqlserver_target is not None:
            guard_disposable_sqlserver_engine(engine, _disposable_sqlserver_target)
        with engine.connect() as connection:
            if _disposable_sqlserver_target is None:
                verify_database_target(connection)
            adopted_tables = validate_schema_for_adoption(connection)
        # The exact r13_0001 baseline includes the audit table. Record the
        # restore-verification attestation before stamping or applying DDL.
        with engine.begin() as connection:
            connection.execute(
                insert(AuditEvent).values(
                    actor_user_id=None,
                    action="database.adoption_backup_restore_verified",
                    entity_type="database_migration",
                    details={
                        "backup_reference": backup_reference,
                        "restore_test_reference": restore_test_reference,
                        "verified_by": verified_by.strip(),
                        "verified_at": verification_time.isoformat(),
                    },
                    created_at=verification_time,
                )
            )
        config = Config(str(ROOT_DIR / "backend" / "alembic_revision13.ini"))
        config.attributes["url"] = url
        config.attributes["disposable_sqlserver_target"] = _disposable_sqlserver_target
        config.attributes["allow_main_misa_migration"] = _disposable_sqlserver_target is None
        config.attributes["allow_unversioned_stamp"] = True
        config.attributes["backup_verification"] = {
            "backup_reference": backup_reference,
            "restore_test_reference": restore_test_reference,
            "verified_by": verified_by.strip(),
            "verified_at": verification_time.isoformat(),
        }
        config.attributes["backup_verification_recorded"] = True
        command.stamp(config, "r13_0001")
        command.upgrade(config, "head")
    except SchemaAdoptionError as exc:
        print(f"Schema adoption refused: {exc}", file=sys.stderr)
        return 2
    except Exception:
        print("Schema adoption failed; no credential or database error details were emitted.", file=sys.stderr)
        return 2
    finally:
        if engine is not None:
            engine.dispose()

    print(json.dumps({
        "adopted_revision": ScriptDirectory.from_config(config).get_current_head(),
        "validated_tables": adopted_tables,
        "backup_restore_verification_recorded": True,
        "application_records_rewritten": False,
    }, indent=2))
    return 0


def run_bootstrap_super_admin() -> int:
    """Create exactly one initial Super Admin using hidden, confirmed password input."""
    try:
        url = get_database_url()
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    try:
        import getpass

        username = input("Super Admin display name: ").strip()
        login_id = input("Super Admin login ID: ").strip().casefold()
        password = getpass.getpass("Initial password (not echoed): ")
        confirmation = getpass.getpass("Confirm initial password: ")
    except (EOFError, KeyboardInterrupt):
        print("Bootstrap cancelled.", file=sys.stderr)
        return 2
    if not username or not login_id or len(password) < 15:
        print("Display name and login ID are required; password must be at least 15 characters.", file=sys.stderr)
        return 2
    if password != confirmation:
        print("Password confirmation did not match.", file=sys.stderr)
        return 2

    engine = None
    try:
        engine = create_engine(url, pool_pre_ping=True)
        with engine.connect() as connection:
            verify_database_target(connection)
        with Session(engine) as db:
            if db.get(SystemState, "bootstrap.super_admin_id") is not None or db.scalar(
                select(UserAccount.id).where(UserAccount.user_role == "SUPER_ADMIN")
            ) is not None:
                print("Super Admin bootstrap has already been completed.", file=sys.stderr)
                return 2
            now = utc_now()
            account = UserAccount(
                username=username,
                login_id=login_id,
                user_role="SUPER_ADMIN",
                password_hash=hash_password(password),
                is_active=1,
                datecreated=now,
                datetimepc=now,
            )
            db.add(account)
            db.flush()
            db.add(SystemState(key="bootstrap.super_admin_id", value=str(account.id), updated_at=now))
            db.add(
                AuditEvent(
                    actor_user_id=account.id,
                    subject_owner_id=account.id,
                    action="account.super_admin_bootstrapped",
                    entity_type="user_account",
                    entity_id=account.id,
                )
            )
            db.commit()
            account_id = str(account.id)
    except IntegrityError:
        print("Super Admin bootstrap lost a concurrent or uniqueness race; no account was created.", file=sys.stderr)
        return 2
    except SQLAlchemyError:
        print("Super Admin bootstrap failed; database details and credentials were not emitted.", file=sys.stderr)
        return 2
    finally:
        if engine is not None:
            engine.dispose()
    print(json.dumps({"created": True, "user_id": account_id, "login_id": login_id}))
    return 0


def run_reset_super_admin_password() -> int:
    """Reset an existing Super Admin password through an audited operator action."""
    try:
        url = get_database_url()
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    try:
        import getpass

        login_id = input("Super Admin login ID: ").strip().casefold()
        confirmation = input(f"Type RESET to reset the password for {login_id}: ").strip()
        if not login_id:
            print("Super Admin login ID is required.", file=sys.stderr)
            return 2
        if confirmation != "RESET":
            print("Password reset was not confirmed.", file=sys.stderr)
            return 2
        password = getpass.getpass("New password (not echoed): ")
        password_confirmation = getpass.getpass("Confirm new password: ")
    except (EOFError, KeyboardInterrupt):
        print("Password reset cancelled.", file=sys.stderr)
        return 2
    if len(password) < 15:
        print("Password must be at least 15 characters.", file=sys.stderr)
        return 2
    if password != password_confirmation:
        print("Password confirmation did not match.", file=sys.stderr)
        return 2

    engine = None
    try:
        engine = create_engine(url, pool_pre_ping=True)
        with engine.connect() as connection:
            verify_database_target(connection)
        with Session(engine) as db:
            account = db.scalar(
                select(UserAccount)
                .where(
                    UserAccount.login_id == login_id,
                    UserAccount.user_role == "SUPER_ADMIN",
                )
                .with_for_update()
            )
            if account is None:
                print("No Super Admin account matches that login ID.", file=sys.stderr)
                return 2
            if not account.is_active:
                print("The Super Admin account is inactive; password reset refused.", file=sys.stderr)
                return 2
            from app.modules.identity.sessions import lock, revoke
            account, state = lock(db,account.id)
            revoke(db, account, "operator recovery")
            state.changed_at = utc_now()
            state.generation += 1
            from app.modules.identity.sessions import password as validate_password
            from fastapi import HTTPException
            try:
                account.password_hash = validate_password(password,account,state)
            except HTTPException as exc:
                print(exc.detail,file=sys.stderr)
                return 2
            account.datetimepc = utc_now()
            db.add(
                AuditEvent(
                    actor_user_id=None,
                    subject_owner_id=account.id,
                    action="account.super_admin_password_reset",
                    entity_type="user_account",
                    entity_id=account.id,
                    details={"recovery_method": "operator_cli"},
                )
            )
            db.commit()
    except SQLAlchemyError:
        print("Super Admin password reset failed; database details and credentials were not emitted.", file=sys.stderr)
        return 2
    finally:
        if engine is not None:
            engine.dispose()
    print(json.dumps({"reset": True, "login_id": login_id}))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    subparsers = parser.add_subparsers(dest="command", required=True)
    db_parser = subparsers.add_parser("db", help="database operations")
    db_commands = db_parser.add_subparsers(dest="db_command", required=True)
    db_commands.add_parser("doctor", help="read-only database schema inspection")
    migration = db_commands.add_parser("migrate", help="apply pending MISA Revision 13 migrations")
    migration.add_argument("--confirm-main-misa", action="store_true", help="confirm approved writes to the main database")
    adoption_parser = db_commands.add_parser("adopt-existing", help="explicitly adopt a compatible unversioned Revision 13 schema")
    adoption_parser.add_argument("--confirm", required=True, help="must be exactly r13_0001")
    adoption_parser.add_argument("--backup-reference", required=True, help="non-secret audit reference for the completed backup")
    adoption_parser.add_argument("--restore-test-reference", required=True, help="non-secret audit reference for successful restore verification")
    adoption_parser.add_argument("--verified-by", required=True, help="operator identity who verified backup and restore")
    adoption_parser.add_argument("--verified-at", required=True, help="ISO-8601 timestamp with timezone")
    identity_parser = subparsers.add_parser("identity", help="identity administration")
    identity_commands = identity_parser.add_subparsers(dest="identity_command", required=True)
    identity_commands.add_parser("bootstrap-super-admin", help="interactively provision the initial Super Admin")
    identity_commands.add_parser(
        "reset-super-admin-password",
        help="interactively reset an existing Super Admin password",
    )
    research_parser = subparsers.add_parser("research", help="research operations")
    research_commands = research_parser.add_subparsers(dest="research_command", required=True)
    recovery = research_commands.add_parser("recover", help="recover one interrupted research job")
    recovery.add_argument("--job-id", required=True, type=uuid.UUID)
    recovery.add_argument("--confirm-workers-stopped", required=True, action="store_true")
    args = parser.parse_args()
    if args.command == "db" and args.db_command == "doctor":
        return run_db_doctor()
    if args.command == "db" and args.db_command == "migrate":
        return run_db_migrate(confirm_main_misa=args.confirm_main_misa)
    if args.command == "db" and args.db_command == "adopt-existing":
        return run_db_adoption(
            confirmation=args.confirm,
            backup_reference=args.backup_reference,
            restore_test_reference=args.restore_test_reference,
            verified_by=args.verified_by,
            verified_at=args.verified_at,
        )
    if args.command == "identity" and args.identity_command == "bootstrap-super-admin":
        return run_bootstrap_super_admin()
    if args.command == "identity" and args.identity_command == "reset-super-admin-password":
        return run_reset_super_admin_password()
    if args.command == "research" and args.research_command == "recover":
        from app.modules.research.execution import ResearchExecutionError, recover_interrupted_research_job

        try:
            print(recover_interrupted_research_job(args.job_id))
        except ResearchExecutionError as exc:
            print(f"Research recovery failed: {exc}", file=sys.stderr)
            return 2
        except (SQLAlchemyError, RuntimeError, ValueError):
            print("Research recovery failed. Check the runtime database and worker configuration.", file=sys.stderr)
            return 2
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
