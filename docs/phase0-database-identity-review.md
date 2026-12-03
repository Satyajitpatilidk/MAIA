# Phase 0 Baseline and Database Identity Review

Historical review. For current SQL Server setup, backup, and integration commands, use [SQL Server operations on Windows](local-phase1-databases.md).

**Review date:** 30 November 2026  
**Specification baseline:** Revision 13  
**Scope:** Existing backend tests, SQLAlchemy models, Alembic revisions, and identity/ownership design. No database migrations were applied.

## 1. Baseline test results

Pytest configuration is implicit in `backend/tests/conftest.py`; there is no `pytest.ini`, `pyproject.toml`, or `setup.cfg` test configuration. The default suite uses in-memory SQLite and overrides FastAPI's database dependency. Three tests are marked to skip unless `TEST_DATABASE_URL` is set to PostgreSQL. The PostgreSQL fixture runs Alembic downgrade/upgrade and truncates tables, so it must only ever be pointed at a disposable test database.

| Run | Result |
|---|---|
| `python -m pytest --collect-only -vv` | 23 tests collected in 0.04 seconds |
| `python -m pytest -vv -s tests/test_auth.py --durations=10` | 8 passed in 0.91 seconds |
| `python -m pytest -vv -s tests/test_phase2.py --durations=10` | 12 passed in 36.53 seconds |
| Full suite after the fix | 20 passed, 3 skipped, 0 failed in 3.11 seconds |
| Full suite after the first Phase 1 DB-config slice | 26 passed, 3 skipped, 0 failed in 3.19 seconds; 29 collected |

The three skipped cases are `test_no_tenant_means_no_rows`, `test_each_tenant_sees_only_its_own_rows`, and `test_cannot_write_or_modify_another_tenants_rows`; they require a real PostgreSQL test database. Zero tests remain unverified in the default SQLite run. PostgreSQL-only behavior remains unverified. These results describe the legacy prototype tests, not Revision 13 acceptance.

### Root cause and correction

The slow path was in `app/modules/research/events.py`: after persisting every durable event, it attempted Redis publish at the default localhost URL. When Redis was not running, connection attempts timed out and were logged. No single test was stuck; event-producing cases accumulated the delay. The observed slow cases included `test_members_need_workspace_access_but_admins_see_all`, `test_workspace_visibility_private_vs_organization`, `test_viewer_cannot_write_editor_can`, `test_org_b_cannot_touch_org_a_records`, both stale-edit conflict tests, `test_revisions_and_restore_creates_new_revision`, `test_child_must_belong_to_same_workspace`, and `test_events_are_persisted_for_changes`. The Phase 2 test file took 36.53 seconds, with each publish adding roughly two seconds. The database was the fast in-memory SQLite fixture; no external LLM/API, async worker, or teardown/cleanup path caused the stall. The previous quiet run gave little progress visibility and was interrupted before its final summary.

Redis publishing is now skipped when `REDIS_URL` is explicitly blank, and the test bootstrap sets it blank. Durable database writes and the existing persisted-event assertions remain unchanged. Redis delivery itself was not tested in this run.

One Starlette deprecation warning remains: the installed `starlette.testclient` currently uses `httpx` through a deprecated integration path.

## 2. Existing schema inventory

### Current ORM model groups

- `models.py`: `organizations`, `users`, `organization_members`, `invitations`.
- `models_data.py`: `workspaces`, `workspace_members`, `companies`, `company_products`, `competitors`, `competitor_profiles`, `social_accounts`, `social_posts`, `post_analyses`.
- `models_jobs.py`: `research_jobs`, `agent_runs`, `job_events`, `workflow_checkpoints`, `research_results`, `workspace_events`.
- `models_audit.py`: `entity_versions`, `audit_logs`.
- `models_docs.py`: `collaborative_documents`, `document_updates`, `document_snapshots`.
- `models_media.py`: `uploaded_files`, `company_documents`, `media_assets`, `generated_files`.

Together the current migration chain creates 28 tables. It reflects the old organization/workspace product, including collaborative document tables that Revision 13 removes.

### Database-specific implementation

