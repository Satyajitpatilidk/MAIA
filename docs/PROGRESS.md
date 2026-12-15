# MISA Implementation Progress

This record describes the implemented repository and the verification boundaries that apply today. Mocked, simulated and disposable-local results are not live-provider or production-database certifications.

## Delivery baseline

The active system is MISA, implemented as an Angular frontend and FastAPI modular monolith. Revision 13 migrations and application tables use the `misa_` namespace and `misa_alembic_version`.

- PostgreSQL is the deployment target for new application databases.
- SQLite is used for isolated tests and as the implemented persistent LangGraph checkpoint store.
- SQL Server remains implemented as a legacy/compatibility database option; live PostgreSQL and SQL Server acceptance require separate database-specific evidence.
- Redis is an optional broker, cache and event transport. Durable application state remains in PostgreSQL or SQLite test storage.
- Celery is optional for distributed research delivery. FastAPI background tasks are the default local execution mode.

## Implemented phases

### Identity and administration

- Super Admin bootstrap and account provisioning
- Admin and User roles
- Account status, password reset, effective feature permissions and scoped access grants
- Owner-private profiles and preferences
- Notification records and filtering
- Audit events and account lifecycle history
- Provider, integration and agent configuration records
- Migrations `r13_0001` through `r13_0013`

The password recovery command is an operator utility, not a self-service reset. It runs with the migration/operator database connection and creates an audit event.

### Company Context

- Multiple contexts owned by one User
- Products, services, audiences and locations
- Growth Profile for ideal customers, messaging, customer-approved proof, lead offers, social accounts and current results
- Validated and normalized Growth Profile data, with derived readiness and actionable gaps
- Growth Profile edits use Company Context ownership, optimistic versioning and immutable revision history
- Saved map coordinates
- Company documents and approved website sources
- Website validation and bounded public-address checks
- Reader review suggestions and explicit approval
- Immutable context revisions and restore-as-new-revision

Company Context delete is not exposed as a normal SaaS User action.

### Competitors and discovery

- Owner-private competitor directory
- Search, filtering, sorting and pagination
- Candidate discovery sessions
- Geographic scope for Local, City, State, National and Global (worldwide) execution
- Exa live discovery when configured
- Mock/simulated discovery for deterministic test and demo flows
- Candidate evidence, review and bulk application
- Competitor profiles and source/evidence views
- Public Instagram account suggestions by competitor name, website and location; users approve a suggestion or enter a handle manually
- Instagram suggestions remain unverified until user approval and are separate from Meta collection

Discovery suggestions require source review and are not treated as verified facts.

### Chat

- Standalone or Company Context-bound conversations
- Streaming start, delta, citations, cancellation and error events
- Idempotent send replay and retry
- Gemini adapter and development-only deterministic fake
- Strict read-only Company Context tool
- Conversation, message, tool execution and citation persistence
- Server-side ownership and context authorization

The development fake provider is not a live model response. Gemini use requires owner-supplied credentials and a live provider check.

### Research

- Dynamic, schema-validated plans
- Registered Reader, Crawler, Discover, Instagram and Synthesizer agents
- Independent Agent run page
- India-specific state and major-city selectors shared by standalone Discover and Competitor Discovery
- Parallel independent tasks and dependency-gated synthesis
- Approval, pause, resume, retry and cooperative stop
- Persistent iterations and agent-run history
- Separate SQLite LangGraph checkpoint storage
- Structured findings and source evidence
- Deduplication and conflict records
- Iteration comparison

Reader and Synthesizer outputs may be deterministic/synthetic. Crawler execution is restricted to explicitly approved public sources. Discover returns reviewable suggestions. Social Post Analyst depends on authorized Instagram collection and links analysis to the collected posts.

### Reports and files

- Reports based only on accepted findings
- Immutable report versions
- PDF, DOCX, XLSX and CSV exports
- Evidence and scope associations
- Owner-private file catalog
- Authenticated preview and download
- Local persisted file storage under `STORAGE_LOCAL_DIR`

Object-storage/S3 support is not implemented. File records and bytes use the configured local storage backend.

### Providers and integrations

- Gemini chat and planning provider adapters
- Exa discovery
- Firecrawl approved-website crawling
- Safe HTTP website fetching
- Shared, read-only Instagram Business/Creator integration through Facebook Login
- Write-only, encrypted integration credentials
- Masked API responses and provider test history

Live provider success is not assumed until credentials, app permissions and an owner-authorized live test are present.

## Database operations

Active migration chain:

```text
backend/alembic_revision13
misa_alembic_version
r13_0001 ... r13_0013
```

The database doctor is read-only. It reports application namespace, migration revision and schema state. The migration command is explicit and does not run automatically at API startup.

```powershell
python -m app.cli db doctor
python -m app.cli db migrate --confirm-main-misa
python -m app.cli db doctor
```

Before a main database migration, use a native backup/restore rehearsal and explicit approval. Existing application-shaped schemas must be reviewed; MISA migrations do not automatically rename or overwrite unrelated records. The currently connected Hostinger database is documented in [Hostinger PostgreSQL operations](hostinger-postgresql-operations.md): the active revision was `r13_0012` when checked on 12 December 2026, so `r13_0013` remains pending until the required backup and restore-test evidence is recorded and the guarded migration runs.

### Temporary LinkedIn storage (14 December 2026)

