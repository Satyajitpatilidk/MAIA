# Codex handoff — MISA

**Updated:** 19 December 2026

**Workspace:** `C:\Users\sp222\Desktop\marketing-intelligence-saas-phase2`

## Role scopes acceptance, 19 December 2026

See the [role acceptance evidence and rollback checklist](ROLE-SCOPES-PLAN.md) and the [route inventory](ROLE-ROUTE-INVENTORY.md). The working tree is based on `ver-2` commit `a2445061` and schema `r13_0021`. No deployment was made. Live Super Admin checks and a read-only PostgreSQL inventory confirmed protected stage, revision r13_0021, no overrides or grants and 21 prospective Admin additions. Live Admin and User navigation was verified on 20 December. Hosted rollout remains pending. Start with `ROLE_ROLLOUT=protected` and an empty `ROLE_DELEGATED_ACTIONS`. Review the SA access preview before broadening Admin defaults or enabling individual delegation. No additional schema migration is needed.

The 19 December 2026 baseline passed 485 backend tests and 147 Angular tests with 18 backend skips. A separate MySQL 8.0.46 run passed all eight selected cases, including seven previously skipped integration checks and one previously passing URL guard. Eleven backend checks remain pending, three for PostgreSQL and eight for SQL Server. The focused role and route suite passed all 11 tests locally. The production build succeeded with size warnings for the initial bundle, app stylesheet and research stylesheet. Chromium passed four isolated logins, ownership and navigation checks, create-only onboarding, keyboard focus, narrow layout, permission revocation, role change and session expiry. The later Super Admin verification used the already running local API and frontend.

### Navigation recovery, 20 December 2026

In Brave a temporary database error left Administration hidden even though the profile showed Super Admin. Workspace navigation, company list and preference reads now retry once after 750 ms on HTTP 503. A login change discards old results and cancels retries. No writes are replayed. The live Super Admin directory loaded on recheck. PostgreSQL reported revision r13_0021 and only Super Admin sessions. The underlying cause of the intermittent database error remains unconfirmed.

All 149 Angular tests passed. The production build succeeded with three size warnings. Four disposable browser accounts passed the role suite again, including session expiry, role changes, ownership, navigation and create-only onboarding. The later live session checks are recorded below.

### Temporary password verification, 20 December 2026

Brave showed the User profile with personal usage and sessions and no Administration menu. The Admin directory showed only test1 and offered Users, Monitoring and Audit. Super Admin could review both accounts. The live audit confirmed that test1 and test2 completed setup and signed in. The old directory continued to show Reset required and zero sessions until manually refreshed. No live passwords were changed by the verifier.

The directory now refreshes on focus or returning to a visible tab. While the current page includes pending credentials, it also checks every 30 seconds while visible. Creation, confirmation and credential delivery forms are excluded from background refresh. Pending means a temporary password has been issued and awaits first use. Setup started means the password has been consumed. Established means the personal password has been saved. Reset required indicates the account needs another issuance. If the issuer needs to reconfirm identity during PDF delivery, only the download is retried within its original delivery window.

Verification passed 25 backend identity and role tests, 150 Angular tests, and the production build with three size warnings. The isolated Chromium suite reproduced the stale status before the fix and passed afterward. It covered generation, PDF download, initial sign-in, personal password setup, status refresh, reset, invalidation of the prior session and replacement sign-in.

## API keys and integrations

Proposed implementation, 19 December 2026. The Super Admin (SA) should be able to identify the credential a feature actually uses, test it and change it safely. The six phases below describe future work. The cause of the reported Instagram failures remains unverified.

### 1. Trace each credential to its consumer

Start in backend/app/api/v1/admin.py and modules/integrations/instagram.py. The status endpoint prefers Facebook Login when a default connection exists. The Graph test passes no connection and checks the environment instead. Reproduce both paths with distinct test accounts before changing them.

Map each feature to its provider, account, required settings and worker. Cover Instagram insights and Business Discovery, Gemini and OpenAI consumers, search and IPinfo. Treat local GeoLite files as data with a version date. Keep database passwords, signing secrets and the vault encryption key outside this screen.

Record the effective source per feature. A configured key may be unused, and an active key may be unverified. Preserve existing precedence until an SA explicitly switches it. Pass this phase when fixtures show what each caller uses with one, both or neither source configured.