`0003_row_level_security.py` is PostgreSQL-only. It uses `ALTER TABLE ... ENABLE/FORCE ROW LEVEL SECURITY`, `CREATE POLICY`, `current_setting('app.current_org')`, and a PostgreSQL UUID cast. MySQL has no equivalent built-in row-level security policy. `app/db/session.py` also uses PostgreSQL `set_config` to install the tenant setting. `create_app_role.sql` contains PostgreSQL role, schema grant, and default-privilege statements.

`0001` and `0002` have no explicit PostgreSQL DDL blocks, but their portable appearance does not make this chain portable as-is. The revisions contain server defaults and generated SQL that need compilation and execution tests on each supported engine; the current environment initially had no MySQL DBAPI driver and no MySQL migration test. The legacy PostgreSQL app-role script has been changed to take the password through psql's hidden interactive prompt rather than keeping a placeholder in source; the script remains legacy-only and should not be run against customer databases.

## 3. PostgreSQL and MySQL compatibility matrix

The matrix records source-level compatibility only. No PostgreSQL or MySQL database was contacted during this review.

| Feature | PostgreSQL | MySQL target | Finding / required treatment |
|---|---|---|---|
| UUID keys (`sa.Uuid`) | Native UUID type | SQLAlchemy emulates UUID using a character representation | Keep SQLAlchemy generic UUID type; test round-trip, FK compatibility, and indexes on both engines. |
| JSON columns | Native JSON; JSONB available but not used | Native JSON on supported MySQL versions | Keep generic SQLAlchemy JSON; no JSONB/operators in shared model/query code. Pin and test a supported MySQL 8 release. |
| Timezone timestamps | `TIMESTAMP WITH TIME ZONE` semantics supported | `DATETIME` does not retain timezone offset | Persist UTC; normalize aware inputs/outputs in application code and test round trips. |
| Boolean fields/defaults | Native boolean semantics | Boolean maps to a small integer; TRUE/FALSE are aliases | Use SQLAlchemy Boolean with tested portable defaults; avoid dialect-specific boolean SQL. |
| `now()` defaults | Supported | Supported as `CURRENT_TIMESTAMP`/`NOW()` | Prefer SQLAlchemy `func.now()` or portable server defaults; compile and execute both dialects. |
| Check constraints | Supported | Enforced in supported MySQL 8 releases; older versions may parse/ignore | Declare MySQL 8 baseline and assert enforcement with integration tests. |
| Foreign keys/cascades | Supported | Supported with InnoDB | Require InnoDB and verify all FKs; make deletion policy explicit (user data must not cascade on account status changes). |
| Autoincrement BigInteger IDs | Supported | Supported | Current SQLite-only `BigInteger.with_variant(Integer)` is test-specific; validate target integer PK behavior and migrations. |
| RLS | Supported and currently used | No equivalent | Remove RLS as a portability/security dependency. Enforce ownership in every API/service query; keep optional PostgreSQL RLS only if it can be safely owner-scoped and separately tested. |
| Alembic version table | Default unprefixed `alembic_version` | Same default concept | Revision 13 namespace policy needs a configurable app prefix/version table name and preflight checks before migration. |
| Partial indexes / generated columns / extensions | Not found in the existing first two revisions | Engine/version dependent | Avoid adding these to shared schema absent a reviewed cross-engine strategy. |

### Portable SQLAlchemy and Alembic approach

1. Use generic SQLAlchemy types (`Uuid`, `JSON`, `Boolean`, `DateTime`) and portable FK/check/index definitions. Keep business query code on SQLAlchemy expressions, not raw dialect-specific SQL.
2. Standardize persisted timestamps to UTC. Add a small application-level type/validation policy because MySQL `DATETIME` does not preserve timezone metadata.
3. Use a table prefix (`misa_` by default) for shared databases, or an explicitly configured empty prefix only for a dedicated database/schema. Apply the same naming policy to the Alembic version table. Never take ownership of arbitrary unprefixed tables by name alone.
4. Build one Alembic revision chain and execute it in CI against disposable PostgreSQL and MySQL 8/InnoDB databases. Dialect-conditional DDL must be explicit, narrowly scoped, and tested; unsupported behavior must fail before changing schema.
5. `alembic upgrade` must run once as a release operation after a read-only doctor/preflight and verified backup. Application startup only performs read-only schema readiness checks.
6. Do not use `Base.metadata.create_all()` in production. It remains acceptable only for isolated SQLite unit-test fixtures.

