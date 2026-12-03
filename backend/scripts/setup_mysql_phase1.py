"""Safely provision local, disposable MySQL databases and run their live tests.

No credentials are written to disk. Run with --inspect-only to check Windows
service/client/server handshake without prompting for an administrator login.
"""
from __future__ import annotations

import argparse
import getpass
import os
import secrets
import shutil
import socket
import struct
import subprocess
import sys
from pathlib import Path
from importlib.metadata import version as package_version

import pymysql
from sqlalchemy import URL, create_engine, inspect, text

HOST = "127.0.0.1"
DBS = {
    "TEST_MYSQL_URL": "misa_phase1_test_mysql",
    "TEST_MYSQL_ADOPTION_URL": "misa_phase1_adoption_test_mysql",
    "TEST_MYSQL_INCOMPATIBLE_URL": "misa_phase1_incompatible_test_mysql",
}
PRIVILEGES = (
    "SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, DROP, INDEX, REFERENCES, "
    "CREATE TEMPORARY TABLES, LOCK TABLES"
)


def service_status() -> str:
    result = subprocess.run(
        ["powershell", "-NoProfile", "-Command", "(Get-Service -Name MySQL80 -ErrorAction Stop).Status"],
        text=True, capture_output=True, check=False,
    )
    if result.returncode:
        raise RuntimeError("MySQL80 Windows service was not found")
    status = result.stdout.strip()
    if status != "Running":
        raise RuntimeError(f"MySQL80 service status is {status}; start the service before setup")
    return status


def server_version_handshake() -> str:
    with socket.create_connection((HOST, 3306), timeout=3) as sock:
        header = sock.recv(4)
        if len(header) != 4:
            raise RuntimeError("Incomplete MySQL server handshake")
        packet_length = struct.unpack("<I", header[:3] + b"\x00")[0]
        payload = b""
        while len(payload) < packet_length:
            part = sock.recv(packet_length - len(payload))
            if not part:
                raise RuntimeError("MySQL closed during handshake")
            payload += part
    return payload[1:payload.index(b"\x00", 1)].decode("ascii", "replace")


def _sql_ident(value: str) -> str:
    return "`" + value.replace("`", "``") + "`"


def _connect(user: str, password: str) -> pymysql.Connection:
    return pymysql.connect(host=HOST, port=3306, user=user, password=password,
                           connect_timeout=5, autocommit=True, charset="utf8mb4")


def _db_url(user: str, password: str, database: str) -> str:
    return URL.create("mysql+pymysql", username=user, password=password,
                      host=HOST, port=3306, database=database).render_as_string(hide_password=False)


