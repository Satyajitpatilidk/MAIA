# Revision 13 Project Decisions

Revision 13 supersedes older prototype decisions in this repository.

## Confirmed

- Official application name is MISA. New application tables use `misa_`, and Alembic uses `misa_alembic_version`. Generic environment variables such as `DATABASE_URL` remain unchanged.
- Angular frontend; Python/FastAPI modular-monolith backend.
- SQLAlchemy and Alembic; Microsoft SQL Server is the required primary application database. The final application target is the SQL Server database named exactly `MISA` on the configured instance. The owner has confirmed that main MISA stays on SQL Server 2017 Express, instance `SQLEXPRESS01`. `DB_SERVER`, `DB_DATABASE`, `DB_USERNAME`, and `DB_PASSWORD` are the supplied configuration keys. `DB_DATABASE` must resolve to `MISA` (case-insensitive); no other database name is accepted.
- The main MISA database was verified and initialized on SQL Server 2017 Express 14.0.1000.169, instance `SQLEXPRESS01`, through revision `r13_0009`. A separate disposable SQL Server 2025 database reached `r13_0012` and passed a local API workflow; this is supplementary test evidence and does not change the main MISA target or establish SQL Server 2017 compatibility for later revisions.
- The application and database setup/verification code are restricted to MISA. They must not enumerate databases, inspect or query another database, use cross-database or linked-server SQL, or connect to `master`, `model`, `msdb`, `tempdb`, `local.db`, PostgreSQL, or MySQL. On connection, `SELECT DB_NAME()` must return MISA or execution stops. `DATABASE_URL` is not an application fallback. SQLite is allowed only for isolated unit/API tests.
- The main endpoint is configured by the database owner. Use a separate restricted `APP_DATABASE_URL` for API and research-worker traffic. Live tests require approved database names distinct from `MISA`. The main database is read-only for preflight and requires verified backup evidence and explicit approval before migration.
- MISA must be provisioned separately by the owner/DBA. The application must never connect to `master` to create MISA, and must never create, drop, rename, reset, or recreate the MISA database automatically.
- Existing MISA schema is handled by the controlled Revision 13 Alembic chain and `misa_alembic_version`. Pending additive migrations may run through the dedicated migration command; already-current databases are no-op. Migrations use a database-scoped lock and preserve existing data.
- Unexpected or incompatible application-shaped tables must be preserved and migration adoption stopped. Automatic adoption, stamping, rename, drop, or overwrite is prohibited; proceeding requires a separately reviewed, backup-verifiable migration plan.
- SQL Server is the only active application database. PostgreSQL is a future project with its own migration plan. Docker is outside this phase. Optional MySQL checks remain separate.
- LangGraph orchestrates validated, dynamic research plans; Celery executes long-running work; Redis is transient broker/cache/event infrastructure.
- LLM providers are accessed through provider adapters. The configured provider plans and replans; the user decides when research is satisfactory.
- Each SaaS User owns private records. There are no organizations, invitations, shared workspaces or collaborative editing.
- Super Admin provisions accounts. Public self-registration is out of scope. Roles are Super Admin, Admin and User.
- Company Context is a website module; users can maintain multiple contexts, and SaaS Users cannot delete them.
- Persistent files are stored on local disk in an owner-scoped path. Retained files do not expire automatically.
- API keys, database credentials and signing/encryption secrets are supplied by the project owner later. Templates contain blank secret values.
- SQL Server connections use ODBC Driver 18, encryption, and certificate validation by default. A development-only certificate-trust override is an explicit opt-in and is not accepted by disposable live-test URL guards.
- The project owner will configure SQL Server credentials and disposable-test URLs locally when live verification is ready. Credentials must never be added to documentation, `.env.example`, Git, or logs. The actual `.env` is not to be modified by documentation or audit work.

## Decisions still open in the specification

- Whether Admin may edit or delete customer-owned content. Cross-user access alone does not grant write/delete authority.
- Numeric provider/planner budgets and source freshness thresholds.
- External API permissions and capabilities depend on owner-supplied credentials, app review and account authorization.

## MISA schema naming safety

- The current unreleased Revision 13 migrations retain their revision IDs and create only the MISA-prefixed schema.
- The local legacy prototype database was inspected read-only and contained no Revision 13 application tables or Revision 13 version table. The historical SQL Server 2017 migration is recorded in PROGRESS.md. The current main endpoint still needs certificate-validated inspection.
- Do not apply migrations to an existing database if application-shaped tables from an earlier namespace are detected. Stop, preserve all data, and prepare a reviewed migration plan covering table/constraint/index renames, dependencies, and migration history. No automatic rename or drop is permitted.

## Prototype compatibility note

The active backend excludes organization and workspace APIs, models, and tests. Historical prototype Alembic revisions remain for recovery reference. Existing legacy data and migration history are preserved.

## Phase 8 implementation boundary

- Administration and integration records are additive and use MISA-prefixed tables.
- Super Admin is the only role allowed to provision accounts or mutate account identity, status and password fields.
- Admin account monitoring is granted through effective permissions and remains backend-authorized.
- Cross-user private records require an explicit active scoped access grant.
- Provider and integration credentials are write-only. Writes require a valid encryption key. No secret value is returned by the API or Angular.
- Provider and integration test results distinguish simulated, unavailable and live outcomes. The implementation does not claim live success without a tested live adapter and owner-supplied credential.
- Instagram is one Super Admin-managed, application-wide Facebook Login connection for a linked Business or Creator account. MISA reads profile, recent media and account insights only; it does not publish or modify Instagram content.
- Agent timeout/retry settings are versioned. New research tasks retain execution snapshots; existing running tasks are not silently reconfigured.
- SQLite is the disposable Phase 8 test boundary. SQL Server and live provider integration remain separately pending.