### Safe adoption and migration procedure

- **Doctor first:** connect read-only; report engine/version, namespace, table/column/index/FK inventory, migration version, and drift. Redact credentials. Doctor never creates, alters, adopts, drops, or stamps.
- **Fresh install:** require an empty application namespace; apply reviewed Alembic revisions; verify expected objects and current revision.
- **Versioned existing app schema:** compare exact expected structure and supported current revision; require backup and deployment lock; apply only reviewed additive/altering migrations; verify data counts/invariants afterward.
- **Unversioned legacy schema:** produce a compatibility report and require explicit operator approval after backup. Adoption is a separate command that validates every owned table/column/constraint before stamping a reviewed baseline; never auto-stamp.
- **Incompatible schema:** stop with a sanitized mismatch report and provide a separately reviewed data migration plan. Do not drop, truncate, rename, or overwrite records to force compatibility.
- **Unrelated tables:** leave them outside the application namespace and untouched. The application queries and migration chain must only target its configured namespace.

No database connection, migration, adoption, or data modification was performed for this review.

## 4. Ownership and identity target

The existing `Organization -> OrganizationMember -> Workspace -> WorkspaceMember` tenancy tree must not be renamed into user ownership. It encodes multiple memberships, organization-wide visibility and invitations, all of which conflict with Revision 13. New models should directly reference the authenticated user and optional Company Context. The acting owner is always derived from the session; a request-supplied owner ID is rejected or ignored.

```mermaid
erDiagram
    USER_ACCOUNT ||--o{ ACCOUNT_STATUS_HISTORY : has
    USER_ACCOUNT ||--o{ FEATURE_PERMISSION : administers
    USER_ACCOUNT ||--o{ USER_PREFERENCE : owns
    USER_ACCOUNT ||--o{ COMPANY_CONTEXT : owns
    COMPANY_CONTEXT ||--o{ COMPANY_PRODUCT : contains
    COMPANY_CONTEXT ||--o{ COMPANY_SOURCE : references
    COMPANY_CONTEXT ||--o{ COMPANY_CONTEXT_REVISION : versions
    USER_ACCOUNT ||--o{ COMPETITOR : owns
    COMPETITOR ||--o{ COMPETITOR_EVIDENCE : supported_by
    COMPETITOR ||--o{ SOCIAL_ACCOUNT : has
    SOCIAL_ACCOUNT ||--o{ SOCIAL_POST : publishes
    USER_ACCOUNT ||--o{ RESEARCH_JOB : owns
    COMPANY_CONTEXT o|--o{ RESEARCH_JOB : optional_fixed_context
    RESEARCH_JOB ||--o{ RESEARCH_ITERATION : contains
    RESEARCH_ITERATION ||--o{ AGENT_RUN : records
    AGENT_RUN ||--o{ RESEARCH_FINDING : produces
    RESEARCH_FINDING ||--o{ FINDING_EVIDENCE : cites
    USER_ACCOUNT ||--o{ CHAT_CONVERSATION : owns
    COMPANY_CONTEXT o|--o{ CHAT_CONVERSATION : fixed_optional_context
    USER_ACCOUNT ||--o{ FILE_ASSET : owns
    COMPANY_CONTEXT o|--o{ FILE_ASSET : optional_context
    RESEARCH_JOB o|--o{ FILE_ASSET : optional_job
    USER_ACCOUNT ||--o{ REPORT : owns
    RESEARCH_JOB o|--o{ REPORT : derived_from
    USER_ACCOUNT ||--o{ AUDIT_EVENT : acts
```

### Relationship and authorization rules

