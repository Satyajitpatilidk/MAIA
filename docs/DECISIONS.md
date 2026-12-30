# Revision 13 Project Decisions

> [!IMPORTANT]
> **Confirmed database decision (30 December 2026).**
> **PostgreSQL is primary** and **SQL Server is legacy/compatibility**. **MySQL is not supported.** Verified in code: `backend/app/core/config.py:177-178,343-344` rejects any `DATABASE_TYPE` other than `postgresql` or `sqlserver`, `backend/tests/test_database_config.py:31` asserts `mysql://` URLs fail validation, and `backend/app/modules/research/checkpoint.py:52` states MySQL is not a supported saver. *(Note: residual MySQL dialect branches, `PyMySQL` in `requirements.txt`/`requirements.lock`, test fixtures and scripts still exist in the repo from earlier compatibility work and are retained unremoved pending any separate cleanup.)* Earlier **SQL Server-only** and **PostgreSQL or MySQL** statements are **superseded** (history preserved).

## 30 December 2026 — Browser-only mode default (`6d1f88ee`)

`OPPORTUNITY_BROWSER_ONLY` defaults to `True` in `backend/app/core/config.py`. In browser-only mode, platform account verification/connect is blocked (`HTTP 409` on the API; **Verify & connect** disabled in the UI with `"Account verification is paused in browser-only mode."`), scheduled API discovery cannot be enabled or resumed, and API publishing is paused. **Disconnect** remains available for existing connections so drafts tied to a disconnected sender can still be cleared.

## 29–30 December 2026 — Questionnaire draft storage boundaries (`89001850`, `1ea7e12d`, `51ac1683`)

Questionnaire drafts are scoped in `sessionStorage` under `misa.account/<encodedUserId>/misa.style.*` through `AccountStorage` (`frontend/src/app/core/account-storage.ts`):

- Legacy unowned `misa.style.*` keys are purged on startup.
- On **session expiry** (`identify(null)`), drafts remain stored under the previous account prefix so the **same account** recovers them after signing back in.
- On **sign-in by a different account** (`identify(newUserId)`), questionnaire drafts belonging to any other account are removed.
- On **explicit sign out** (`signOut()`), all questionnaire drafts are removed.

Automated storage boundary tests exist (`account-storage.spec.ts`), and headless Chrome verification on a fresh isolated SQLite DB passed all 3 scenarios on 30 December 2026 (see [PROGRESS.md](PROGRESS.md)).

## 28 December 2026 — Permission-gated landing and navigation (`7b7527ea`)

Workspace landing and navigation are gated by effective page permissions via `WorkspaceAccess` (`frontend/src/app/core/workspace-access.ts`). Admins land only on permitted pages; `/admin` opens for `SUPER_ADMIN`, or for `ADMIN` only with at least one of `admin.users:read`, `admin.monitoring:read`, `admin.audit:read`, `admin.security:read`, or `admin.security:activity`. No new permissions were added.

## 26–28 December 2026 — Frontend UI baseline (Steps 1–7)

- Three light styles (`classic`/Lavender, `sand`/Peach, `mint`/Cyan) and three dark styles (`midnight`/Midnight, `graphite`/Graphite, `black`/Black) plus `system` mode following OS preference (`frontend/src/_design.scss`, `frontend/src/app/app.html`).
- Shared unsaved-changes guard (`frontend/src/app/core/unsaved.ts`, route `canDeactivate: [leaveEditor]`) protecting workspace editors and dialog exits across navigation, switches and tab/window unload.
- Step 7 redesigns implemented for Administration (`1674557f`), Research Center (`8ae103a6`, plus background-refresh and retry fixes `7f0d15f3`, `25b4999c`, `7e82cddf`, `ae81a2dc`) and Opportunity Intelligence (`7656735a`). Supersedes the "design proposals only" status in [../frontend/STEP7-PLANS.md](../frontend/STEP7-PLANS.md).

## 19 December 2026 — API key selection management (`r13_0021`)

Implemented additive migration `r13_0021_keys.py` (`misa_credential_selections`) and Super Admin key-selection workflow documented in [API-KEYS.md](API-KEYS.md). Supersedes the "Proposed implementation" label in Section 30 of [Marketing_Intelligence_SaaS_Project_Decision_Log_Revision_13.md](Marketing_Intelligence_SaaS_Project_Decision_Log_Revision_13.md).

## Geo Locator · 17 December 2026

Geo Locator will use database-neutral SQLAlchemy models and the active Revision 13 Alembic chain targeting PostgreSQL, with SQLite for isolated tests. Project-wide database migration and changes to existing database compatibility remain separate work. Geo Locator introduces no SQL Server-specific dependencies.

## Opportunity Intelligence · 15 December 2026

Use the [implementation plan](OPPORTUNITY-INTELLIGENCE.md) as the delivery checklist. Keep opportunity discovery separate from competitor discovery. The first increment uses one versioned configuration per owned company and one lead per provider content ID within that company. Use the authenticated API, opt-in read-only providers and explicit coverage warnings. AI source suggestions require user action. Keep the lexical baseline when optional evidence-checked AI analysis is disabled. Store campaign snapshots and run checkpoints separately in r13_0015. Bind approval to the sender, lead, message and evidence. Publishing and recurring deployment are disabled until configured. Run reports aggregate discovery data independently because the existing research report schema requires a real research job and iteration.

## Confirmed

- Product name: **MISA**
- Frontend: Angular
- Backend: Python, FastAPI and a modular-monolith layout
- PostgreSQL: primary application-database target for new deployments *(confirmed 30 December 2026; SQL Server is legacy/compatibility; MySQL is not supported — earlier SQL Server-only and MySQL statements are superseded)*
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

- Manual browser check of questionnaire draft lifecycle (expiry recovery, different-account purge, sign-out purge)
- PostgreSQL testing (live/disposable PostgreSQL test runs)
- Build-tool `npm audit` findings *(reported; triage/resolution pending)*
- Frontend initial bundle warning (`656.85 kB` reported vs `650 kB` warning / `700 kB` error limit)
- Stacked old styles cleanup (`frontend/src/styles.scss` layered alongside `_design.scss`, `_controls.scss`, `_table-cards.scss`)
- Optional cleanup of residual MySQL dialect branches, `PyMySQL` dependency, scripts and test fixtures (separate code task; runtime already rejects MySQL)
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
