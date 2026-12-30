# MISA

MISA is a marketing intelligence application for private, owner-scoped research. It combines Company Context, competitor discovery, conversational analysis, research execution, structured findings, reports, files, administration and a responsive Angular interface.

This repository is the current implementation. For deployment and environment setup, start with [README-MISA.md](README-MISA.md). For current status and open items, see [docs/PROGRESS.md](docs/PROGRESS.md); for decisions, see [docs/DECISIONS.md](docs/DECISIONS.md).

## Current capabilities

- Provisioned Super Admin, Admin and User accounts with single-use temporary passwords, revocable sessions and permission-gated landing (`WorkspaceAccess`, `7b7527ea`) — Admins land only on permitted pages; no new permissions added
- Multiple owner-private Company Context records
- Products, audiences, locations, sources, documents and revision history
- Competitor directory and evidence-backed discovery sessions
- Opportunity Intelligence (browser-only mode defaults to `True`, pausing API collection/publishing and platform account verification while keeping Disconnect working; `6d1f88ee`)
- Post Recommendations, Brand Studio, Style Guides and Our Posts (`r13_0016`, `r13_0019`)
- Geo Locator and Traffic Intelligence (`r13_0017`, `r13_0018`)
- Provider-neutral chat with Gemini and deterministic-fake modes
- LangGraph research plans, independent agents, findings, evidence and reanalysis
- PDF, DOCX, XLSX and CSV report exports
- Owner-scoped file catalog, preview and download
- Profiles, notifications, audit events, API key selection management (`r13_0021`) and integration administration
- Shared read-only Instagram integration through Facebook Login
- Responsive Angular UI (Steps 1–7 complete): 3 light and 3 dark styles plus System mode, shared unsaved-changes guard and account-isolated questionnaire drafts

## Architecture

```text
Angular 22
    |
    | HTTP / SSE
    v
FastAPI API
    |
    +--> PostgreSQL application database
    +--> Local owner-scoped file storage
    +--> SQLite LangGraph checkpoint file
    +--> Optional Redis / Celery background execution
    +--> Provider adapters: Gemini, Exa, Firecrawl, Meta
```

The backend is a modular monolith. FastAPI serves the authenticated API and user interface; domain modules own identity, Company Context, competitors, chat, research, reports, administration and integrations. Research can run as FastAPI background tasks for local/simple deployments or through Celery for distributed execution.

## Repository layout

```text
backend/
  app/
    api/v1/             FastAPI routes and request/response schemas
    core/               Settings, authentication and request context
    db/                 SQLAlchemy engines and Revision 13 metadata
    modules/            Product domain modules and provider adapters
    workers/            Celery worker entry points
  alembic_revision13/   Active Revision 13 migration chain
  scripts/              Database and Windows operations helpers
  tests/                Backend unit and integration tests

frontend/
  src/app/
    core/               API and shared application services
    features/           Company Context, competitors, chat, research, reports and admin

docs/                   Architecture, decisions and operational records
```

## Core workflow

1. A Super Admin provisions an account and assigns feature permissions.
2. The User creates and manages owner-private Company Context records.
3. Competitors and sources are discovered or entered and reviewed.
4. Chat or research uses only approved Company Context, competitor and source scope.
5. Research agents produce structured findings linked to persisted evidence.
6. Accepted findings are combined into immutable report versions.
7. Generated files and saved documents are exposed only through owner-authorized endpoints.

## Database policy

> [!IMPORTANT]
> **Confirmed database decision (30 December 2026):** **PostgreSQL is primary**, **SQL Server is legacy/compatibility**, and **MySQL is not supported**. Earlier **SQL Server-only** and **MySQL** statements are **superseded**. See [docs/DECISIONS.md](docs/DECISIONS.md).

PostgreSQL is the active application-database target for new deployments in the current code and setup docs. The migration role uses `DATABASE_URL`; the API and worker use the restricted `APP_DATABASE_URL`.

SQLite is used for disposable automated tests and as the implemented persistent LangGraph checkpoint adapter. It is not the production application database. SQL Server support is implemented for legacy/compatibility operations, but it is not the setup documented as the PostgreSQL deployment target. MySQL is not supported.

Migrations are controlled through `backend/alembic_revision13` (current source head: `r13_0021`) and the `misa_` namespace. Startup does not migrate the database automatically.

## Local development

Requirements:

- Python 3.12
- Node.js 22.22.3 or a compatible supported version
- PostgreSQL
- Angular 22
- Redis only for Celery delivery

```powershell
# From backend
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.lock

# Copy .env.example to .env and configure the database and signing secrets
python -m app.cli db doctor
python -m app.cli db migrate --confirm-main-misa
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

```powershell
# From frontend
npm ci
npm start
```

The frontend development origin is `http://localhost:4200`. The API defaults to `http://localhost:8000/api/v1`.

## Verification

Tests use disposable SQLite unless a live database suite is explicitly configured. Provider integrations use deterministic or mocked implementations unless owner-supplied credentials and live provider verification are present.

Do not interpret mocked/provider-unit tests as a claim that an external service, live database migration or production queue deployment has been verified.