- `user_accounts` stores unique login ID, display username, `SUPER_ADMIN`/`ADMIN`/`USER` role, password hash, active flag, and `datecreated`/`datedisabled`/`datetimepc` timestamps. Public signup is absent. Super Admin provisions and resets Admin/User accounts.
- `account_status_history` stores every status transition, actor, time and optional reason. Reactivation changes the active flag but preserves the latest `datedisabled` timestamp.
- `feature_permissions` stores Super Admin-controlled user-facing capabilities. It cannot override owner isolation or source/provider restrictions. Authorization is checked in the backend on every request.
- `company_contexts` belongs to exactly one user. Its products, sources, and revisions reference that parent. SaaS User delete is not exposed; edits create revisions and Reader suggestions require explicit approval.
- Competitors, discoveries, evidence, social accounts, analyses and ordinary customer records carry `owner_user_id` directly or point only to a parent that is itself owner-scoped. Research jobs store `owner_user_id`, nullable `company_context_id`, and a fixed context snapshot/reference for the job lifecycle.
- Research iterations/runs/findings and reports are children of an owner-scoped research job. The service verifies job and context ownership before reading or writing children.
- `file_assets` stores owner, metadata, generated storage key, and optional context/job relationship. Bytes remain on the persistent local filesystem; clients never submit filesystem paths.
- `chat_conversations` stores owner and an optional fixed Company Context; changing the UI's selected context does not retarget an existing conversation.
- Admin/Super Admin cross-user access is explicit role policy and audited. Admin content write/delete remains unresolved in the product spec; until decided, grant read/operational access only where specified.
- Account disablement blocks login and every protected API request. Avoid cascade deletion from a user's status change; account termination preserves their records.

## 5. Existing migration risks

1. `0001` creates organizations, invitations, and organization membership; `0002` creates workspaces, workspace membership, collaborative document tables, and organization-keyed domain tables. Their shape is not the Revision 13 schema.
2. `0003` cannot run on MySQL because its entire upgrade/downgrade uses PostgreSQL RLS syntax and settings.
3. Existing downgrade functions drop every table created by their revisions. Running `alembic downgrade base` (as the PostgreSQL test fixture does) is destructive to those application tables. Never use that fixture against a customer or shared database.
4. The SQLite `local.db` file exists in the repository workspace, and the root `.env` exists, but neither was opened or changed in this review. Their schema/data/configuration remain unknown.
5. PyMySQL **1.2.4** is pinned in `requirements.txt` and `requirements.lock`. The local MySQL80 service is running **8.0.46**, but no authenticated test account/URL is available. PostgreSQL is not installed; Docker Desktop is unavailable.
6. The baseline tests assert prototype behaviors that Revision 13 removes (signup, invitations, workspaces, org membership). Preserve them as legacy regression evidence until revised acceptance tests are added; do not treat them as the new product contract.
7. `create_app_role.sql` is a legacy PostgreSQL/RLS helper and is now interactive for password entry. Do not run it against customer databases; Revision 13 security will be enforced through application ownership policy and deployment-specific controls.

## 6. Phase 1 implementation and verification status

The Revision 13 slice lives alongside the prototype without rewriting it. `Revision13Base` has 17 `misa_` tables, a dedicated Alembic environment/version table, and UTC-normalizing timestamps. The first migration creates the identity/ownership baseline; the second adds the one-time bootstrap system-state key. Both revisions refuse downgrade to avoid destructive table removal. Fresh SQLite migration and adoption tests verify preservation of unrelated rows and compatible application records. The adoption validator compares the baseline schema before stamping and refuses incompatible schemas.

The read-only DB doctor reports connectivity, engine/version, tables, columns, PKs, indexes, FKs, unique/check constraints, legacy conflicts, unrelated tables, missing expected tables and detected migration revisions. `python -m app.cli db adopt-existing` requires exact confirmation, backup and restore-test reference IDs, verifier identity, and a timezone-aware verification timestamp. It validates schema, records those fields in the application audit table, then stamps and upgrades. Existing-schema Alembic upgrades require the same gate through `MISA_BACKUP_REFERENCE`, `MISA_RESTORE_TEST_REFERENCE`, `MISA_BACKUP_VERIFIED_BY` and `MISA_BACKUP_VERIFIED_AT`. Fresh empty databases do not require a customer backup. Neither command was run against the repository's existing local database or a customer database.

