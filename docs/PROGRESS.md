# Build Progress

## PostgreSQL deployment

New deployments use PostgreSQL. The Revision 13 chain reached `r13_0012` on a fresh PostgreSQL 18.3 database. The API suite passed against a separate, migrated PostgreSQL database using the restricted runtime role. A production-mode smoke check used certificate-validated TLS and verified Super Admin bootstrap, login, health and schema inspection. External provider coverage in the suite uses test adapters and mocked responses. Follow the [current setup guide](../README-MISA.md) for server provisioning and connection settings.

The SQL Server deployment history below describes the earlier database target.

## Revision 13 baseline

Revision 13 is the controlling specification. Its implementation sequence starts with repository/environment setup, then database and identity, API foundation, Company Context, competitor research, research execution, findings, reports/files, dashboard features, administration, UI completion, and release hardening.

The supplied repository is an earlier prototype, not a Revision 13 implementation. It has FastAPI/SQLAlchemy/Alembic code and tests, but originally used public self-registration, organizations, invitations, shared workspaces and organization-scoped PostgreSQL RLS. Revision 13 replaces those product concepts with private user ownership, provisioned accounts, SQL Server as the required primary application database, and an Angular application. SQLite is limited to disposable tests; PostgreSQL is explicitly not a project target, while MySQL remains optional compatibility scope. The existing application `.env` and customer databases have not been inspected or changed for this work.

## Phase 0 — Repository and environment

Status: **COMPLETE**

- [x] Read the Revision 13 architecture, decision log and traceability template.
- [x] Inventory the first-party repository and compare the prototype with the target architecture.
- [x] Replace fabricated values in `.env.example` with blank credential fields and add the Revision 13 provider/integration configuration names.
- [x] Confirm credential-free configuration aliases with a focused smoke check.
- [x] Reconcile the old setup guide and phase status with the Revision 13 baseline.
- [x] Add the supplied traceability register to the repository, repair two rows with a missing success-state field, and reset template-only statuses to NOT_STARTED or IN_PROGRESS based on the inspected code.
- [x] Investigate the pytest delay, skip unavailable Redis in the isolated test configuration, and record the final baseline results.
- [x] Document the current model/migration inventory, SQL Server primary-database status, optional compatibility targets, ownership ER design, and migration/adoption risks in `docs/phase0-database-identity-review.md`.

## Phase 1 — Database and identity

Status: **IN_PROGRESS — main MISA remains on SQL Server 2017 Express at r13_0009; later-revision and safe-upgrade acceptance remain outstanding**