### 2. Unify selection and storage

Give FastAPI requests, background jobs and connection tests one credential resolver. Support environment, encrypted managed credentials and Facebook Login where applicable. Resolve the account and credential together. An explicitly disabled or unavailable source must stop the operation and explain why. Never switch accounts silently.

Reuse encrypted connection records. Add versioned candidate records and one active selection per integration and scope through an additive Alembic migration. Store source, revision, verification time and sanitized health separately from ciphertext. Leave environment secrets in place. Test migration and rollback on disposable PostgreSQL and SQLite databases.

Keep .env editable by operators. The dashboard selects a source and never rewrites the file. Restart the API and workers after environment changes because settings are cached. Show the loaded version and warn about inconsistent workers. A managed override remains selected until explicitly changed.

### Safe changes in Administration

### 3. Protect replacement and recovery

Under /api/v1/admin, expose a masked inventory, active test, candidate test, activate, disable and rollback actions. Require SA authorization in FastAPI on every route and recent identity confirmation for sensitive changes. Admins may see aggregate availability only. Users retain normal feature access. Deny direct credential requests from both roles.

Accept a replacement once over HTTPS. Validate provider, expected account and required capabilities with a low-cost read. Bind the result to the candidate version and expire stale tests. A simulated test cannot qualify a real credential. Keep the working credential on failure, timeout, cancellation or an outdated revision.

Switch atomically after confirmation. Invalidate worker caches and verify the new selection from a real consumer. Allow explicit rollback to a still-valid previous version within a short retention window. Purge discarded secrets. Follow [OWASP secrets guidance](https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html) and audit actor, time, action, source, revision and outcome. Exclude values from responses, URLs, logs, analytics and browser storage.

### 4. Build the Super Admin screen

Add API Keys & Integrations to Angular Administration. Show provider, feature, account, selected source, masked identifier, last successful check, expiry and usage when reported. Distinguish unknown, stale, healthy, disabled, invalid, permission denied and rate limited with text and icons. Never infer health from presence alone.

Offer Test active, Replace, Switch source, Disable and View history. Label environment tests separately. Preview the affected features and account before activation. Require an explicit confirmation for an account change. Show the previous and proposed sources together without revealing either credential.

Support Tab, Enter and Escape, visible focus, focus restoration, announced results and inline errors. Clear secret fields on close. Test narrow screens, keyboard navigation, session expiry during confirmation and duplicate submissions. A failed action must preserve the current selection.

### Instagram recovery and release

### 5. Diagnose Meta failures before renewal