Identity includes Super Admin bootstrap, Super Admin-only account provisioning/password reset, login, role dependencies, Super Admin-managed Admin/User feature permissions, status lifecycle/history, explicit scoped and expiring Admin/Super Admin grants, owner checks and audit events. Public signup and legacy organization/workspace routes are disabled by default. SQLite API tests cover provisioning, lifecycle, expiry, privacy, feature permissions, grants and revocation.

Current complete suite: **68 collected; 51 passed, 0 failed, 17 skipped** in 7.82 seconds. The 17 skips comprise 7 live MySQL cases, 7 live PostgreSQL cases (fresh migration, adoption/mismatch, type/constraint/transaction, lock, ownership/grant and account-authentication coverage) and 3 legacy PostgreSQL RLS tests. The focused DB safety suite was **31 collected; 17 passed, 0 failed, 14 skipped** in 2.76 seconds. No live DB test executed.

| Engine suite | Collected live cases | Passed | Failed | Skipped | Connection/version/revision | Unverified behavior |
|---|---:|---:|---:|---:|---|---|
| MySQL | 7 | 0 | 0 | 7 | MySQL80 Running; TCP 3306 responds; unauthenticated handshake reports **8.0.46**; no schema inspected; revision N/A | All live migrations, schema inspection, types/constraints, adoption/mismatch, locking, ownership, account auth and preservation |
| PostgreSQL | 7 | 0 | 0 | 7 | Not installed/found; no service or tools; TCP 5432 closed; version/revision N/A | All live PostgreSQL behavior |
| Legacy RLS | 3 | 0 | 0 | 3 | No separately gated legacy URL; revision N/A | Legacy prototype database policies only; these tests are not evidence for Revision 13 ownership |

PyMySQL **1.2.4** and MySQL client **8.0.46** are installed. psycopg2-binary **2.9.13** is installed, but PostgreSQL server/client utilities are not. The local MySQL admin connection was attempted only with empty/default saved client credentials and failed; no user database was queried or changed. There is no TEST_POSTGRES_URL, TEST_MYSQL_URL, or isolated adoption URL configured. The application .env was not read or used. Docker Desktop is unavailable. The pytest stall root cause remains optional Redis publishing timeout; the isolated setup disables the optional publish but continues asserting durable event persistence.

| Compatibility concern | PostgreSQL | MySQL |
|---|---|---|
| UUID / foreign keys | Generic SQLAlchemy `Uuid`; offline SQL compiles; live PK/FK behavior unverified. | SQLAlchemy-emulated UUID; offline SQL compiles; live behavior unverified. Use MySQL 8/InnoDB. |
| JSON | Generic JSON, not JSONB; live round-trip unverified. | Generic JSON; supported server-version behavior unverified. |
| Boolean/check constraints | Portable SQLAlchemy Boolean/checks; compile only verified. | Boolean maps to integer; checks require modern supported MySQL; compile only verified. |
| UTC timestamps | Normalized through `UTCDateTime`; actual driver round-trip unverified. | Stored timezone-naive and normalized as UTC; driver round-trip unverified. |
| RLS | Prototype RLS uses PostgreSQL-specific syntax/settings; legacy only, not needed by Revision 13. | No equivalent RLS; application ownership checks are required. |
| Migrations | Separate chain compiles offline; live migration/adoption unverified. | Separate chain compiles offline; live migration/adoption unverified; InnoDB required. |

The migration chain uses a fixed `misa_` table/version prefix. It only targets its own tables and refuses unversioned `misa_` tables without explicit adoption. The doctor can inspect a selected prefix, but migrations cannot remap arbitrary prefixes. PostgreSQL uses a database-scoped advisory lock; MySQL uses a database-qualified named lock. The lock is held across preflight and migration, released on normal/failing completion, and automatically released when its DB session disconnects. SQLite relies on SQLite writer serialization and is for tests/development only. Lock protocol unit tests pass; live lock contention remains unverified.