- [x] Add Revision 13 SQLAlchemy metadata in a separate `Revision13Base`; legacy prototype models and migration history remain intact.
- [x] Add UTC-normalizing timestamps and owner-scoped identity, context, competitor, job, conversation, file, preference, notification, grant and audit records.
- [x] Add a separate `alembic_revision13` chain using `misa_` tables and `misa_alembic_version`; old applied migrations were not edited.
- [x] Add a read-only DB doctor and explicit exact-schema adoption command; SQLite tests verify preservation of unrelated and compatible application data.
- [x] Add Super Admin bootstrap, Admin/User provisioning, login, account status/history, password reset, role-level feature permission administration/enforcement, scoped access grants and audit events. Legacy signup/workspace APIs are disabled by default.
- [x] Make SQL Server the primary configured database, with ODBC Driver 18, encryption and certificate validation; retain SQLite only for isolated tests. PostgreSQL is not a project target; optional MySQL compatibility remains separate.
- [x] Add direct support for `DB_SERVER`, `DB_DATABASE`, `DB_USERNAME`, and `DB_PASSWORD`, exact MISA database-name validation, alias-conflict rejection, and `SELECT DB_NAME()` verification in the SQL Server engine, doctor, Alembic environment, and migration CLI. `DATABASE_URL` is not a runtime fallback for the MISA application target.
- [x] Add a dedicated `python -m app.cli db migrate` command that uses the Revision 13 Alembic chain and migration lock; startup does not auto-run migrations. Focused database configuration/doctor/migration tests passed in the local environment.
- [x] Add SQL Server-specific migration DDL compatibility for unsupported `RESTRICT`, multiple cascade paths, and composite `SET NULL` constraints. Preserve the existing deletion intent through non-cascading FK paths or explicit application updates; SQLite and dialect-specific tests pass.
- [x] Add blank SQL Server test URLs and separate optional MySQL test URL placeholders in `.env.example`; the integration runner never falls back to `DATABASE_URL`. No PostgreSQL setup or PostgreSQL verification is planned.
- [x] Restrict live URLs to exact loopback database names and add a test proving customer/remote names are rejected. Legacy RLS tests now require a separate exact database and explicit reset confirmation.
- [x] Add SQL Server/MySQL migration lock implementations, a backup plus restore-verification metadata gate for existing-schema adoption/upgrades, Windows test runner and optional CI database services. Historical PostgreSQL lock code remains in the prototype, but PostgreSQL is not a project target.
- [x] Add guarded live integration cases for SQL Server and MySQL covering migration, types/constraints/transactions, lock contention/recovery, owner grant expiry and account authentication. Historical PostgreSQL cases remain gated legacy coverage but are no longer project requirements.
- [x] Add Windows MySQL provisioning and inspection helpers with hidden admin prompts, generated runtime-only test credentials, scoped grants, exact database names, and refusal when existing target tables are found. Historical PostgreSQL setup helpers may remain in the repository but are not active project setup documentation.
- [x] Verified the configured MISA connection with `SELECT DB_NAME()` and a read-only schema doctor. On owner confirmation, applied Revision 13 `r13_0001` through `r13_0009` to the empty MISA database on SQL Server 2017 Express 14.0.1000.169, instance `SQLEXPRESS01`. The final doctor found all 62 expected tables, revision `r13_0009`, no namespace conflicts, and no missing tables; required identity constraints were verified. A subsequent migration run reported database already up to date. The development-only certificate-trust override was limited to the process; `.env` was not modified.
- [x] Created the initial `SUPER_ADMIN` through the one-time bootstrap and verified authentication against MISA. The account does not automatically expire; the owner must rotate its password or disable the account when no longer needed.
- [ ] Verify revisions `r13_0010` through `r13_0012` on a disposable SQL Server 2017 target, then complete a native backup/restore rehearsal and obtain explicit approval before upgrading main MISA from `r13_0009`. The successful SQL Server 2025 disposable workflow is supplementary and does not establish later-revision compatibility on the confirmed SQL Server 2017 target.
- [x] Ran `backend/scripts/test-databases.ps1 -Engine sqlserver` on 2026-12-02: **23 passed, 8 skipped, 11 deselected**. No disposable SQL Server URLs were configured, so all live database cases were skipped; this verifies local guards/unit tests only, not SQL Server 2017 migration compatibility.
- [ ] Optional MySQL compatibility remains unverified. MySQL 8.0.46 was detected but administrator credentials were not available. PostgreSQL is excluded by the project-owner database decision and is not a project blocker or verification target. No existing or customer database was contacted.
- [ ] Verify compatibility/adoption against actual supported pre-existing schemas. No existing or customer database was contacted.

The review and current boundaries are in `docs/phase0-database-identity-review.md`. Migration namespace is fixed to `misa_`; the doctor can inspect a selected prefix, but migrations do not support arbitrary prefix remapping. The backup/restore gate records operator evidence metadata; actual backup verification must follow the documented native backup/restore procedure. Do not run production migrations against the existing `local.db` or a customer database.

## Phase 2 — Company Context, Documents and Reader

Status: **VERIFIED — SQLite API suite, Angular build/component checks, and full local browser-to-API workflow check passed**

