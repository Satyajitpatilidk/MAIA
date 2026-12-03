# Marketing Intelligence SaaS

For current application setup and PostgreSQL deployment, see [MISA setup](README-MISA.md). This README records the original architecture proposal.

A multi-tenant SaaS platform that lets an organization maintain its company context, discover and research competitors, analyze publicly accessible social content, and collaborate on research outputs in a shared workspace.

> **Status:** Proposed architecture baseline. Open decisions (see [Risks & Open Decisions](#risks--open-decisions)) should be validated with small proofs-of-concept before production implementation.

---

## Table of Contents

- [Features](#features)
- [Tech Stack](#tech-stack)
- [Architecture](#architecture)
- [Project Structure](#project-structure)
- [Data Model](#data-model)
- [Collaboration Design](#collaboration-design)
- [Research Job Lifecycle](#research-job-lifecycle)
- [Media & File Retention Policy](#media--file-retention-policy)
- [Security & Tenant Isolation](#security--tenant-isolation)
- [Reliability & Observability](#reliability--observability)
- [Getting Started](#getting-started)
- [Roadmap](#roadmap)
- [First Milestone: Acceptance Criteria](#first-milestone-acceptance-criteria)
- [Week 1 Build Plan (23–27 Nov 2026)](#week-1-build-plan-2327-nov-2026)
- [Risks & Open Decisions](#risks--open-decisions)
- [References](#references)

---

## Features

- **Organization & workspace management**: a user belongs to exactly one organization; workspaces are scoped to an organization with role-based access.
- **Company context**: company profiles, products, and uploaded source documents.
- **Competitor research**: competitor records, profiles, social accounts and posts, with source provenance.
- **AI research agents**: LangGraph-orchestrated workflows (Reader, Web Crawler, Discover, Instagram, and future agents).
- **Live workspace**: real-time job progress, notifications, presence, and workspace activity.
- **Collaborative editing**: concurrent editing of structured data and rich-text documents.
- **Version history**: revision snapshots for structured records and documents; restoring creates a *new* revision and never rewrites history.
- **Media handling**: competitor media is temporary by default; users can download it or explicitly save it to the workspace.

The initial target is a moderate workload of roughly **5–50 concurrent research jobs**. This is a planning assumption, not a capacity guarantee; worker counts and infrastructure must be load-tested.

---

## Tech Stack

| Layer | Technology | Responsibility |
|---|---|---|
| Frontend | Angular | UI, workspace, forms, dashboards, collaborative editor |
| API / Backend | Python + FastAPI | Auth, authorization, CRUD, agent request APIs, job management, WebSocket event gateway |
| Workflow | LangGraph | Agent routing, shared workflow state, checkpoints, conditional steps, human review |
| Background execution | Celery | Long-running research tasks in independently scalable workers |
| Primary database | PostgreSQL *(to be confirmed)* | Organizations, users, business records, jobs/results, document metadata, audit and revisions |
| Broker / cache | Redis | Celery broker, cache, transient event distribution (**not** a system of record) |
| Document collaboration | Yjs + compatible provider/server | Concurrent rich-text sync via CRDT |
| File / media storage | S3-compatible object storage | Owned uploads, generated files, temporary and explicitly saved media |
| Migrations | Alembic (with SQLAlchemy) | Version-controlled schema changes |

Next.js is not required for the current CRUD/API design.

---

## Architecture

The backend is a **modular monolith**: one Python codebase, with FastAPI and Celery running as separate processes that share domain/service code. A component should be split into its own service only when independent scaling, isolation, deployment cadence, or a concrete operational need justifies the added complexity.

```mermaid
flowchart LR
    UI[Angular App] -- HTTPS --> API[FastAPI]
    UI -- WebSocket --> API
    UI -- Yjs channel --> COLLAB[Yjs Provider / Server]
    API -- enqueue --> REDIS[(Redis)]
    REDIS --> WORKER[Celery Workers]
    WORKER --> LG[LangGraph Workflows]
    LG --> AGENTS[Reader / Crawler / Discover / Instagram]
    API --> PG[(PostgreSQL)]
    WORKER --> PG
    WORKER --> OBJ[(Object Storage)]
    API --> OBJ
    COLLAB --> PG
    WORKER -- progress events --> REDIS
    REDIS -- pub/sub --> API
```

---

## Project Structure

```text
backend/
├── app/
│   ├── main.py
│   ├── core/            # configuration, security, logging
│   ├── api/
│   │   ├── routes/      # auth, organizations, workspaces, companies, competitors, jobs
│   │   └── websocket/   # workspace event connections
│   ├── modules/
│   │   ├── organizations/
│   │   ├── users/
│   │   ├── workspaces/
│   │   ├── companies/
│   │   ├── competitors/
│   │   ├── social/
│   │   ├── research/
│   │   ├── documents/
│   │   ├── collaboration/
│   │   ├── media/
│   │   └── audit/
│   ├── agents/
│   │   ├── reader/
│   │   ├── crawler/
│   │   ├── discover/
│   │   └── instagram/
│   ├── workflows/       # LangGraph graphs and workflow state
│   ├── workers/         # Celery app and task definitions
│   ├── db/              # SQLAlchemy models, sessions, migrations
│   ├── integrations/    # external APIs and LLM providers
│   └── storage/         # object storage adapters
├── tests/
├── alembic/
└── requirements.txt
frontend/                # Angular application
```

---

## Data Model

| Domain | Suggested tables / records | Notes |
|---|---|---|
| Identity & tenancy | `organizations`, `users`, `organization_members`, `invitations` | Unique constraint on `organization_members.user_id` enforces one organization per user |
| Workspace | `workspaces`, `workspace_members`, roles/permissions | Workspaces belong to an organization; default visibility must be decided |
| Company context | `companies`, `company_products`, `company_documents` | Structured fields kept separate from uploaded files and extracted text |
| Competitor research | `competitors`, `competitor_profiles`, `social_accounts`, `social_posts` | Store source IDs/URLs and collection timestamps; scope to an organization |
| AI analysis | `post_analyses`, `analysis_artifacts`, `embeddings` | Separate from original media; store model/version/provenance |
| Jobs & agents | `research_jobs`, `agent_runs`, `job_events`, `workflow_checkpoints`, `research_results` | Durable job state; Redis is never the only record |
| Documents | `collaborative_documents`, `document_updates`, `document_snapshots` | Persist updates and immutable snapshots; define compaction and retention |
| Structured revisions | `entity_versions`, `audit_logs` | Editor, timestamp, revision number, changed fields, restorable snapshot |
| Media & files | `media_assets`, `uploaded_files`, `generated_files` | Object keys/metadata in PostgreSQL; binaries in object storage |

---

## Collaboration Design

**Workspace events.** FastAPI WebSockets carry job progress, notifications, presence, and activity. Every connection is authenticated and authorized for its organization/workspace before joining a channel. Redis Pub/Sub distributes transient events across API instances, but important events are persisted first; on reconnect, Angular fetches the latest durable state.

**Structured data.** Standard CRUD over PostgreSQL transactions with **optimistic concurrency**: each editable record has a `version`, and updates must send the version they last read. A stale version returns a conflict response showing the latest value and the user's attempted value. Non-overlapping field merges are allowed only under explicit, tested rules. Same-field conflicts prompt the user; there is no silent last-write-wins.

**Rich-text documents.** Yjs/CRDT with an Angular-compatible editor (e.g. ProseMirror/Tiptap). A Yjs-compatible server/provider handles sync; FastAPI keeps authentication, document authorization, metadata, and business APIs. Angular compatibility, persistence, reconnection, scaling, and security must be tested before assuming any Python WebSocket provider is production-ready.

**Version history.** Structured records use revision snapshots plus audit events. Collaborative documents persist CRDT updates and periodically create immutable snapshots or named revisions. **Restoring creates a new revision**; later revisions are never erased. Snapshot frequency, retention, author attribution, and restore permissions are still to be defined.

---

## Research Job Lifecycle

1. Angular submits a research request to FastAPI.
2. FastAPI authenticates the user, verifies organization/workspace permissions, validates input, and creates a durable `research_jobs` row.
3. FastAPI enqueues a Celery task with a job ID and minimal trusted context.
4. A Celery worker starts the appropriate LangGraph workflow.
5. LangGraph coordinates Reader, Web Crawler, Discover, Instagram, and future agent modules.
6. Agents write durable progress/results through backend services; temporary media is processed under its retention policy.
7. FastAPI/worker publishes progress events; Redis distributes transient notifications to connected API instances.
8. Angular shows progress and recovers by fetching the durable job record after reconnect.
9. On completion, failure, or cancellation, the final status, outputs, error details, and usage information are persisted.

---

## Media & File Retention Policy

| Asset type | Default handling | Retention |
|---|---|---|
| Competitor media used for analysis | Fetch/process temporarily when access and platform terms permit | Delete after processing or after a short configured TTL |
| Competitor media downloaded by a user | Deliver a permitted download to the user's device | No permanent SaaS copy unless the user also chooses Save |
| Competitor media saved to workspace | Copy to organization-scoped storage only after explicit user action | Until the user deletes it or a retention policy expires |
| Customer-uploaded company documents | Organization-scoped object storage; extract text/metadata as needed | Per customer/workspace policy |
| Generated reports and exports | Generated-files storage | Configurable retention and deletion |
| AI analysis and embeddings | Structured output and provenance in PostgreSQL/vector storage | Independent of original media retention, subject to source rights and data policy |

A source URL or API response does **not** automatically grant permission to download or retain its media. Implement platform-specific permission checks and terms review. Use private buckets and short-lived signed URLs, and clean up temporary files on success, failure, cancellation, and timeout, with a scheduled cleanup as a backstop.

---

## Security & Tenant Isolation

- Every organization-owned record carries an `organization_id` or is reachable only through an organization-scoped parent.
- Enforce authorization in FastAPI for every operation; never rely on Angular hiding controls.
- Use PostgreSQL Row-Level Security as defense in depth where appropriate (privileged roles and table owners can bypass policies, so configure application roles carefully).
- Authorize WebSocket rooms and Yjs document rooms at connection time and on token/session expiry.
- Never trust a browser-supplied `organization_id` for sensitive operations; derive tenant context from the authenticated user.
- Pass verified tenant/user context into background jobs and re-check permissions for sensitive actions.
- Keep object storage private; scope object keys by organization and validate ownership before issuing signed URLs.
- Record important actions in audit logs and protect secrets and external API credentials.

---

## Reliability & Observability

- Make Celery tasks idempotent; use unique job/task keys and database constraints to prevent duplicate side effects.
- Use bounded retries, timeouts, exponential backoff, and dead-letter/failure handling per integration.
- Split worker pools by workload only when measurements justify it (e.g. I/O-heavy crawling vs. CPU/GPU-heavy media processing).
- 50 concurrent jobs does not mean 50 workers; load-test with realistic API latency, LLM rate limits, media size, and task duration.
- Persist important job events; treat Redis Pub/Sub as transient delivery, not history.
- Track request IDs, job IDs, organization IDs, agent run IDs, duration, retries, token/API usage, and failure reasons.
- Add health checks, structured logs, metrics, alerts, database backups, and restore tests.

---

## Getting Started

> The repository is at the foundation stage. The commands below follow the planned layout and tooling; adjust paths and names as the code lands.

### Prerequisites

- Python 3.11+ (confirm the version you standardize on)
- Node.js and the Angular CLI
- PostgreSQL
- Redis

### Configuration

Copy the example environment file and fill in your values:

```bash
cp .env.example .env
```

Configuration is validated at startup. Never commit real secrets or external API credentials.

### Backend

```bash
cd backend
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

alembic upgrade head               # apply database migrations
uvicorn app.main:app --reload      # start the API
```

### Background worker

```bash
cd backend
celery -A app.workers.celery_app worker --loglevel=info
```

Make sure Redis is running before starting the worker.

### Frontend

```bash
cd frontend
npm install
ng serve
```

### Tests

```bash
cd backend
pytest
```

---

## Roadmap

| Phase | Deliverables |
|---|---|
| 1. Foundation | Repository, configuration, FastAPI, Angular shell, PostgreSQL, SQLAlchemy, Alembic, authentication, organization membership |
| 2. Core SaaS data | Workspaces, roles, company profiles, competitor records, CRUD APIs, tenant-scoped authorization, audit events |
| 3. Research execution | Celery + Redis, durable job records, one simple LangGraph workflow, job status, retry/cancellation |
| 4. Research agents | Reader, Crawler, Discover, Instagram modules behind clear interfaces; platform permission and provenance validation |
| 5. Live workspace | FastAPI WebSockets, workspace events, presence, reconnect/recovery, live dashboard |
| 6. Collaborative editing | Yjs editor/provider prototype, document authorization, persistence, snapshots, version comparison, restore |
| 7. Media and files | Object storage, upload/download, temporary-media lifecycle, explicit Save-to-Workspace, cleanup, signed URLs |
| 8. Production readiness | Tenant isolation tests, load tests, monitoring, backups, security review, deployment automation |

---

## First Milestone: Acceptance Criteria

- [ ] A user can sign in and is associated with exactly one organization.
- [ ] A user from Organization A cannot read or modify Organization B's records.
- [ ] Organization members can access only workspaces permitted by their roles.
- [ ] Company and competitor CRUD endpoints work with tenant authorization.
- [ ] Two users editing different fields do not overwrite each other.
- [ ] Two users editing the same field receive a clear conflict response.
- [ ] A research job is recorded durably before background execution begins.
- [ ] Angular can display job status and recover it after disconnecting.
- [ ] Temporary competitor media is cleaned up, while explicit workspace saves remain accessible to authorized members.
- [ ] A collaborative document can be edited by two users, persisted, and restored to an earlier revision (proof-of-concept).

---

## Week 1 Build Plan (23–27 Nov 2026)

This is a foundation and validation week, not a promise of production completeness. Yjs and media retention are spikes/design tasks this week; hardening comes later.

| Day | Focus |
|---|---|
| Monday | Scope, architecture, repository, local environment, PostgreSQL connection |
| Tuesday | Identity, organization tenancy, workspace schema, access-control tests |
| Wednesday | Company/competitor data model, CRUD APIs, Angular shell |
| Thursday | Celery + Redis, LangGraph workflow skeleton, durable job status |
| Friday | WebSocket proof-of-concept, structured edit conflicts, Yjs spike, weekly review |

---

## Risks & Open Decisions

| Risk / decision | Why it matters | Next action |
|---|---|---|
| Primary database choice | PostgreSQL is recommended but needs confirmation (e.g. if existing SQL Server code must be reused) | Confirm before implementation |
| Yjs server/provider | Angular compatibility, persistence, and scaling vary by implementation | Two-browser proof-of-concept; test reconnect and snapshot restore |
| Structured form conflicts | Same-field concurrent edits can overwrite user work | Version-based optimistic concurrency with explicit conflict UI |
| Workspace visibility | Organization membership does not decide whether every member sees every workspace | Define workspace roles and default visibility before finalizing schema/API |
| Version retention | Snapshots and update logs can grow significantly | Define snapshot cadence, compaction, and retention limits |
| Platform media rights | API access may not permit arbitrary downloads or long-term retention | Review each platform's permissions and terms before enabling save/download |
| 50-job capacity | LLM limits and third-party crawling may dominate throughput | Benchmark representative jobs; add per-tenant quotas and worker pools |
| Vector search | Embeddings may not need a separate vector database initially | Evaluate PostgreSQL + pgvector against expected volume |

---

## References

- [Angular](https://angular.dev/)
- [FastAPI WebSockets](https://fastapi.tiangolo.com/advanced/websockets/)
- [SQLAlchemy](https://docs.sqlalchemy.org/)
- [Alembic](https://alembic.sqlalchemy.org/)
- [PostgreSQL Row Security](https://www.postgresql.org/docs/current/ddl-rowsecurity.html)
- [Redis](https://redis.io/docs/latest/)
- [Celery](https://docs.celeryq.dev/)
- [LangGraph](https://docs.langchain.com/oss/python/langgraph/overview)
- [Yjs](https://docs.yjs.dev/)
- [pycrdt-websocket](https://y-crdt.github.io/pycrdt-websocket/)
- [Tiptap collaboration (Hocuspocus)](https://tiptap.dev/docs/hocuspocus/introduction)

---

## License

To be decided. Add a `LICENSE` file before making the repository public.
