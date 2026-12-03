# Phase 5 Research Orchestration

## Status and scope

Phase 5 was verified for the deterministic fake provider, local FastAPI background-task execution, and a persistent SQLite LangGraph checkpointer. Generic Gemini and Firecrawl application-adapter probes are recorded in `docs/PROGRESS.md`; they do not establish end-to-end live research execution. SQL Server is the primary database, but live compatibility remains pending under Phase 1; optional PostgreSQL/MySQL compatibility is also unverified.

## Component boundaries

- `backend/app/api/v1/research.py` exposes owner-authorized job, iteration, control, approval, retry, review and agent-availability operations.
- `backend/app/modules/research/service.py` validates ownership and approved Company Context, competitor, source, geography and focus selections; it persists plans and serializes private job state.
- `planner.py` uses the configured Gemini provider when selected and available; it validates structured plans against registered agents, strict schemas and approved scope. The deterministic mock planner remains available. Gemini receives only the selected Company Context fields, approved source/competitor IDs, geography and focus.
- `registry.py` defines Reader, Crawler, Discover, Instagram, Social Post Analyst and Synthesizer contracts, availability, dependencies and retry/timeout metadata. The Research Center Crawler is available when Firecrawl is configured and fetches only approved public website sources. The Research Center Discover handler remains deterministic mock mode; live Exa search is available through the separate Competitor Discovery workflow. Instagram and Social Post Analyst remain conditional on their own integrations.
- `graph.py` dispatches only persisted registered tasks. Ready independent tasks may run in parallel; dependency edges gate later tasks such as synthesis. Approval interrupts and cooperative pause/stop checks occur at safe task boundaries.
- `execution.py` coordinates a job iteration with its graph invocation and saves terminal state. `checkpoint.py` uses the iteration UUID as the stable LangGraph thread ID and indexes snapshots for owner-authorized inspection.
- `tools.py` permits only schema-validated, read-only, scope-limited operations and records each execution; no unrestricted SQL, filesystem, or backend access is exposed.
- `backend/alembic_revision13/versions/r13_0006_research_orchestration.py` adds research records without altering earlier migration revisions.
- `frontend/src/app/features/research/` provides the Research Center and Details experience over the FastAPI API.
- `frontend/src/app/features/agents/` provides a user-facing catalog and standalone run form for agents with independent adapters.

The Agents page uses `GET /api/v1/research/agents` for availability and `POST /api/v1/research/agents/{agent_name}/run` to create and immediately start an owner-scoped, single-agent research job. Runs reuse the normal approved-scope checks and are reviewed in Research Details. Reader, Crawler, Discover and an authorized Instagram adapter can run independently. Crawler requires selected approved websites; Discover requires a Company Context and geographic tier. Social Post Analyst has no adapter, and Synthesizer requires upstream findings, so neither is offered as a standalone run. Standalone Discover output remains deterministic mock data.

The execution shape is selected from a validated plan, not a fixed sequence:

```text
request -> plan and validate -> dispatch ready registered tasks
                                  | independent tasks: parallel
                                  | dependencies/approval: wait
                                  v
                         persist findings and events
                                  v
                         synthesize -> user review
```

Reanalysis creates a new iteration and thread ID. Pause/resume uses the existing iteration checkpoint. Retry preserves earlier attempts and does not recreate completed task records. Stop is cooperative at a task boundary; an in-flight bounded adapter call is not claimed to be instantly interruptible.

## Persistence, ownership and checkpoint configuration

Research jobs, iterations, tasks, agent runs, events, findings, results, approvals, tool executions and checkpoint indexes are persisted in the application database with owner-scoped relationships and authorization checks. Graph checkpoint data is stored separately from business records.

The implemented checkpoint adapters are persistent SQLite and in-memory. The in-memory adapter is rejected in production; the tested configuration uses a separate SQLite file. The implementation does not assume a MySQL saver and does not yet include a PostgreSQL checkpointer adapter. Deployments must use and operate the configured durable checkpoint file appropriately; multi-worker production checkpoint-store reliability was not certified by the local tests.

The default execution mode uses FastAPI background tasks. The optional Celery/Redis delivery path exists but was not integration-tested. Do not treat Redis as the source of truth for research results or checkpoints.

## Provider and evidence boundary

The Reader and Synthesizer remain deterministic and do not claim model-generated analysis. The Research Center Crawler uses Firecrawl only for an explicitly selected approved website source, after local public-address validation; its response is size-bounded and provider errors are sanitized. The Research Center Discover handler is still marked simulated. Company Context is sent to Gemini only for a selected research job's plan or a bound chat's authorized Company Context tool call. Firecrawl receives the approved URL, not the private Company Context record.

## Verification

