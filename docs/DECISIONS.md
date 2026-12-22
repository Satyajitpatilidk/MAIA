# Revision 13 Project Decisions

## Geo Locator · 17 December 2026

Geo Locator will use database-neutral SQLAlchemy models and the active Revision 13 Alembic chain targeting PostgreSQL, with SQLite for isolated tests. Project-wide database migration and changes to existing database compatibility remain separate work. Geo Locator introduces no SQL Server-specific dependencies.

## Opportunity Intelligence · 15 December 2026

Use the [implementation plan](OPPORTUNITY-INTELLIGENCE.md) as the delivery checklist. Keep opportunity discovery separate from competitor discovery. The first increment uses one versioned configuration per owned company and one lead per provider content ID within that company. Use the authenticated API, opt-in read-only providers and explicit coverage warnings. AI source suggestions require user action. Keep the lexical baseline when optional evidence-checked AI analysis is disabled. Store campaign snapshots and run checkpoints separately in r13_0015. Bind approval to the sender, lead, message and evidence. Publishing and recurring deployment are disabled until configured. Run reports aggregate discovery data independently because the existing research report schema requires a real research job and iteration.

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

## Brand Intelligence · 16 December 2026

Extend Post Recommendations with a separate approved-profile mode and preserve evidence-only drafts. Store multiple private brands per Company Context. Keep customer Markdown and media in local private storage with owner-scoped metadata in the main application database. Approval creates a snapshot. Only the current approved version can drive new ideas. Editing creates a draft. Generation records the reference version and hash.

Use separate versioned analyzer, LinkedIn and Instagram prompts. Treat uploads and profiles as data. Full visuals supply captions and engagement. Quantize only a user-confirmed content region. Use FFmpeg for probing and sampling. Exclude audio. Keep claim verification and current customer proof permissions independent of profile approval. Require human review before public-copy export. See [Brand Intelligence](BRAND-INTELLIGENCE.md).

## Post Recommendations workspace, 16 December 2026

Post Recommendations has its own sidebar entry below Opportunity Intelligence and a dedicated /post-recommendations route. The Company Context and Web Crawler shortcuts pass the company ID. Resolve it against the signed-in account’s companies and keep drafts and evidence separate when switching.

Use the label Company Style Guide. Use the selected company name automatically on the first save or upload. Opening the page must never create a record. Retain existing guides and the older source-based workflow under Other drafts and source tools. Keep LinkedIn and Instagram as separate creative choices.

## 18 December 2026 — Confirm sensitive account changes in place

After ten minutes, a signed-in Super Admin can confirm their current password inside the account dialog. Keep the form in memory. Retry the submitted action only after the server returns a successful verification for that session. Back to form cancels the retry. Incorrect passwords count toward the normal authentication throttle.

Verification lasts ten minutes on that session only. It does not extend the login expiry or restore a revoked session. A full sign-in is still required if the session has ended. An identity confirmation event records the actor, timestamp and a keyed session fingerprint. Never log the password or bearer token.