The adoption/upgrade gate requires non-secret evidence IDs, a verifier and verification time, and records them in `misa_audit_events`. This is an auditable operator attestation; it does not independently inspect backup bytes or restore a database. Before an existing-schema migration, create a database-native backup, restore it into a separate disposable database, verify the restored schema and representative record counts/checksums, and retain those artifacts under the supplied evidence IDs. For PostgreSQL, use `pg_dump --format=custom` and validate with `pg_restore --list`, then restore with `pg_restore` into an empty disposable restore-test database. For MySQL 8, use `mysqldump --single-transaction --routines --triggers`, then load the dump into an empty disposable restore-test database and compare table/record checks. Supply credentials only through a secure client option file or approved secret manager, never command-line literals, source, or logs. Fresh empty database migrations do not require a customer backup.

On Windows, set the explicit `TEST_POSTGRES_URL` and/or `TEST_MYSQL_URL` variables to loopback URLs with the exact approved database names, then run `backend/scripts/test-databases.ps1`. Adoption and incompatible-schema tests require their own four named empty databases as shown in `.env.example`. The runner and tests never fall back to `DATABASE_URL`. No test resets any database. The legacy RLS fixture is now separately keyed by `LEGACY_RLS_TEST_DATABASE_URL` and refuses to run its destructive downgrade/truncate path unless the URL targets `misa_legacy_rls_test_postgres` and `ALLOW_TEST_DATABASE_RESET` is set to the exact confirmation phrase. The new Revision 13 API and ownership tests do not require or rely on legacy RLS.

### Live service inspection and setup status (30 November 2026)

| Check | MySQL | PostgreSQL |
|---|---|---|
| Windows service | `MySQL80`, Running, Automatic | No PostgreSQL Windows service found |
| Server/network | TCP 127.0.0.1:3306 responds; unauthenticated MySQL protocol handshake reports **8.0.46** | TCP 127.0.0.1:5432 does not respond |
| Client/tooling | MySQL client/admin/server binaries found; client reports **8.0.46** | `psql`, `pg_dump`, `pg_ctl`, `initdb` not found; PostgreSQL install directories not found |
| Driver | PyMySQL **1.2.4**; no server connection was authenticated | psycopg2-binary **2.9.13** is installed, but no server is installed |
| Disposable database/account | Not created or inspected: no explicit test URL, saved client login, or authenticated DBA credential was available. No MySQL schema was contacted or changed. | No service/database available |

### Local setup helper follow-up (30 November 2026)

Windows setup helpers are available in `backend/scripts` and are documented in `docs/local-phase1-databases.md`. MySQL inspect mode ran successfully: `MySQL80` is Running and the initial handshake reports 8.0.46. No administrator credentials were entered, so the helper did not create a user/database or access any schema. PostgreSQL inspect mode and the PowerShell service check both confirm no service, `psql`/`pg_dump`, or port 5432 listener. PostgreSQL remains a local installation prerequisite; the helper does not install or alter system software.

The latest repository run is **68 collected, 51 passed, 0 failed, 17 skipped** (8.46 seconds). The 14 live MySQL/PostgreSQL cases and 3 legacy RLS cases remain skipped. Live engine verification is still outstanding. The setup helpers refuse existing target databases that contain tables and never drop databases/tables; test URLs exist only in the pytest child process. `docs/local-phase1-databases.md` has the official PostgreSQL installer links and operator steps.

The MySQL server's version was read from its initial protocol handshake, which does not require authentication. A read-only connection attempt using an empty root password and the default saved client login failed. I did not inspect or use the application `.env`, reset credentials, or modify any MySQL account. Therefore `misa_phase1_test_mysql` existence/emptiness is unknown; it must be inspected with an authenticated local DBA session before creation/use.

To provision MySQL, connect using a locally available DBA credential without putting it in source, command history, or `.env`. Verify the three test schemas are absent or empty before running the following. If any target schema already has tables, stop; do not reset it. Create the schema family and a loopback-only test account:

```sql
CREATE DATABASE misa_phase1_test_mysql CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
CREATE DATABASE misa_phase1_adoption_test_mysql CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
CREATE DATABASE misa_phase1_incompatible_test_mysql CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
CREATE USER 'misa_phase1_test'@'127.0.0.1' IDENTIFIED BY '<generate locally; never commit>';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, DROP, INDEX, REFERENCES ON misa_phase1_test_mysql.* TO 'misa_phase1_test'@'127.0.0.1';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, DROP, INDEX, REFERENCES ON misa_phase1_adoption_test_mysql.* TO 'misa_phase1_test'@'127.0.0.1';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, DROP, INDEX, REFERENCES ON misa_phase1_incompatible_test_mysql.* TO 'misa_phase1_test'@'127.0.0.1';
```

