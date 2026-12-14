# Codex handoff — MISA

**Updated:** 14 December 2026

**Workspace:** `C:\Users\sp222\Desktop\marketing-intelligence-saas-phase2`

## Temporary LinkedIn storage (14 December 2026)

Temporary LinkedIn storage is active by default on this backend. A local SQLite sidecar stores analysis metadata and results; screenshots stay in private local storage. Records and screenshots expire after seven days, with cleanup at startup and hourly while the API runs. PostgreSQL still verifies the signed-in owner and approved competitor. The local files belong to this backend only. See [storage, cleanup and migration](hostinger-postgresql-operations.md#temporary-linkedin-storage-14-december-2026) before changing storage modes or planning migration.

## Current task status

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

- **Latest post analysis checks.** 51 backend tests and 3 frontend tests passed. The frontend build passed with the existing `app.scss` budget warning. Tests covered evidence reuse, fabricated quotes, unsupported patterns, engagement grouping, and report rendering.
- **Latest live checks.** The local API and frontend responded after restart. PostgreSQL on port `15432` was not listening at that time, so the database health check timed out. Gemini returned HTTP 503 on the synthetic prompt checks. A complete live report run remains unverified.
- **Earlier checks.** The Graph API token screen passed 27 Instagram integration tests and 6 admin UI tests. An earlier full backend run had 181 passes, 18 skips, and one report export failure because Windows Application Control blocked `lxml`.

## Next useful steps

1. Check the local database listener and API health, then rerun a small analysis when Gemini responds.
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

## Run focused checks

From `backend`:

```powershell
.\venv\Scripts\python.exe -m pytest tests/test_instagram_integration.py tests/test_research_orchestration.py tests/test_research_findings.py -q
```

From `frontend`:

```powershell
npm test -- --watch=false --include=src/app/features/research/post-analysis-report.component.spec.ts --include=src/app/features/research/instagram-review.component.spec.ts
npm run build
```

## Website Intelligence Explorer plan

13 December 2026. Start with one approved landing page. Save discovered links locally and require explicit selection and approval for each deeper batch. Use PostgreSQL for account, competitor and permission checks. Keep page history in local SQLite. Review Gemini suggestions against source quotes before updating a profile. See the [crawler plan](WEB-CRAWLER-REFINEMENT.md).

## Crawler follow-up

Monitoring, version comparisons, PDF text extraction and reviewed product, pricing and marketing quotes are implemented. See WEB-CRAWLER-REFINEMENT for limits and test results.

In Brave, a signed-in Epicor run saved one approved page with 25 headings, left 206 links uncollected and showed zero failures. Monitoring stayed off.
