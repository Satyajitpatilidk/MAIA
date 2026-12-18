# Codex handoff — MISA

**Updated:** 18 December 2026

**Workspace:** `C:\Users\sp222\Desktop\marketing-intelligence-saas-phase2`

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
- **Earlier connection checks.** The local API and frontend responded after restart. PostgreSQL on port `15432` was not listening at that time, so the database health check timed out. Gemini returned HTTP 503 on the synthetic prompt checks. A complete live report run remains unverified.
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