These database-scoped privileges support Alembic DDL and the adoption tests; the test account receives no global privilege or grant option. Set the four MySQL URLs only in the current process or a separate ignored local test file:

- Main: `TEST_MYSQL_URL` targets `misa_phase1_test_mysql`.
- Adoption: `TEST_MYSQL_ADOPTION_URL` targets `misa_phase1_adoption_test_mysql`.
- Mismatch refusal: `TEST_MYSQL_INCOMPATIBLE_URL` targets `misa_phase1_incompatible_test_mysql`.

The sample env includes blank placeholders for these values. The runner consumes only these explicit test variables; it never reads or falls back to `DATABASE_URL`.

PostgreSQL is not installed in the inspected Windows locations: no service, port listener, command-line tools, standard install directory, or PostgreSQL uninstall entry was found. The official [PostgreSQL Windows download page](https://www.postgresql.org/download/windows/) links to EDB's installer; its [installation guide](https://www.enterprisedb.com/docs/supported-open-source/postgresql/installing/windows/) describes server and command-line tool selection. Install PostgreSQL locally with port 5432 and the command-line tools (`psql`, `pg_dump`, `pg_restore`), then verify the service and port. Create a restricted role and three test databases, each owned by that role:

```sql
CREATE ROLE misa_phase1_test LOGIN PASSWORD '<generate locally; never commit>';
CREATE DATABASE misa_phase1_test_postgres OWNER misa_phase1_test;
CREATE DATABASE misa_phase1_adoption_test_postgres OWNER misa_phase1_test;
CREATE DATABASE misa_phase1_incompatible_test_postgres OWNER misa_phase1_test;
```

Set `TEST_POSTGRES_URL`, `TEST_POSTGRES_ADOPTION_URL`, and `TEST_POSTGRES_INCOMPATIBLE_URL` in the current process after creating the role; do not put the values in the tracked template or actual application `.env`. The repository does not install PostgreSQL automatically.

The optional `.github/workflows/database-integration.yml` uses disposable PostgreSQL/MySQL services, exact database names, and a restricted MySQL test user in CI. Local live tests remain **unverified** until authenticated URLs point to these dedicated schemas. The suite prints the connected server version, dialect driver and installed driver package version when its live fresh-migration case runs.

### Legacy RLS classification

The three tests `test_no_tenant_means_no_rows`, `test_each_tenant_sees_only_its_own_rows`, and `test_cannot_write_or_modify_another_tenants_rows` exercise the prototype's PostgreSQL RLS behavior. They are retained as **legacy-only** tests. Revision 13 routes are mounted independently and authorize through application account/owner checks; they do not depend on the legacy policies. The old RLS fixture still performs `downgrade base` and table truncation, so it requires the separate `LEGACY_RLS_TEST_DATABASE_URL=misa_legacy_rls_test_postgres` target and the exact `ALLOW_TEST_DATABASE_RESET=I_CONFIRM_RESET_ONLY_MISA_LEGACY_RLS_TEST_POSTGRES` process confirmation. It is excluded from the new database integration runner.

## 7. Recommended remaining Phase 1 sequence

1. Configure credentials for dedicated disposable PostgreSQL and MySQL test databases (not `.env` application targets), then run the live migration, type/constraint, lock, ownership, and adoption suites.
2. Review any live integration failures and fix them without weakening assertions; retain strict loopback and `test` database-name checks.
3. Verify the backup/restore gate and lock behavior on both database engines before any customer deployment.
4. Resolve Admin private-content permissions with the Revision 13 specification owner. Current policy is private by default; cross-user access requires explicit scoped audited grants.
5. Plan prototype data export/mapping separately and retain old tables until that plan is reviewed.

Do not migrate the existing `local.db`, any database configured in `.env`, or a customer database. Use disposable test databases only.

## 8. Phase 2 database and identity extension

Phase 1 remains **IN_PROGRESS** because live PostgreSQL and MySQL integration suites have not run. Phase 2 added only the new Revision 13 migration `r13_0003_company_context_reader_sources.py`, with `r13_0002` as its parent. The legacy migration chain and Phase 1 migrations remain unchanged. The new metadata remains SQLAlchemy-portable (UUID, JSON, UTC-normalized timestamp types, portable checks/foreign keys/indexes) and has been exercised through the SQLite test setup; that does not prove live PostgreSQL or MySQL compatibility.

Phase 2 ownership remains user-centered: `misa_company_contexts.owner_user_id` is the parent for offerings, audiences, operating locations, target markets, documents, website sources/checks, Reader runs/suggestions, and immutable revision snapshots. Composite owner/context foreign keys are used where child tables link directly to a context. File assets carry an owner and context association; authorization checks the authenticated owner before listing, processing, or downloading. A context has no user-facing delete route. Cross-owner access continues to require the existing explicit grant and scope policy.

The automated workflow tests use disposable SQLite databases. Angular production build and three component tests pass. A local browser-to-API smoke passed with a temporary SQLite database for provisioned sign-in, context creation, active-context switching, product creation, and rendering a saved-coordinate map pin. PostgreSQL/MySQL compatibility, native migration locking/adoption and database-native restore behavior remain unverified until the isolated live database suites execute; Phase 1 therefore remains **IN_PROGRESS**.

## Current database target and Phase 7 update

The preceding compatibility matrix and setup notes document the earlier PostgreSQL/MySQL target and are retained as historical review context. The current Revision 13 decision makes **Microsoft SQL Server the primary application database**; SQLite is used only for isolated tests, while PostgreSQL/MySQL are optional compatibility targets. `.env.example` selects SQL Server and keeps all credentials blank. SQL Server connections use ODBC Driver 18, encryption, and certificate validation by default.

The current additive migration head is `r13_0008_reports_and_files.py`. It introduces owner-scoped reports, immutable report versions, generated-file associations, and the Files catalog. The migration includes a narrow SQL Server adaptation for the historical Company Website Source URL index-key-width limit; this adaptation has SQLite/unit coverage, not live SQL Server proof. The test runner and migration suite now include primary SQL Server targets, exact disposable database names, and a TLS guard requiring `Encrypt=yes`, `TrustServerCertificate=no`, and ODBC Driver 18. Live SQL Server cases are gated by `TEST_SQLSERVER_URL`, `TEST_SQLSERVER_ADOPTION_URL`, and `TEST_SQLSERVER_INCOMPATIBLE_URL`; none is configured in the current run.

The latest backend suite passed **92 tests** and skipped **24**; the skips include unconfigured live SQL Server/PostgreSQL/MySQL cases and legacy PostgreSQL RLS cases. The database runner's SQL Server selection passed its unit and migration-lock tests (**21 passed**) and skipped the **21** gated live cases. This does not verify SQL Server migrations or runtime behavior. The Angular suite passed **21 tests across 6 files**, and the production build succeeded with the documented budget warnings. The authenticated Angular/FastAPI workflow verified report creation, versioning, saved snapshot preview, private PDF download, reload persistence, and mobile overflow behavior against disposable SQLite. Live SQL Server runtime verification remains pending; Phase 7 and Phase 1 therefore remain **IN_PROGRESS**.

## MISA naming safety review

The Revision 13 application table prefix is `misa_`, and its Alembic version table is `misa_alembic_version`. The unreleased migration revision IDs are retained while fresh-install table and constraint identifiers use the new prefix. No migration was run as part of this naming update.

The local prototype database was inspected read-only: it has legacy prototype tables, but no Revision 13 application tables and no Revision 13 version table. This does not establish the state of any remote or durable SQL Server database. The actual `.env` was not opened, and no live database was contacted. SQL Server remains unverified.

The migration preflight now stops before applying changes when it finds application-shaped tables in a different namespace. If a durable database is later found to contain the earlier application schema, stop deployment and prepare a reviewed, data-preserving migration proposal that retains records, keys, constraints, indexes, dependencies, and migration history. Do not rename, drop, stamp, or recreate those tables automatically.
