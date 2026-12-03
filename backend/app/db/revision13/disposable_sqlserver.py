"""Explicit test destinations, kept separate from the MISA application connection."""

import os
from types import MappingProxyType

from sqlalchemy import event, text
from sqlalchemy.engine import Connection, Engine, URL, make_url
from sqlalchemy.exc import ArgumentError


TEST_DATABASES = MappingProxyType({
    "TEST_SQLSERVER_URL": "misa_phase1_test_sqlserver",
    "TEST_SQLSERVER_ADOPTION_URL": "misa_phase1_adoption_test_sqlserver",
    "TEST_SQLSERVER_INCOMPATIBLE_URL": "misa_phase1_incompatible_test_sqlserver",
})
_LOOPBACK = {"localhost", "127.0.0.1", "::1"}


def disposable_sqlserver_url(variable: str, value: str | URL) -> URL:
    """Validate the destination before opening any connection."""
    try:
        url = make_url(value)
    except (ArgumentError, ValueError, TypeError):
        raise ValueError("Invalid disposable SQL Server URL") from None
    if variable not in TEST_DATABASES or url.database != TEST_DATABASES[variable]:
        raise ValueError("SQL Server tests require the exact disposable database name")
    if url.drivername != "mssql+pyodbc" or not url.host:
        raise ValueError("Disposable SQL Server URLs require a server and the pyodbc dialect")
    host = url.host.casefold()
    authority = f"[{host}]" if ":" in host else host
    endpoint = f"{authority}:{url.port}" if url.port is not None else authority
    loopback_host, _, instance = host.partition("\\")
    if loopback_host not in _LOOPBACK or ("\\" in host and not instance):
        if endpoint != os.environ.get("TEST_SQLSERVER_LAN_ENDPOINT", "").strip().casefold():
            raise ValueError("Disposable SQL Server must use loopback or the exact approved LAN endpoint")
    query = url.query
    allowed = {"driver", "Encrypt", "TrustServerCertificate", "Trusted_Connection", "HostNameInCertificate"}
    if set(query) - allowed or any(not isinstance(entry, str) for entry in query.values()):
        raise ValueError("Disposable SQL Server URL contains an unsupported connection option")
    if query.get("driver") != "ODBC Driver 18 for SQL Server":
        raise ValueError("Disposable SQL Server requires ODBC Driver 18")
    if query.get("Encrypt", "").casefold() != "yes":
        raise ValueError("Disposable SQL Server must enable encryption")
    if query.get("TrustServerCertificate", "").casefold() != "no":
        raise ValueError("Disposable SQL Server must validate the SQL Server certificate")
    if query.get("Trusted_Connection", "no").casefold() not in {"yes", "no"}:
        raise ValueError("Disposable SQL Server has an invalid Windows authentication option")
    if (url.username or "").casefold() == "sa":
        raise ValueError("Disposable SQL Server tests require a restricted test login")
    return url


def verify_disposable_sqlserver_connection(connection: Connection, variable: str) -> None:
    disposable_sqlserver_url(variable, connection.engine.url)
    database, sysadmin = connection.execute(
        text("SELECT DB_NAME(), IS_SRVROLEMEMBER('sysadmin')")
    ).one()
    if database != TEST_DATABASES[variable] or sysadmin != 0:
        raise RuntimeError("SQL Server test connection did not resolve to the authorized database and role")


def guard_disposable_sqlserver_engine(engine: Engine, variable: str) -> None:
    """Check the actual database and login before every test connection is used."""
    disposable_sqlserver_url(variable, engine.url)

    @event.listens_for(engine, "engine_connect")
    def verify_target(connection):
        try:
            verify_disposable_sqlserver_connection(connection, variable)
        finally:
            connection.rollback()