- Backend and migration suite at the time: 77 passed, 17 skipped. Live database and legacy PostgreSQL RLS cases were skipped.
- Angular suite: 15 passed across 5 files.
- Angular production build: succeeded with existing warning-budget overruns (initial bundle 681.00 kB; `app.scss` 14.12 kB).
- Disposable local browser workflow: scoped plan creation, parallel Reader tasks, dependent synthesis, simulated result review/acceptance, refresh persistence and a 390x844 responsive viewport.
- Backend control tests: owner isolation, tool authorization, scope rejection, optional/essential agent availability, approval, retry, checkpoint history, pause/resume without duplicate completed runs, and stop.

These results verify Phase 5 within the stated local/mock boundary only. They do not change the pending Phase 1 SQL Server verification status; optional PostgreSQL/MySQL compatibility is also unverified. Phase 6 progress is recorded below. Provider adapter unit tests use mocked HTTP; generic live provider probes are not an end-to-end live Research Center claim.

## Phase 6 — Structured findings, evidence and embeddings

Phase 6 adds a structured, evidence-bound layer to the Phase 5 findings pipeline without duplicating research execution or chatbot conversation logic:

- `backend/app/modules/research/findings.py` normalizes and categorizes agent drafts, validates source references against the approved job scope, persists evidence once per iteration, and associates it with findings.
- `backend/app/modules/research/finding_service.py` provides owner-scoped finding/evidence/conflict serialization, individual and preview-confirmed bulk review, conflict review history, and iteration comparison.
- `backend/app/modules/research/embeddings.py` defines provider-neutral embedding validation and a vector-store protocol. Embedding rows carry provider/model/version, dimensions, source hash, and owner/job/iteration/evidence scope. No production provider or vector-store adapter is configured.
- `backend/alembic_revision13/versions/r13_0007_structured_research_findings.py` is additive. The Phase 1 adoption baseline remains fixed at `r13_0001`.
- The Angular Research Details view exposes finding filters, provenance/evidence details, conflict review, preview-confirmed bulk review, and iteration comparison.

Deduplication is deliberately conservative: only normalized claims with matching evidence content are linked, and the original finding/evidence records remain available. Conflict detection requires stable claim identity and supporting excerpts; it records competing claims without selecting a winner. Legacy provider confidence is retained as reported metadata, while evidence confidence remains unknown/low where source authority or independent corroboration is unavailable. Comparison does not infer that a claim became outdated merely because it was not observed again.

## Phase 6 verification boundary

Phase 6 is **VERIFIED** within the local SQLite and deterministic-mock boundary:

- Backend suite at the time: **79 passed, 17 skipped**; live database and legacy PostgreSQL RLS cases were skipped, not passes.
- Angular suite: **19 passed across 5 files**.
- Angular production build: succeeded with warning-budget overruns (initial bundle **686.49 kB** versus **650 kB** warning budget; `app.scss` **14.12 kB** versus **14 kB** warning budget).
- Disposable authenticated Angular/FastAPI browser flow verified job creation/execution, finding search, evidence provenance, preview-confirmed bulk review, refresh persistence, reanalysis, iteration comparison, and conflict review. A synthetic conflict fixture was labeled as QA-only; findings were deterministic simulated output.
- The Research Details page had no horizontal overflow at a 390x844 viewport.
- No live embedding provider, production vector backend, or SQL Server compatibility is claimed. Firecrawl's generic application-adapter probe is documented above; end-to-end live Research Center execution remains unverified. Phase 1 verification remains pending.

## Phase 7 — Reports & Analysis and Files & Downloads

Reports are immutable, owner-scoped snapshots of accepted findings from one selected research iteration. `backend/app/modules/reports/service.py` validates job/iteration ownership, selected competitors against the job's approved scope, and every finding's accepted review status before generating a report. A report version records its content snapshot and associates generated files without exposing that snapshot in collection responses.

Exports are generated as PDF, DOCX, XLSX and CSV. The Files catalog combines owner-authorized Company Documents and Generated Reports; preview returns saved report content, while downloads resolve only server-generated storage keys and re-check the authenticated owner. No client-supplied filesystem path is accepted.

The additive `r13_0008` migration removes a historical SQL Server index-key-width incompatibility by adapting the old website-source URL column only while its legacy unique constraint exists, then restoring its full width after that constraint is removed. A URL hash supplies the new uniqueness key. This migration path has SQLite/unit coverage only; actual SQL Server execution remains unverified.

Phase 7 is **IN_PROGRESS**, not verified. The latest backend suite passed **92 tests** with **24 skipped**; the Angular suite passed **21 tests across 6 files**, and the production build succeeded with existing budget warnings. The authenticated browser flow passed for sign-in, report creation, second-version creation, saved snapshot/evidence preview, private PDF download, reload persistence, and a 390x844 viewport without horizontal overflow. Live SQL Server migration/export persistence remains outstanding. The UI/API do not claim SQL Server compatibility based on SQLite results.