Temporary local storage is enabled with seven-day expiry. PostgreSQL still controls account access and competitor ownership. See [storage, cleanup and migration](hostinger-postgresql-operations.md#temporary-linkedin-storage-14-december-2026).

## Current verification boundary

### Competitor Instagram account discovery (8 December 2026)

- The competitor Instagram action searches public Exa results using competitor name, website domain and location, filters to Instagram profile URLs, and presents any evidence as unverified suggestions.
- Users approve a suggested handle or reject suggestions and enter one manually. Only a saved handle is available to the Instagram collection form. Search failures and empty results retain the manual-entry path.
- The Web Crawler remains limited to explicitly approved competitor crawl URLs. This account discovery feature does not activate Meta or collect Instagram posts.
- Full frontend suite: 60 passed; final agent-focused suite: 14 passed. Relevant backend suites: 49 passed, with 5 focused tests passing after the audit-log fix. Production build passed with the existing `app.scss` budget warning (14.63 kB vs 14.00 kB).
- No live Exa search or Meta collection was performed; suggestion relevance and live Instagram access remain unverified.

### Competitor discovery update (7 December 2026)

- Added optional Global (worldwide) discovery across the UI, API validation, provider tier catalog and research geographic scope. The Exa query targets companies serving international markets. No database migration was needed because existing constraints already include `GLOBAL`.
- Fixed Exa custom-query-template API-key handling and Gemini discovery model normalization/key placement.
- Focused discovery/provider tests: 18 passed. Frontend production build passed with the existing `app.scss` budget warning (14.63 kB vs 14.00 kB).
- A PC live Exa/Gemini run completed successfully before the Global addition, returning five ranked recommendations. It ran LOCAL only; the live Global tier remains unverified.
- Full backend suite before the Global change: 181 passed, 18 skipped, 1 unrelated report-export failure because Windows Application Control blocked `lxml` during DOCX generation.
- See [Codex handoff, updated 8 December 2026](CODEX-HANDOFF-2026-12-07.md) for continuation steps and caveats.

Verified in this repository:

- Disposable SQLite migrations and API behavior
- Growth Profile validation, normalization, readiness and ownership/revision behavior (28 focused backend tests passed)
- Mocked and deterministic provider adapters
- Angular unit/component coverage and production builds
- Frontend production build after the Growth Profile update
- Browser flows against disposable local data
- Owner isolation and scope authorization
- Revision history, report snapshots and private file endpoints

Not claimed as verified:

- Every production PostgreSQL configuration
- SQL Server live migration compatibility beyond separately tested fixtures
- Live Gemini, Exa, Firecrawl or Meta behavior in the deployed environment
- Redis/Celery restart and multi-worker production reliability
- Backup, restore and disaster-recovery procedures for an actual deployment
- Object-storage delivery

Do not present skipped or mocked tests as successful live verification.

## Website Intelligence Explorer (13 December 2026)

The directory crawler opens a dedicated workspace. Each batch records URL approvals in PostgreSQL. Page content, links, history and Gemini reports are saved in website-explorer.sqlite3 under the backend storage directory. The workspace is scoped by owner, competitor and saved website. Changing the saved website opens a separate history. Skips are temporary. Interrupted batches can be retried after three minutes without progress. Profile updates require explicit review and can fill empty description, mission, vision, positioning and differentiator fields with verified quotes.

The full backend suite passed 212 tests with 18 skipped. All 62 frontend tests passed and the production build succeeded with the existing stylesheet budget warning. A live check on an approved Epicor page found 207 same-site URLs and 25 headings. Gemini returned two recommendations. Recursive batches and profile writes were tested on fixtures. In Brave, a signed-in Epicor run saved one approved page with 25 headings, left 206 links uncollected and showed zero failures. Monitoring stayed off.

### Original plan

13 December 2026. Start with one approved landing page. Save discovered links locally and require explicit selection and approval for each deeper batch. Use PostgreSQL for account, competitor and permission checks. Keep page history in local SQLite. Review Gemini suggestions against source quotes before updating a profile. See the [crawler plan](WEB-CRAWLER-REFINEMENT.md).

## Crawler follow-up

The backend suite passed 215 tests with 18 skipped. All 63 frontend tests passed. The production build passed with an existing stylesheet warning. Live checks used two previously approved URLs. Epicor yielded 212 same-site links and 25 headings. Winsoft yielded 14 links and 12 headings. Counts can change. Tests used simulated child pages, scheduled refreshes and profile writes. No live monitoring was enabled during testing. See [features and limits](WEB-CRAWLER-REFINEMENT.md).

## Website Intelligence on 14 December 2026

Company Contexts and Competitor Directory share Explorer with separate approvals and storage. Seven prompt templates cover link ranking, facts, both analysis modes, research gaps, comparison and changes. See [Website Intelligence Explorer](WEB-CRAWLER-REFINEMENT.md) for review semantics and limits. 218 backend tests passed, 18 skipped and 65 frontend tests passed. No schema migration.

Brave showed seven previously approved Compserv URLs, the comparison list and the existing Epicor history. Live Gemini tests used fictional company data for both analysis modes.

## Post Recommendations on 14 December 2026

Company Contexts now offers source selection and Gemini drafts for LinkedIn and Instagram. See the Website Intelligence guide for scope, source limits, local history and review. Gemini returned three drafts for each platform with fictional data. No posts were published.