- [x] Add additive `r13_0003` Company Context, products/services, audience, locations/markets, document/source, Reader run/suggestion tables. Existing Revision 13 migrations and legacy migration chain remain unchanged.
- [x] Add owner-scoped Context CRUD, active-context preferences, version conflicts, overview/completeness checklist, child CRUD, file upload/download, approved-source checks, suggestion review, audit records, immutable revision compare/restore APIs.
- [x] Add a provider-independent Reader protocol with dependency injection and a deterministic labeled-text fake. Runs are persisted and marked `DETERMINISTIC_FAKE`; no external model/API success is claimed.
- [x] Add secure owner-scoped file handling and manually triggered website checks with URL validation, private address blocking, bounded response sizes, and no redirects.
- [x] Add Angular sign-in and Company Context library/detail views, edit mode, overview, separate Product/Service controls, audiences, saved-coordinate Leaflet map, files/sources, Reader review and revision history. UI uses the live API routes and responsive purple-blue glassmorphism styling.
- [x] Add four SQLite-backed API integration tests across Context management, ownership, children, document/source processing, Reader conflict/bulk review and revision restore.
- [x] Update the traceability register with verified CC-001 through CC-009 requirements and their test evidence.
- [x] Run the complete requested browser workflows against a disposable SQLite database: login, context create/edit/switch, Product and Service add/edit, multiple audiences, locations/markets and saved map pins, private document upload/list, approved website add/check, deterministic Reader, individual and bulk review, protected conflicts, owner isolation, persistence on reopening, history, and restore-as-new-revision.
- [x] Fix the browser-found restore field mismatch (API `revision`/`change_summary` versus UI's former `revision_number`/`summary`) and add an Angular regression test. Confirmed live that restoring revision 1 appended revision 17 and kept the earlier revisions.
- [x] Final run: backend **55 passed, 0 failed, 17 skipped**; Angular **5 passed**; production build succeeded.

The implementation/API contracts are in `backend/app/api/v1/company_contexts.py` and `backend/app/api/v1/company_schemas.py`; the Angular client is in `frontend/src/app/`. Phase 2 browser validation used only local disposable SQLite and test accounts. Approved website check returned `ACCESS_ISSUE` for the public example URL; the app displayed the result, while successful retrieval from an external site remains unverified.

## Phase 3 — Competitor Discovery and Competitor Directory

Status: **VERIFIED — SQLite API suite, Angular unit/build checks, and disposable-browser workflow passed**

- [x] Add owner-private competitor list/search, create, read, update and delete API endpoints using the existing Revision 13 competitor tables; validate Company Context ownership and write audit events.
- [x] Add SQLite CRUD, audit, cross-owner refusal, filtering, sorting, pagination, duplicate protection, offerings and profile regression coverage.
- [x] Add evidence-backed discovery sessions for saved Company Context and independent company entry.
- [x] Add geographic tier execution, source/focus configuration, deterministic `MOCK` provider, candidate persistence, evidence, candidate review, bulk preview/application and rejected-candidate history.
- [x] Build the Angular competitor directory table/card views, filters, sorting, pagination, manual create/edit and profile navigation.
- [x] Build the Angular competitor profile tabs and honest unresearched states, including separately approved crawl URLs.
- [x] Build the Angular discovery landing/session workflows with provider notices, focus decisions, evidence inspection, individual and bulk review, and simulated-result labeling.

Phase 3 implementation entry points are `backend/app/api/v1/competitors.py`, `backend/app/api/v1/discovery.py`, `backend/app/modules/competitors/service.py`, `backend/app/modules/competitors/discovery_provider.py`, and `frontend/src/app/features/`.

## Phase 4 — Provider-Independent AI Chatbot

Status: **VERIFIED — deterministic fake only; backend, Angular, and disposable-browser workflows passed**

- [x] Add an adapter-neutral streaming contract, model/runtime settings, and a deterministic fake provider that is clearly labeled and disabled in production.
- [x] Add owner-scoped conversations, messages, execution metadata, tool history and citations through additive migration `r13_0005`; preserve the existing conversation table and Phase 1 status.
- [x] Add conversation create/list/rename, message history, SSE send/replay, server-side cancellation, bounded retry, provider readiness and citation APIs.
- [x] Add a strict read-only tool registry with schemas, owner/context authorization, validation, timeouts, sanitized failures, execution records, and authorized source references.
- [x] Add responsive glassmorphism chat UI with context binding for new chats, history, rename, streaming, stop, retry, copy, citations, loading/error states, and route-based refresh persistence.
- [x] Add backend tests for persistence, idempotent replay, ownership, context/tool authorization, citation access, provider errors, cancellation, retry, rate limiting, and production fake-provider refusal.
- [x] Add Angular component and SSE-parser tests; production build succeeds.
- [x] Verify in a disposable local SQLite browser workflow: login, context-bound conversation, streamed fake response, read-only context tool, source citation, rename, reload persistence, mobile layout, server-side stop, and UI retry.
- [x] Document the design in `docs/chat-architecture.md` and update CHAT requirement evidence.

Phase 4 implementation entry points are `backend/app/api/v1/chat.py`, `backend/app/modules/chat/`, `backend/alembic_revision13/versions/r13_0005_chat_conversations.py`, `frontend/src/app/features/chat/`, and `frontend/src/app/core/api.service.ts`.

The only tested provider is `deterministic_fake`; no vendor SDK, live provider adapter, or provider credential is configured or claimed. SQL Server runtime compatibility remains pending under Phase 1; optional MySQL compatibility is also unverified, and PostgreSQL is not a project target. Additional traceability items requiring cursor pagination or separate operator telemetry remain explicitly tracked. Phase 5 is verified only within the local SQLite/mock-provider boundary described below.

## Phase 5 — LangGraph Research Orchestration

Status: **VERIFIED — deterministic fake provider and isolated SQLite checkpoint store; live-provider and SQL Server runtime testing are not claimed**

- [x] Add additive migration `r13_0006` for owner-scoped research iterations, tasks, agent runs, events, findings, results, approvals, tool history and checkpoint indexes.
- [x] Add strict planning schemas and a provider-independent planner that chooses registered agents from the approved objective, context, competitors, sources, geography, focus and agent availability. Reject unregistered agents and scope/focus expansion; skip unavailable optional agents and block when an essential agent is disabled.
- [x] Register Reader, Crawler, Discover, Instagram, Social Post Analyst and Synthesizer adapters. Reuse the Phase 3 Discover provider and existing Reader/tool data; unavailable adapters are clearly recorded rather than fabricated.
- [x] Add a dependency-aware LangGraph scheduler with parallel independent tasks, sequential dependencies, approval interrupts, bounded retry, pause/resume, cooperative stop, reanalysis iterations and duplicate-safe task persistence.
- [x] Add a separate configurable LangGraph checkpoint store. A persistent SQLite file is the implemented and tested adapter; in-memory checkpoints are rejected in production. No MySQL saver is assumed.
- [x] Add owner-scoped FastAPI job, iteration, control, approval, retry, review and agent-availability routes with durable execution events, run history, findings and results.
- [x] Add Angular Research Center and Details views for scoped planning, agent plans, progress timeline, findings/evidence, review, iteration history and job controls.
- [x] Add focused orchestration tests for dynamic agent selection, optional/essential agent availability, parallel execution, dependent synthesis, approval, failure/retry, checkpoint indexing, pause/resume without duplicate runs, stop, scope validation, tool authorization and owner isolation.
- [x] Verify an end-to-end disposable-browser workflow through Angular and FastAPI: sign in, select Company Context/approved competitor/approved source, create a plan, run parallel Reader tasks and dependent synthesis, accept the result, refresh and confirm persisted state, and inspect the mobile layout.
- [x] Run full backend and migration suites (**77 passed, 17 skipped**), Angular tests (**15 passed across 5 files**) and the Angular production build (succeeded).
- [x] Record the as-built boundaries in `docs/research-architecture.md` and add Phase 5 rows to the traceability register.

The browser workflow used only disposable local data and deterministic simulated outputs. The selected website source was not fetched; an unverified source produced no source finding. Live providers, live research/crawling, Celery/Redis delivery mode, and SQL Server runtime integration remain unverified. These limits do not upgrade Phase 1, whose primary-database verification is still pending.

Implementation entry points are `backend/app/modules/research/`, `backend/app/api/v1/research.py`, `backend/alembic_revision13/versions/r13_0006_research_orchestration.py`, and `frontend/src/app/features/research/`.

## Phase 6 — Structured Research Findings and Evidence

Status: **VERIFIED — deterministic mock provider and disposable SQLite workflow; no live embeddings or production vector backend are claimed**

- [x] Add additive migration `r13_0007` for structured finding fields, source evidence and finding links, review history, conflict records/reviews, and embedding metadata.
- [x] Normalize and categorize findings from agent outputs, validate evidence against the approved research scope, and preserve evidence provenance across findings.
- [x] Add conservative exact-evidence deduplication and conflict detection without discarding claims or selecting a winner; derive uncertainty from available evidence rather than treating provider confidence as verified.
- [x] Add owner-scoped finding list/detail, individual and preview-confirmed bulk review, conflict review, and iteration comparison APIs.
- [x] Add provider-neutral embedding/vector-store contracts and validation for provider/model identity, dimensions, finite vector values, and owner/job/iteration/evidence association. No production embedding provider or vector store is configured.
- [x] Extend Research Details with structured finding filters, evidence detail, conflict review, bulk-review preview, and iteration comparison.
- [x] Add focused backend and Angular tests for persistence, source/evidence associations, review history, conflict handling, ownership, iteration comparisons, embedding validation, filters, evidence detail, and review actions.
- [x] Run the complete backend suite (**79 passed, 17 skipped**) and Angular suite (**19 passed across 5 files**).
- [x] Run the Angular production build successfully. It retains budget warnings: initial bundle **686.49 kB** against the **650 kB** warning budget; `app.scss` **14.12 kB** against the **14 kB** warning budget.
- [x] Verify the Angular/FastAPI browser workflow against an isolated SQLite database: create and execute a research job, inspect and filter persisted findings/evidence, preview and apply bulk review, refresh and confirm review history, create and compare a new iteration, and review a simulated conflict.
- [x] Check the Research Details interface at a 390x844 viewport; no horizontal overflow was observed.
- [x] Keep Phase 1 SQL Server verification separate and pending; do not claim database compatibility from SQLite tests.

The browser workflow used a disposable `SUPER_ADMIN` account, local SQLite data, and deterministic simulated research output. The conflict-review case used an explicitly labeled synthetic QA conflict, not a live research contradiction. A live embedding provider, production vector backend, live research source, SQL Server runtime verification, and optional MySQL compatibility are not claimed. PostgreSQL is excluded from the project.

Implementation entry points are `backend/app/modules/research/findings.py`, `backend/app/modules/research/finding_service.py`, `backend/app/modules/research/embeddings.py`, `backend/alembic_revision13/versions/r13_0007_structured_research_findings.py`, and `frontend/src/app/features/research/`.

## Phase 7 — Reports & Analysis and Files & Downloads

Status: **IN_PROGRESS — implementation and automated tests pass; live SQL Server runtime validation remains pending**

- [x] Add additive migration `r13_0008` for owner-scoped reports, immutable report versions, report-to-finding/file associations, and file catalog metadata.
- [x] Add authenticated report options/list/create/detail/version APIs and Files list/detail/preview/download APIs.
- [x] Generate PDF, DOCX, XLSX and CSV exports from accepted findings only; enforce selected job, iteration, approved competitor and owner scope.
- [x] Persist report snapshots and generated files under owner-scoped storage; keep content snapshots out of list responses and authorize every preview/download.
- [x] Build Reports & Analysis and Files & Downloads screens with filtering, pagination, version preview, and authenticated download workflows.
- [x] Add backend tests for report creation, accepted-finding enforcement, all four export formats, versioning, preview/download and cross-user isolation; add Angular component tests for report/version and file-list views.
- [x] Run full backend suite (**92 passed, 24 skipped**) and Angular suite (**21 passed across 6 files**); production build succeeds with the existing bundle/style budget warnings.
- [x] Verify through Angular/FastAPI with an isolated SQLite database: sign in, create a report from an accepted finding, inspect persisted evidence, create a second immutable version, open a saved file preview, download the generated PDF through the private Files catalog, reload and confirm both versions/files persist, and check a 390x844 viewport (no horizontal overflow).
- [ ] Verify `r13_0008` and generated-file persistence on a disposable SQL Server test database. SQLite/unit results do not establish SQL Server runtime compatibility.

Implementation entry points are `backend/app/api/v1/reports.py`, `backend/app/modules/reports/service.py`, `backend/alembic_revision13/versions/r13_0008_reports_and_files.py`, and `frontend/src/app/features/reports/`.

## Phase 8 — Administration and Integrations

Status: **IN_PROGRESS — backend vertical slices and Angular workflows implemented; SQLite tests pass; SQL Server and live external-provider verification remain pending**

- [x] Standardize project-owned branding and identifiers to MISA, `misa_` application tables and `misa_alembic_version`; keep SQL Server test database convention `misa_phase1_test_sqlserver`.
- [x] Add additive migration `r13_0009` for account permission overrides, profiles/preferences, provider and integration connections/test history, agent configuration versions and task timeout snapshots.
- [x] Implement Super Admin account provisioning/lifecycle/password controls and Admin read-only account monitoring, with backend effective-permission checks and explicit scoped cross-user grants.
- [x] Implement owner-scoped profiles, profile-picture storage, notification listing/filtering/read state and preferences.
- [x] Implement searchable audit events, actual-data monitoring, write-only encrypted provider/integration credentials, masked listings, simulated/unavailable test records and same-type verified fallback selection.
- [x] Implement versioned agent timeout/retry configuration and preserve timeout/retry snapshots on newly created research tasks.
- [x] Build responsive Angular Administration, Notifications and My Profile routes with role-aware navigation and an in-header notification dropdown.
- [x] Add Angular component coverage for the administration, notification and profile routes.
- [x] Run the complete disposable-SQLite backend suite in the current workspace: **106 passed, 24 skipped**.
- [x] Run Angular tests: **24 passed across 9 files**.
- [x] Run the Angular production build successfully; no build error occurred. The existing `app.scss` warning budget remains 103 bytes over its 14 kB warning limit.
- [ ] Complete browser acceptance for account management, permission changes, provider/integration configuration, notification read state and profile persistence.
- [ ] Verify `r13_0009` and administration persistence on the disposable SQL Server target. SQLite results do not establish SQL Server verification.
- [ ] Perform live provider/integration connection tests after project-owner credentials are supplied. No live result is claimed in this implementation.

Implementation entry points are `backend/app/api/v1/admin.py`, `backend/app/api/v1/admin_schemas.py`, `backend/app/modules/identity/credentials.py`, `backend/alembic_revision13/versions/r13_0009_administration_integrations.py`, `frontend/src/app/features/admin/`, and `frontend/src/app/features/account/`.

## Verification record

- 2026-12-02 tester rerun: backend `pytest -q -rs` — **108 passed, 15 skipped**; Angular `npm test -- --watch=false` — **24 passed across 9 files**; `npm run build` succeeded with the existing `app.scss` warning (103 bytes over its 14 kB budget). The backend tests used isolated SQLite/mock configuration. All 15 skips were gated live SQL Server/MySQL cases requiring dedicated disposable database URLs; no live database or provider was contacted. This does not verify SQL Server runtime behavior or complete Phase 1, 7, or 8 acceptance.
- Phase 3 focused backend: **5 passed, 0 failed** for directory/discovery tests.
- Complete backend suite: **60 passed, 17 skipped, 0 failed**. Historical live PostgreSQL/MySQL and legacy RLS cases remain skipped; PostgreSQL is no longer a project target.
- Angular unit suite: **8 passed, 0 failed** across 2 test files, including 3 Phase 3 component tests.
- Angular production build: **succeeded** with only the initial-bundle and app-style warning budgets.
- Disposable SQLite browser verification: login, discovery landing, independent company configuration, mock LOCAL/CITY execution, candidate review, individual approval, directory persistence, card/table views and profile/Sources & Evidence navigation passed.
- Browser verification used one clearly labeled deterministic `MOCK / SIMULATED` provider and a disposable SQLite database. No live Exa, Firecrawl, Meta or LLM result is claimed.

- Final backend run including the Phase 3 directory slice: `backend/venv/Scripts/python.exe -m pytest -q` — **73 collected; 56 passed, 0 failed, 17 skipped** in 21.54 seconds.
- Historical Phase 1/5/6 skip counts describe earlier runs. The latest full suite has 24 skips, including unconfigured live SQL Server/MySQL integration cases and legacy PostgreSQL RLS cases retained for the historical prototype; skipped tests are unverified, not passes. PostgreSQL setup or compatibility testing is no longer planned.
- Focused migration, lock and URL-safety run: **31 collected; 17 passed, 0 failed, 14 skipped** in 2.76 seconds. Windows runner executed successfully.
- Executed coverage includes SQLite fresh migration, legacy history/unrelated data preservation, exact adoption, incompatible schema refusal, restore-verification gate/audit, one-time Super Admin bootstrap, simulated lock acquire/contention/release/failure/stale-session/transaction-cleanup recovery and SQLite identity/authorization tests.
- Live server availability: MySQL80 was last inspected as Running, MySQL protocol handshake reports server 8.0.46, and port 3306 responds. The local helper's non-authenticated inspection confirms this; no administrator credentials were entered, so no schema/account was created and database existence/emptiness remain unknown. PostgreSQL is excluded by the project-owner database decision. No customer database was contacted.
- Current Windows setup is documented in `docs/local-phase1-databases.md`. Historical PostgreSQL provisioning helpers were removed from active development.
- Windows runner: `backend/scripts/test-databases.ps1`; optional CI service workflow: `.github/workflows/database-integration.yml`. CI provisions distinct fresh databases for clean install, compatible adoption and incompatible-schema refusal per engine.
- MySQL/Python drivers present: MySQL client 8.0.46, PyMySQL 1.2.4. No PostgreSQL installation or compatibility work is planned.
- Backup procedure and restore gate details: `docs/phase0-database-identity-review.md`. The app records operator evidence IDs; actual backup and restore validation remain an operational check.
- SQLite tests cover migrations/adoption/preservation, doctor/config, account provisioning, login, reset, termination/reactivation, expiry, scoped grants and ownership, plus Phase 2 Company Context and Reader workflows.
- Frontend final: `npm run build` succeeds (Angular 22.3.0, Leaflet map); `npm test -- --watch=false` reports **1 test file passed; 5 tests passed**. Browser-level acceptance ran through the actual Angular app and FastAPI server against disposable SQLite. Login loading/error, empty library for the second user, saved data after navigation/reopen, no native prompt dependency, and revision restore were observed. The external example website returned `ACCESS_ISSUE`.
- Phase 4 backend suite: `backend/venv/Scripts/python.exe -m pytest -q` — **68 passed, 17 skipped, 0 failed**. Historical skips remain for live PostgreSQL/MySQL and legacy RLS integration tests; PostgreSQL is no longer a project requirement.
- Phase 4 Angular suite: `npm test -- --watch=false` — **13 passed across 4 test files**.
- Phase 4 production build succeeds. Initial bundle is **676.75 kB** (650 kB warning budget, 700 kB error budget); the existing `app.scss` style warning is 14.12 kB against a 14 kB warning budget. No build error.
- Phase 4 browser verification used an isolated migrated SQLite database and disposable account only. The browser displayed the fake-provider notice and `MOCK` response label; tool-backed context citation, rename, refresh persistence, responsive viewport, server cancellation persistence and retry were verified. No actual provider response was tested.
- Phase 5 full backend suite: `backend/venv/Scripts/python.exe -m pytest -q` — **77 passed, 17 skipped, 0 failed**. The historical skips covered live PostgreSQL/MySQL and legacy PostgreSQL RLS cases; they are not passes and PostgreSQL is no longer a project requirement.
- Phase 5 Angular suite: `npm test -- --watch=false` — **15 passed across 5 test files**. Production build succeeded; initial bundle was **681.00 kB** against the 650 kB warning/700 kB error budgets, and `app.scss` was 14.12 kB against the 14 kB warning budget.
- Phase 5 browser acceptance used disposable SQLite and a mock account. The Angular flow selected an owned Company Context, competitor and approved source; generated a scoped plan; executed three independent Reader tasks before dependent synthesis; displayed simulated results; accepted the result; and restored the accepted state after page reload. A 390x844 viewport rendered the Research Details route and mobile navigation. No external website was fetched and no live research/provider result is claimed.
- Phase 5 pause/resume and stop were exercised through FastAPI control routes while a Reader task was in flight. Resume continued from the persisted checkpoint without repeating completed agent runs. The deterministic mock provider is the only tested Planner/agent provider. Persistent SQLite is the tested checkpointer; Celery/Redis delivery and production checkpointer deployment are not verified.
- Offline Alembic SQL compilation succeeded historically for PostgreSQL and MySQL; it does not establish server acceptance or runtime behavior, and PostgreSQL is no longer a project target.
- Pytest delay root cause: optional Redis event publishing timed out when default localhost Redis was unavailable. Tests set `REDIS_URL` blank to skip only optional publishing; durable event persistence remains exercised.
- Live SQL Server and optional MySQL database execution and Redis delivery remain unverified under Phase 1. PostgreSQL is not a project target and is not a blocker. Successful retrieval of approved external website content and any production AI/provider integration remain unverified. Phase 2 verification does not upgrade Phase 1's pending SQL Server runtime compatibility status.
- One Starlette/httpx deprecation warning remains; no failures resulted.
- No external API credentials are configured or claimed as tested.
- Latest complete backend run at this audit: **106 passed, 24 skipped, 0 failed**. The suite is disposable-SQLite-backed and includes gated live SQL Server/MySQL cases; those live database cases remain skipped where URLs are unconfigured. PostgreSQL verification is not expected or required.
- Current SQL Server migration runner check: `backend/scripts/test-databases.ps1 -Engine sqlserver` — **22 passed, 21 skipped**. The live SQL Server migration/adoption/type/lock/ownership/provisioning cases were skipped because all three SQL Server test URLs are blank. The runner's SQL Server lock unit cases passed, but that is not live SQL Server verification.
- Local SQL Server diagnostic check: `sqlcmd -S .\SQLEXPRESS -C -Q "SELECT @@VERSION"` returned SQL Server 2025 Express 17.0.1000.7. This confirms the local engine and a trusted-certificate-bypass diagnostic connection only; it does not prove MISA migrations or `r13_0009` persistence.

## SQL Server remediation and legacy retirement

- The owner confirmed the configured main endpoint. The read-only connection reached SQL Server but ODBC Driver 18 rejected the certificate chain. The current instance, version, database name, and migration revision could not be verified. The historical 2017 Express migration through `r13_0009` remains separate from this result.
- The repository head is `r13_0012`. Revision `r13_0010` adds the SQL Server filtered chat key. Revision `r13_0011` persists research dispatch commands and supports operator recovery. Revision `r13_0012` uses Unicode for selected user-entered fields and fixes nullable normalized competitor keys. SQLite migrations and offline SQL Server DDL were checked. The main database was left untouched.
- Organization and workspace routes, models, PostgreSQL RLS tests, and provisioning helpers were removed. The prototype revision files remain for legacy recovery. Alembic defaults to Revision 13.
- Password resets revoke existing sessions. Users with tokens minted before deployment will need to sign in again. Website requests connect to an address validated before the request, map labels render as text, and discovery reports simulated execution accurately. Standard users can generate reports from their own accepted findings.
- No disposable live SQL Server database was authorized. The acceptance scenario for provisioning, scoped access, chat replay, deterministic research, reports, and administration passed on SQLite. SQL Server acceptance, native backup and restore rehearsal, live providers, and Celery/Redis restart verification remain pending.
- Verification for this pass: backend 102 passed and 15 skipped. The Windows SQL Server runner had 18 passed and 8 skipped, with 11 cases deselected. Angular had 24 passing tests and a successful production build with the existing stylesheet size warning.
- Phase 8 remains in progress. Phase 9 has not started.

### Main endpoint read-only follow-up

- On 2026-12-02, ODBC Driver 18 rejected the main endpoint's certificate chain with validation enabled. The owner-authorized, process-only encrypted retry verified `ERP36\SQLEXPRESS01`, SQL Server 2017 Express (64-bit), build `14.0.1000.169`, database `MISA`, and Alembic revision `r13_0009`. SQL Server reported encryption enabled for the session.
- The targeted registry query did not return a configured thumbprint. A Windows Schannel event from the failed connection recorded `CN=SSL_Self_Signed_Fallback` as both subject and issuer, with no subject alternative names. The temporary override did not change application defaults, local credentials, or the main database.
- The repository head remains `r13_0012`. The owner approved the separate `misa_phase1_test_sqlserver` database on the configured SQL Server endpoint. No restricted test URL was configured, so no live writes were attempted. The guarded Windows runner completed 18 local checks and skipped 8 live cases.

### Local SQL Server 2025 acceptance follow-up

- A later run supplied by the owner used the empty disposable database on `RUDEUS\SQLEXPRESS`, ODBC Driver 18 with certificate validation, and a non-sysadmin database owner. Migrations reached `r13_0012`. The API test passed account, access-grant, and chat assertions, then SQL Server rejected a research event inserted before its parent job.
- Research job and iteration creation now flush the parent records within the same transaction before inserting tasks and events. The SQLite equivalent of the API acceptance test now enforces foreign keys and includes reanalysis.
- The owner's live rerun of `test_sqlserver_api_workflows[mssql]` on local SQL Server 2025 Express passed in 10.77 seconds. It covered account provisioning, scoped access, administration, two chat turns and replay, research and reanalysis, and report export and download. SQLAlchemy emitted two warnings about the SQL Server 17.x version string. This run establishes local API acceptance on the disposable database. Company instance deployment, backup and restore rehearsal, live providers, and Celery/Redis restart acceptance remain separate.
- Latest Angular run at this audit: **24 tests passed across 9 files**; production build succeeded. The initial bundle totaled **556.72 kB**, and `app.scss` remained 103 bytes over the **14 kB** warning budget. Browser acceptance remains unreported and not complete.

### Shared Instagram integration follow-up

- Implemented the Super Admin Facebook Login flow for one shared, read-only Instagram Business/Creator account. Tokens are encrypted at rest; the research agent uses only an enabled, tested default connection. OAuth state, account selection, token expiry, safe API errors, callback/log redaction, and connection testing are covered with mocked HTTP.
- Added the admin UI action and local setup guidance in `docs/instagram-facebook-login.md`. The implementation reuses the existing integration/state tables and adds no migration. `.env.example` contains blank Meta credential fields; the actual `.env` and SQL Server database were not accessed for this work.
- Verification on 2026-12-02: complete backend suite **120 passed, 15 skipped**; Angular **24 tests passed across 9 files**; production build succeeded. The existing `app.scss` budget warning remains (14.10 kB against 14.00 kB). `git diff --check` was clean after removing trailing whitespace from `.env.example`.
- Live Meta authorization/API behavior remains unverified until the owner configures credentials locally, authorizes the intended professional account, and runs **Test** then **Set default** in Administration. No live Meta calls or SQL Server connection were made.

### Gemini and Firecrawl provider integration

- Added a Gemini streaming adapter for chat and structured Research Center planning. It uses the configured Gemini model/key, preserves the read-only Company Context function-call round trip, and surfaces sanitized configuration/provider errors without silently switching to mock output.
- Added Firecrawl to approved website-source checks and the Research Center Crawler. URL public-address validation runs before provider calls; response size and stored text are bounded. The Crawler is restricted to the approved source references in the job.
- Research planning now receives only the selected Company's bounded context fields. The Research Center Discover handler is still simulated; Exa remains in the separate Competitor Discovery flow. Reader and Synthesizer remain deterministic.
- Verification on 2026-12-02: complete backend suite **131 passed, 15 skipped**; Angular **24 passed across 9 files**; production build succeeded with the existing `app.scss` warning (14.10 kB against 14.00 kB). Pylance diagnostics timed out; Python compilation and test execution succeeded.
- Generic live probes through the application adapter/helper succeeded: Gemini model `gemini-3.1-flash-lite` returned a response, and the Firecrawl website-source check for `example.com` returned `HEALTHY`. No real Company Context was sent to Gemini, no private source was fetched, and no SQL Server connection was made. These probes are not an end-to-end authenticated UI/API acceptance test.