Facebook Login already exchanges a user token and stores a [Page token](https://www.postman.com/meta/instagram/http-request/23987686-78137ba3-2f22-4f9d-a67d-b594e7c1df01). The code can copy the user expiry to the Page record. Treat inherited dates as unverified. Use [Meta token diagnostics](https://developers.facebook.com/docs/facebook-login/guides/%20access-tokens/debugging/) on the selected token where allowed. Record validity, type, app, scopes, token expiry and data access expiry separately. Show unknown when unavailable.

Verify the linked Instagram account. Test profile, media, insights and Business Discovery independently. Preserve sanitized error codes and subcodes. Error 190 alone cannot establish the cause. Show Renew only for a supported exchange with valid authorization. Use Reconnect for expired or revoked access, Review permissions for missing grants and Replace for manual tokens.

Bind OAuth state to the initiating SA session, enforce short expiry and single use, and verify the returned account before switching. Keep the current connection if consent is cancelled. Evaluate System User access separately only after confirming asset eligibility and feature support.

### 6. Monitor, verify and release

Schedule one bounded health check per integration across workers. Alert the SA once at 14, 7, 3 and 1 days before known expiry and on invalidation. Follow [Meta rate limits](https://developers.facebook.com/docs/graph-api/overview/rate-limiting?locale=en_US). Use reported usage and retry delays, back off with jitter and cache duplicate reads within the same account and permission scope. Quota exhaustion must never trigger rotation.

Automate role and session checks, secret redaction, conflicting sources, concurrent switches, disabled credentials, stale workers and rollback. Simulate valid Page tokens past user expiry, revoked access, missing scopes, throttling and network outages. Assert that tests and feature calls select the same credential.

Release read-only inventory first. Compare it with existing calls, then enable changes one provider at a time. Verify an authorized test account end to end before production activation. Stop on any account mismatch, leakage or unexpected failures. Freeze changes, restore a verified selection and recheck workers. Record results and outstanding provider limitations in the handoff.

## Account security and onboarding

Super Admins can create a User or Admin in Administration → Users. MISA generates a single-use password valid for 24 hours by default. The administrator can choose 1, 6, 12 or 48 hours instead. Save the credentials before closing the window. Send a protected PDF and its opening password through separate channels.

### First sign-in

The temporary password works once. The recipient has up to ten minutes to set a personal password before the original expiry. Setup cannot open protected workspace pages. If setup is interrupted, issue new credentials from Account Security → Review → Password. After setup, sign in again and delete the handoff file.

### Account monitoring

Account Security shows setup status, the latest recorded login and active sessions. Existing means MISA has no earlier setup record. Review → Activity shows security events from the last 90 days. A PDF request does not establish receipt. Personal passwords are never displayed.

### Access changes

Revoke one session to sign out a device. Suspend blocks sign-in and ends sessions. Revoke access also invalidates the password. After offboarding, reactivate the account and issue fresh credentials before restoring access. These actions preserve company data. Users can change their own password and end sessions in My Profile.

### Database release

On 18 December 2026 the hosted PostgreSQL database advanced to r13_0020. A private restore rehearsal matched 4,887 rows across 85 tables. The application role can read and write both new tables. Existing users retain their passwords and must sign in again because earlier tokens lack a session ID.

## Hosted PostgreSQL and Geo Locator

The hosted misa database advanced from r13_0018 to r13_0019 on 18 December 2026. The database doctor reported no pending migrations. The runtime role has SELECT, INSERT, UPDATE and DELETE on all four new tables. Compserv’s approved style guide remained at v2. The only change to previous row counts was one audit entry.

An isolated PostgreSQL restore using PGlite matched all 4,883 rows across 81 tables. The rehearsal applied, rolled back and reapplied the new schema. The logical backup excludes server roles and grants. See docs/hostinger-postgresql-operations.md for the verification record and restore precautions.

Geo Locator arrived in r13_0017. Traffic Intelligence followed in r13_0018. Location confidence and traffic classification answer different questions. A high-confidence location does not establish that a visitor is human. The reference log produced 886 location results and 3,140 estimated sessions. Of those sessions, 1,520 remained unknown.

## Style Guides and recommendations

Open Post Recommendations and choose Style Guides. Use New style guide for a separate style within the same company. To revise an existing style, select it first. Start the questionnaire, upload Markdown or analyze selected posts. Review the draft and approve it before generation. A new draft leaves the approved version active.

In Generate ideas, choose the approved style, platform, format, objective and one to four concepts or full drafts. Expand a concept or revise one section in Saved ideas. MISA scores editorial quality out of 100 and checks factual claims separately. A high score cannot override claim review or approval before copying and export.

The Upload .md file button now stays in place on hover. A shared layout rule had moved it across the card. Browser checks covered pointer and keyboard activation at 90%, 100% and 125% zoom.

## Our posts and Performance

After publishing, use Link published post in Saved ideas or Add post in Our posts. Enter the actual caption, account, platform ID or permalink and publication time. Attach ordered media in Details. For bulk entry, preview CSV or XLSX rows or review an existing company Instagram collection. Correct conflicts before importing.

Record cumulative metrics with their measurement time and distribution. Leave unavailable fields blank. Performance compares two to four posts and shows group medians, ranges and sample sizes. Use comparable accounts, objectives, distribution and post ages. The 24-hour, 48-hour, 7-day and 30-day views accept observations up to 10% earlier than the target, never later.

Use past performance is optional. MISA checks up to 500 recent active posts on the platform and uses organic seven-day observations for the same approved version and objective. Each account and format needs at least ten qualifying observations. If none qualify, generation uses the regular brief. These comparisons do not establish causation.

## Integration limits and checks

Manual entry and spreadsheet imports work without social credentials. Accounts uses separately provisioned read-only grants for Instagram and LinkedIn. Sync retrieves a page of posts and available metrics. Attach original media separately. No refresh schedule is installed automatically. See docs/BRAND-INTELLIGENCE-OPERATIONS.md for configuration and revocation.

The frontend suite passed 141 tests. The focused backend run passed 118 tests with 15 skips. A later run passed all nine publication tests, including both provider fixtures. The production build passed with three size warnings. Chrome and Brave checks used simulated API responses. Live account permissions, sync coverage and predictive value remain unverified.

## Temporary LinkedIn storage (14 December 2026)

Temporary LinkedIn storage is active by default on this backend. A local SQLite sidecar stores analysis metadata and results; screenshots stay in private local storage. Records and screenshots expire after seven days, with cleanup at startup and hourly while the API runs. PostgreSQL still verifies the signed-in owner and approved competitor. The local files belong to this backend only. See [storage, cleanup and migration](hostinger-postgresql-operations.md#temporary-linkedin-storage-14-december-2026) before changing storage modes or planning migration.

## Social research and competitor discovery

Instagram collection and Social Post Analyst are implemented. Users can fetch recent posts, review suggested post types, select the posts they want, and run analysis on that exact saved selection. The new report separates caption evidence, buyer interpretation, and experiments.

Competitor discovery supports **Local, City, State, National, and Global**. Every selected tier contributes candidates before the session result limit is applied. The shortlist requires evidence of a shared buyer, workflow, offering, and market.

## Competitor Instagram account discovery

- Clicking a competitor’s Instagram icon searches public web results using its name, website domain, and location. Search uses Exa and is separate from Meta collection.
- Results are limited to Instagram profile URLs and shown as unverified suggestions with the profile link and available search evidence. Suggestions are never saved automatically.
- Approving a suggestion saves the normalized handle on the competitor. Rejecting a suggestion reveals manual handle entry. A handle must be saved before the Instagram collection run can use it.
- If Exa is not configured or returns no profiles, the user can enter a handle manually. Meta remains inactive, so the account can be reviewed and saved, but post collection stays unavailable until Meta is active.
- The Web Crawler action is separate and displays the competitor’s explicitly approved crawl URLs. Instagram search does not approve website URLs.

## Instagram collection and post analysis

1. In **Agents → Instagram** or **Social Post Analyst**, choose a Company Context. Select **Our company account** or enter a competitor’s public professional handle. The `@` is optional.
2. Fetch up to 12 recent posts and review the account and post data Meta returned. The app suggests types such as product launch, promotion, client visit, demo, or customer proof. Correct labels where needed and select a category or individual posts. Media files are not downloaded.
3. Enter a research objective and run the analysis. It reuses the selected posts from the saved collection. For Compserv, ask how demos or customer proof make BWays ERP credible to foundry buyers, then request a content test measured by qualified demo requests.

The report links each insight to a verified caption quote and the original post. A recurring pattern needs evidence from at least two posts. It distinguishes buyers named in captions from inferred buyers and states what remains uncertain. Each proposed experiment links to an insight and defines a control, variant, metric, and comparison rule.

Visible engagement is summarized only for groups with at least two posts of the same format and publication week and both counters available. Sample coverage and eligible engagement summaries remain available if Gemini cannot return qualitative analysis.

## Meta connection

- **Facebook Login.** Meta rejected the linked account lookup after both token exchanges succeeded. The backend now omits the unsupported `account_type` field from that lookup and the profile request. A successful live callback after the fix has not been confirmed.
- **Graph API token.** In the root `.env`, set `META_ACCESS_TOKEN`, `META_INSTAGRAM_ACCOUNT_ID`, and `META_APP_SECRET`. Restart the API, then use **Administration → Integrations → Instagram Graph API access token → Test Graph API token**. The test uses the server token and never displays it. Research prefers a verified default Facebook Login connection when one exists.
- **Confirmed Meta access.** The manual token returned the configured account profile and three account insight metrics. Meta reported zero published posts for that account. A live post analysis needs a connected account with posts or an eligible competitor account.

## Competitor discovery notes

- Global discovery completed in a live Exa and Gemini run. The broad BWays description still produced general manufacturing ERP matches. For the next product run, describe the actual buyer and workflows, including foundries, machine shops, press shops, heat traceability, and job costing. Keep suggestions pending until reviewed.
- Discovery sends the Exa key in the `x-api-key` header and the Gemini key in the `x-goog-api-key` header. Human-readable Gemini model names are normalized before requests.
- Public Instagram account suggestions use the configured Exa key. Results are mock-tested; live search relevance and profile matching have not been verified.

## Verification and open items

- **Competitor account discovery.** Full frontend suite: 60 passed; final agent-focused suite: 14 passed. Relevant backend suites: 49 passed, with 5 focused tests passing after an audit-log follow-up. Production build passed with the existing `app.scss` budget warning (14.63 kB vs 14.00 kB). No live Exa search or Meta collection was performed.

- **Earlier post analysis checks.** 51 backend tests and 3 frontend tests passed. The frontend build passed with the existing `app.scss` budget warning. Tests covered evidence reuse, fabricated quotes, unsupported patterns, engagement grouping, and report rendering.
- **Earlier connection checks.** The local API and frontend responded after restart. PostgreSQL on port `<tunnel-port>` was not listening at that time, so the database health check timed out. Gemini returned HTTP 503 on the synthetic prompt checks. A complete live report run remains unverified.
- **Earlier checks.** The Graph API token screen passed 27 Instagram integration tests and 6 admin UI tests. An earlier full backend run had 181 passes, 18 skips, and one report export failure because Windows Application Control blocked `lxml`.

## Next useful steps

1. With a test company, generate a concept, expand it, link a published post and record two observations. Reimport the same rows and verify that the post and snapshots are not duplicated.
2. Fetch posts for an eligible professional account, select a few citable demos or customer proof posts, and confirm the report links only to the selected posts and proposes a measurable BWays content test.
3. Verify a fresh Facebook Login callback if that connection path is needed. Keep credentials in ignored environment files. Check whether the previously exposed Gemini key has been rotated.
4. When Exa is available, review suggestions for a known competitor and confirm the result links support the account before approval. Meta collection remains a separate, inactive step.

## Key files

- `backend/app/modules/research/social_posts.py` — prompt, caption validation, engagement groups, and report structure.
- `backend/app/modules/research/agents.py`, `findings.py`, and `service.py` — collection, saved post selection, analysis, and evidence persistence.
- `backend/app/modules/integrations/instagram.py` and `backend/app/api/v1/admin.py` — Meta connection, Graph token setup, and testing.
- `frontend/src/app/features/research/instagram-review.component.ts` and `post-analysis-report.component.ts` — post selection and results.
- `backend/app/modules/competitors/discovery_provider.py` and `backend/app/api/v1/competitors.py` — public account search and owner-scoped suggestions endpoint.
- `frontend/src/app/features/agents/agents.component.ts` and `competitor-directory.component.ts` — account review, manual fallback, and competitor-specific agent entry points.

Guide and post routes live in backend/app/api/v1/brands.py and publications.py. The Angular components are brand-studio and our-posts under frontend/src/app/features/competitors. See docs/BRAND-INTELLIGENCE.md for the guide workflow.

## Run focused checks

From `backend`:

```powershell
.\venv\Scripts\python.exe -m pytest tests/test_brand.py tests/test_publications.py -q
.\venv\Scripts\python.exe -m pytest tests/test_instagram_integration.py tests/test_research_orchestration.py tests/test_research_findings.py -q
```

From `frontend`:

```powershell
npm test -- --watch=false
npm test -- --watch=false --include=src/app/features/research/post-analysis-report.component.spec.ts --include=src/app/features/research/instagram-review.component.spec.ts
npm run build
```

## Website Intelligence Explorer plan

13 December 2026. Start with one approved landing page. Save discovered links locally and require explicit selection and approval for each deeper batch. Use PostgreSQL for account, competitor and permission checks. Keep page history in local SQLite. Review Gemini suggestions against source quotes before updating a profile. See the [crawler plan](WEB-CRAWLER-REFINEMENT.md).

## Crawler follow-up

Monitoring, version comparisons, PDF text extraction and reviewed product, pricing and marketing quotes are implemented. See WEB-CRAWLER-REFINEMENT for limits and test results.

In Brave, a signed-in Epicor run saved one approved page with 25 headings, left 206 links uncollected and showed zero failures. Monitoring stayed off.