def _database_report(url: str) -> tuple[list[str], int]:
    engine = create_engine(url, pool_pre_ping=True)
    try:
        inspector = inspect(engine)
        tables = inspector.get_table_names()
        rows = 0
        if tables:
            with engine.connect() as connection:
                for table in tables:
                    # Quote names via dialect preparer; names come from the live catalog.
                    quoted = engine.dialect.identifier_preparer.quote(table)
                    try:
                        rows += int(connection.scalar(text(f"SELECT COUNT(*) FROM {quoted}")) or 0)
                    except Exception:
                        rows = -1
                        break
        return tables, rows
    finally:
        engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inspect-only", action="store_true", help="check service and server without credentials")
    args = parser.parse_args()
    try:
        status = service_status()
        version = server_version_handshake()
        print(f"MySQL80 service: {status}; server handshake version: {version}")
        client = shutil.which("mysql")
        common_client = Path(r"C:\Program Files\MySQL\MySQL Server 8.0\bin\mysql.exe")
        if not client and common_client.exists():
            client = str(common_client)
        if client:
            client_result = subprocess.run([client, "--version"], text=True, capture_output=True, check=False)
            print(f"MySQL client: {client_result.stdout.strip() or client_result.stderr.strip()}")
        else:
            print("MySQL client executable: not found on PATH or standard MySQL 8 install path")
        print(f"PyMySQL driver package: {package_version('PyMySQL')}")
        if args.inspect_only:
            return 0

        admin_user = input("MySQL administrator username: ").strip()
        if not admin_user:
            raise RuntimeError("Administrator username cannot be blank")
        admin_password = getpass.getpass("MySQL administrator password (input hidden): ")
        if not admin_password:
            raise RuntimeError("Administrator password cannot be blank")
        admin = _connect(admin_user, admin_password)
        try:
            with admin.cursor() as cursor:
                cursor.execute("SELECT VERSION()")
                print(f"Authenticated MySQL server version: {cursor.fetchone()[0]}")

            # Inspect first. Existing tables/data are retained and explicitly reported.
            for database in DBS.values():
                admin.select_db("mysql")
                with admin.cursor() as cursor:
                    cursor.execute("SELECT SCHEMA_NAME FROM INFORMATION_SCHEMA.SCHEMATA WHERE SCHEMA_NAME=%s", (database,))
                    exists = cursor.fetchone() is not None
                    if not exists:
                        cursor.execute(f"CREATE DATABASE {_sql_ident(database)} CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci")
                        print(f"Created empty disposable database {database}.")
                    else:
                        print(f"Found existing database {database}; it will not be reset.")

            test_user = "misa_p1_" + secrets.token_hex(5)
            test_password = secrets.token_urlsafe(32)
            with admin.cursor() as cursor:
                # PyMySQL binds and escapes values. The generated account name is also a fixed safe identifier.
                cursor.execute("CREATE USER %s@%s IDENTIFIED BY %s", (test_user, HOST, test_password))
                for database in DBS.values():
                    cursor.execute(
                        f"GRANT {PRIVILEGES} ON {_sql_ident(database)}.* TO %s@%s",
                        (test_user, HOST),
                    )
                cursor.execute("SHOW GRANTS FOR %s@%s", (test_user, HOST))
                grants = [row[0] for row in cursor.fetchall()]
            print("Created a fresh, random per-run test account with privileges limited to the three misa_phase1_test_* databases.")

            # Prove authentication and reject a system/unrelated database read.
            test_conn = _connect(test_user, test_password)
            try:
                with test_conn.cursor() as cursor:
                    cursor.execute("SELECT VERSION()")
                    print(f"Restricted test account connected; server version: {cursor.fetchone()[0]}")
                    cursor.execute("SHOW GRANTS")
                    account_grants = [row[0] for row in cursor.fetchall()]
                    if any("ON *.*" in grant and "USAGE" not in grant.upper() for grant in account_grants):
                        raise RuntimeError("Test account unexpectedly has global privileges")
                    for database in DBS.values():
                        if not any(f"ON `{database}`.*" in grant for grant in account_grants):
                            raise RuntimeError(f"Test account is missing its scoped grant on {database}")
                    scoped = [grant for grant in account_grants if " ON " in grant and " ON *.* " not in grant]
                    if len(scoped) != len(DBS):
                        raise RuntimeError("Test account has an unexpected database grant")
                    try:
                        cursor.execute("SELECT User FROM mysql.user LIMIT 1")
                    except pymysql.err.OperationalError:
                        print("Unrelated system-schema access refused as expected.")
                    else:
                        raise RuntimeError("Test account unexpectedly read mysql.user")
            finally:
                test_conn.close()

            # Never run the fixtures against an existing populated database.
            for env_name, database in DBS.items():
                url = _db_url(test_user, test_password, database)
                tables, row_count = _database_report(url)
                if tables:
                    print(f"{database}: existing tables={tables}, counted rows={row_count}; left untouched; tests not run against this populated/auxiliary target.")
                    raise RuntimeError("A disposable target already contains tables; inspect it and provision a new empty target set before running tests.")

            env = os.environ.copy()
            for env_name, database in DBS.items():
                env[env_name] = _db_url(test_user, test_password, database)
            env.pop("DATABASE_URL", None)
            test_dir = Path(__file__).resolve().parents[1]
            result = subprocess.run(
                [sys.executable, "-m", "pytest", "-vv", "tests/test_revision13_migrations.py",
                 "tests/test_revision13_migration_lock.py", "-k", "mysql"],
                cwd=test_dir, env=env, check=False,
            )
            return result.returncode
        finally:
            admin.close()
            # Do not retain credentials in Python variables longer than process execution.
            admin_password = ""
    except Exception as exc:
        print(f"MySQL Phase 1 setup stopped safely: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
