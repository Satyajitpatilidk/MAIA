# Database Operations

## PostgreSQL primary deployment

PostgreSQL is the target for new MISA deployments.

The currently verified development connection uses a Windows OpenSSH local forward to the Hostinger cloud PostgreSQL host. Its observed endpoint and pending migration are recorded in [Hostinger PostgreSQL operations](hostinger-postgresql-operations.md). Do not treat `127.0.0.1:15432` as a local database: it forwards to the remote Hostinger server.

Use two database roles:

- Migration role: owns the MISA application schema and runs Alembic
- Runtime role: restricted to the application tables and sequences

Configuration:

```dotenv
DATABASE_TYPE=postgresql
DATABASE_URL=postgresql+psycopg://misa_migrator:password@host:5432/misa
APP_DATABASE_URL=postgresql+psycopg://misa_app:password@host:5432/misa
```

TLS certificate verification is required for non-local deployments. The runtime role must not be a PostgreSQL superuser or hold migration, role, replication or database-schema privileges.

Commands:

```powershell
cd backend
python -m app.cli db doctor
python -m app.cli db migrate --confirm-main-misa
python -m app.cli db doctor
python -m app.cli identity bootstrap-super-admin
```

The doctor must find the active Revision 13 revision and no missing MISA application tables. For existing databases, the guarded migration requires backup and restore-test references from a completed rehearsal. API and worker processes should receive only `APP_DATABASE_URL`.

For backup/recovery, include PostgreSQL data, `STORAGE_LOCAL_DIR` and `RESEARCH_CHECKPOINT_URL`. A native database backup alone does not verify file-backed research state or checkpoint recovery.

## SQLite

SQLite is used by the disposable test suite and for LangGraph checkpoints. Set:

```dotenv
DATABASE_URL=sqlite:///local.db
RESEARCH_CHECKPOINT_URL=research_checkpoints.sqlite3
RESEARCH_CHECKPOINT_BACKEND=sqlite
```

SQLite may be used for local development and tests, but it is not the production PostgreSQL application database.

## SQL Server compatibility

SQL Server support remains in the repository for legacy deployments and compatibility work. It uses ODBC Driver 18 and exact database-name validation.

Primary SQL Server settings use:

```dotenv
DATABASE_TYPE=sqlserver
DB_SERVER=host\instance
DB_DATABASE=MISA
DB_USERNAME=migration-login
DB_PASSWORD=local-secret
APP_DATABASE_URL=mssql+pyodbc://runtime-login:password@host/MISA?driver=ODBC+Driver+18+for+SQL+Server&Encrypt=yes&TrustServerCertificate=no
```

SQL Server live acceptance requires:

- An approved disposable or main target
- Certificate-trusted ODBC Driver 18 configuration
- Separate migration and runtime logins
- A native backup and restore rehearsal before an existing database upgrade
- Explicit migration approval

Do not use a disposable SQL Server database to infer PostgreSQL acceptance.

## Disposable test databases

Live database tests are opt-in and guarded by exact database names and process-local URLs. No test URL is a requirement for the default SQLite suite.

The SQL Server fixture convention is `misa_phase1_test_sqlserver`. Other exact fixture names are documented in the test runner and must remain separate from the main MISA database.

Run the Windows database checks only after the DBA has provisioned and authorized the disposable database:

```powershell
cd backend
.\scripts\test-databases.ps1 -Engine sqlserver
```
