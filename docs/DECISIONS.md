# Revision 13 Project Decisions

## Confirmed

- Product name: **MISA**
- Frontend: Angular
- Backend: Python, FastAPI and a modular-monolith layout
- PostgreSQL: primary application-database target for new deployments
- Migration namespace: `misa_`
- Migration version table: `misa_alembic_version`
- Active migration chain: `backend/alembic_revision13`
- Separate migration and runtime database roles
- SQLite: disposable tests and persistent LangGraph checkpoints
- Owner-private data model: no organization, shared workspace or public signup
- Roles: Super Admin, Admin and User
- Super Admin account provisioning
- Company Context: owner-private and non-deleting for normal Users
- Growth Profile: owner-managed facts stored within Company Context and versioned with its revisions
- Growth Profile readiness is derived from target-customer and messaging completeness; missing proof, offers, social accounts or results are improvement gaps
- Customer proof is not usable in public content unless customer permission is recorded
- LangGraph: dynamic research planning and execution
- FastAPI background tasks: default local execution
- Celery/Redis: optional distributed execution
- Provider adapters: Gemini, Exa, Firecrawl and Instagram/Meta
- Local disk: implemented file-storage backend
- Write-only integration credentials: encrypted at rest and masked in API responses
- Source evidence: required for defensible research findings
- Report exports: PDF, DOCX, XLSX and CSV

## Security decisions

- The authenticated account is always the effective owner.
- Browser-supplied owner identities are rejected or ignored.
- Every protected read and mutation rechecks owner scope.
- Feature permissions supplement, but do not replace, ownership isolation.
- Cross-user access requires an explicit active scoped grant.
- External sources are approved before they are used as research scope.
- Crawler and website-fetch operations allow only public, validated addresses.
- Credential values and provider error bodies are not returned by normal APIs.
- Database migration commands require explicit operator confirmation.
- API startup does not perform schema migration automatically.

## Provider boundaries

- The deterministic-fake chat provider is development/test behavior only.
- Gemini planning/chat requires configured credentials and is adapter-labeled.
- Exa discovery requires an API key and remains a suggestion workflow.
- Firecrawl is available only for explicitly approved website sources.
- Instagram is read-only and shared only as application-wide integration input.
- Live provider configuration is not proof of live provider success.

## Open decisions

- Numeric provider budgets and freshness thresholds
- Long-term file/object-storage retention policy
- Whether Admin receives content write/delete permissions
- Production Redis/Celery operations design
- Final production database backup and disaster-recovery evidence
- Additional live database compatibility certification

## Website Intelligence Explorer plan

13 December 2026. Start with one approved landing page. Save discovered links locally and require explicit selection and approval for each deeper batch. Use PostgreSQL for account, competitor and permission checks. Keep page history in local SQLite. Review Gemini suggestions against source quotes before updating a profile. See the [crawler plan](WEB-CRAWLER-REFINEMENT.md).
