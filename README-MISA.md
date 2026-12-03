# MISA

MISA is a marketing intelligence application built with Angular, FastAPI, SQLAlchemy, and Alembic. Users own their company contexts, competitor research, chat, and reports. Super Admin provisions accounts and grants scoped access.

## Run on Windows

Use Microsoft SQL Server with ODBC Driver 18. The application database is `MISA`. Create it through SSMS or your DBA?s provisioning process. Use the `DB_*` settings for database operations and a separate restricted `APP_DATABASE_URL` login for API and worker traffic. Keep real credentials in local configuration and leave the committed template blank.

Certificate validation is enabled by default. Use a trusted SQL Server certificate and its matching name, or configure `SQLSERVER_HOST_NAME_IN_CERTIFICATE` for the expected name when connecting by IP. The development-only bypass is opt-in and is rejected for disposable integration tests. See the [SQL Server operations guide](docs/local-phase1-databases.md).

From `backend`, inspect the configured application database and run isolated tests.

```powershell
.env\Scripts\python.exe -m app.cli db doctor
.env\Scripts\python.exe -m pytest -q
```

From `frontend`, build and test the application.

```powershell
npm.cmd ci
npm.cmd run build
npm.cmd test -- --watch=false
```

## Database release status

Active Alembic commands use `alembic_revision13` and `misa_alembic_version`. The current repository head is `r13_0012`. Keep the main database out of test fixtures. An approved main-database upgrade requires a verified backup and a separate restore rehearsal. See the [progress log](docs/PROGRESS.md) for the distinction between historical migrations, local checks, and pending live acceptance.

PostgreSQL is a future project. Current development and validation use native Windows tooling and do not require Docker. The historical prototype revisions remain in `backend/alembic/versions` for recovery reference.
