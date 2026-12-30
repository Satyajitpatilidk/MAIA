# MISA Implementation Progress

This is the **single main `PROGRESS.md`** for MISA. Other former trackers ([`frontend/PROGRESS.md`](../frontend/PROGRESS.md) and [`QA_PROGRESS.md`](../QA_PROGRESS.md)) now point here.

## Current status (`ver-2` · 30 December 2026)

- **Branch / HEAD:** `ver-2` (resumed at `ff0679db`; baseline commits `4d667424`, `d705d0d1`, `0c7934cd`, `abfdbbef` verified in git log).
- **Database migrations in source (`backend/alembic_revision13`):** `r13_0001` through `r13_0021` (`r13_0017` Geo Locator, `r13_0018` Traffic Intelligence, `r13_0019` publications / Style Guides & Our Posts, `r13_0020` account security & revocable sessions, `r13_0021` API key selections). Verified in source.
- **Confirmed database decision (30 December 2026):** **PostgreSQL is primary**, **SQL Server is legacy/compatibility**, and **MySQL is not supported**. Verified in code: `backend/app/core/config.py:177-178,343-344` rejects any `DATABASE_TYPE` other than `postgresql` or `sqlserver`, `backend/tests/test_database_config.py:31` asserts `mysql://` fails validation, and `backend/app/modules/research/checkpoint.py:52` rejects MySQL. Residual MySQL compatibility code (`doctor.py:164`, `revision13/base.py:29`, `migration_lock.py`, `models.py:539,1645`, early migrations `r13_0003`/`r13_0004`/`r13_0008`, `PyMySQL` in `requirements.txt`/`requirements.lock`, scripts and test fixtures) still exists in the repo from earlier work. Earlier **SQL Server-only** and **MySQL** statements are **superseded**. See [DECISIONS.md](DECISIONS.md).

### Completed milestones since 17 December 2026

| Area | Details | Evidence | Status |
|---|---|---|---|
| **UI Steps 1–7** | Themes, responsive tables, request states, shared confirmations (`b905b1ab`, Step 5); Step 6 account-isolated drafts & unsaved-changes guard (`89001850`, `35431cd5`, `388f424a`, `ce2a5cc5`, `2fed919f`); Step 7 plans (`3edd7ddb`) & redesigns for Administration (`1674557f`), Research Center (`8ae103a6` + fixes `7f0d15f3`, `25b4999c`, `7e82cddf`, `ae81a2dc`) and Opportunity Intelligence (`7656735a`). | Commits verified in git. Steps 1–4 individual runs not in git log (consolidated into `b905b1ab`, whose message reports Step 5 accepted on Linux at `641.12 kB`, 184 tests passing). | Done (Steps 1–4 details reported) |
| **Themes / styles** | 3 light styles (`classic`/Lavender, `sand`/Peach, `mint`/Cyan), 3 dark styles (`midnight`/Midnight, `graphite`/Graphite, `black`/Black) and `system` mode following OS preference. | Verified in `frontend/src/_design.scss` and `frontend/src/app/app.html`. | Verified in code |
| **Unsaved-changes guard** | Shared `Unsaved` service & route `canDeactivate: [leaveEditor]` protecting workspace editors, dialogs, tabs/switches and unload. | Verified in `frontend/src/app/core/unsaved.ts` and `frontend/src/app/app.routes.ts`. | Verified in code |
| **Permission-gated landing (`7b7527ea`)** | Workspace landing and navigation gated by effective page permissions via `WorkspaceAccess`. Admins land only on permitted pages (`/admin` requires `SUPER_ADMIN`, or `ADMIN` with at least one of `admin.users:read`, `admin.monitoring:read`, `admin.audit:read`, `admin.security:read`, `admin.security:activity`). **No new permissions added.** | Verified in `7b7527ea` (6 frontend files only; no backend/permission changes) and `frontend/src/app/core/workspace-access.ts`. | Verified in code & git |
| **Questionnaire drafts (`89001850`, `1ea7e12d`, `51ac1683`)** | Stored in `sessionStorage` under `misa.account/<encodedUserId>/misa.style.*`. Legacy unowned `misa.style.*` keys purged on startup. Kept for the **same account** after session expiry (`identify(null)`), removed for a **different account** on sign-in (`clearQuestionnairesExcept(next)`) and removed on **sign out** (`signOut()`). | Verified in `account-storage.ts`, `account-storage.spec.ts`, and headless Chrome against a fresh isolated SQLite DB + fresh production build (all 3 scenarios passed; see below). | **Verified** |
| **Browser-only mode (`6d1f88ee`)** | `OPPORTUNITY_BROWSER_ONLY` defaults to `True`. Blocks platform account verification/connect (`HTTP 409`; **Verify & connect** disabled with `"Account verification is paused in browser-only mode."`), enabling/resuming scheduled API discovery, and API publishing. **Disconnect** still works and clears matching drafts. | Verified in `backend/app/core/config.py:231`, `backend/app/api/v1/opportunities.py:365-382`, `opportunities.component.html` and `6d1f88ee`. | Verified in code & git |
| **API key management (`r13_0021`)** | Additive migration `r13_0021_keys.py` (`misa_credential_selections`) and Super Admin key-selection workflow. See [API-KEYS.md](API-KEYS.md) and [hostinger-postgresql-operations.md](hostinger-postgresql-operations.md). | Migration file & docs verified; live key checks remain provider-specific. | Implemented |
| **Account security & onboarding (`r13_0020`)** | Single-use temporary passwords, revocable sessions, in-place sensitive-action confirmation, security activity and credential delivery. | Migration `r13_0020_account_security.py` and `9d1ba547` verified in git. | Implemented |
| **Publications / Style Guides & Our Posts (`r13_0019`)** | Four private tables (`misa_brand_publications`, `misa_brand_post_media`, `misa_brand_observations`, `misa_brand_post_records`) plus read-only platform sync option. | Migration `r13_0019_publications.py` verified in source. | Implemented |

### Latest verification snapshot (30 December 2026 · post-`css-what`/`domutils` update)

| Check | Result | Verification level |
|---|---|---|
| Git branch / baseline | `ver-2` (resumed at `ff0679db`; only the 6 `outputs/*.zip` files untracked; 0 leftover test processes) | **Verified** |
| Backend tests (`pytest -q --tb=short -rs`, isolated SQLite, blank keys, temp storage/checkpoints) | **`491 passed, 18 skipped, 0 failed`** in `212.25s` (`0:03:32`). Skips: 3 PostgreSQL (`test_postgresql.py:12,24,37`), 8 SQL Server (`test_revision13_migrations.py:584,632,671,696,800,833,913,953`), 7 MySQL (`test_revision13_migrations.py:584,632,671,696,800,833,913`; MySQL unsupported at runtime). | **Verified** (30 Dec 2026) |
| Frontend tests (`npm test -- --watch=false`, 5 sequential runs; prior Step 5) | **`209/209` passed (`36/36` files) on all 5 runs** (not rerun this session) | **Verified** (`ff0679db`, 30 Dec 2026) |
| Frontend production build (`npm run build`; prior Step 5) | **Passed** — `656.85 kB` initial (`main` `616.20 kB` + `styles` `40.64 kB`; transfer `150.25 kB`; warning by `6.84 kB` over `650.00 kB`, limit `700.00 kB`; lazy chunks `1,035.08 kB` across 19 JS files) | **Verified** (`ff0679db`, 30 Dec 2026) |
| `npm audit` (after `css-what@8.1.0` & `domutils@4.1.2`) | **`0 vulnerabilities`** (down from 1 moderate, 1 high) | **Verified** (`0c7934cd`, 30 Dec 2026) |
| Browser draft check (fresh SQLite) | **3/3 passed** in headless Chrome against isolated SQLite API + fresh build (blank external keys, `.env` loading blocked): (1) same user kept `1` key across 401 expiry and resumed exact text; (2) different user cleared User A's key (`1 → 0` immediately on login), saw no prompt or text; (3) sign out deleted User B's key (`1 → 0`) and re-login showed no prompt or text. *(Earlier stale Dec 28 `dist` reproduced the pre-`1ea7e12d` leftover-key bug, confirming the fix.)* | **Verified** (`d705d0d1`, 30 Dec 2026; automated CDP via ephemeral Chrome profile; `chrome_devtools` MCP was unavailable) |
| Disposable PostgreSQL (`misa_postgres_test`) | Not tested (no disposable local PostgreSQL DB configured; nothing installed) | **Not tested** |

### Read-only audit snapshot (30 December 2026)

- **Overridden / stacked styles (report only):** `styles.scss` imports `_controls.scss`, `_table-cards.scss`, and `_design.scss`, with legacy shell/utility rules duplicated or overridden across layers: `--misa-brand-fill` defined in `_controls.scss:12` then overridden in `_design.scss:17`; `!important` used in `styles.scss:22,24` (`:focus-visible`) and `:234` (`.misa-permission-hidden`); global classes (`.misa-glass`, `.misa-table-wrap`, `.misa-modal-backdrop`, `.misa-dialog`) sit beside older `app.scss` equivalents (`.glass`, `.table-wrap`, `.modal-backdrop`, `.dialog`, `.mock-badge`, `.login-error`); component SCSS overrides global rules in `reports.component.scss` (6), `brand-studio.component.scss` (5), `geo.component.scss` (5), `company-contexts.scss` (5), `admin-center.component.scss` (5), `app.scss` (3), `competitor-directory.component.scss` (2), `explorer.component.scss` (2), `opportunities.component.scss` (2), and 1 each in `research`, `security`, `keys`, `chat`, and `agents`.
- **Bundle size (report only):** `frontend/dist/misa-web/browser` totals `1,691.92 kB` raw across 21 JS/CSS files (`main-YZIZAUWL.js` `616.20 kB` + `styles-I2VUDOLM.css` `40.64 kB` = `656.85 kB` initial, `6.85 kB` over `650 kB` warning / under `700 kB` error; 19 lazy chunks = `1,035.08 kB`). Contributing factors: `node_modules/leaflet/dist/leaflet.css` (`14,806 B` raw) is in global `styles` in `angular.json` even though Leaflet JS is lazy-loaded in `app.ts:656`; `CompetitorDirectoryComponent` and `DiscoveryLandingComponent` are eagerly imported in `app.routes.ts`; largest raw SCSS files are `app.scss` (`13,821 B`, 179 B under `14 kB` warning) and `research.component.scss` (`13,790 B`, 210 B under `14 kB` warning).
- **Untested live integrations (report only):** Gemini (`generativelanguage.googleapis.com`), OpenAI (`api.openai.com`, LinkedIn analysis), Anthropic (`api.anthropic.com`, LinkedIn analysis), Exa (`api.exa.ai`, discovery & Reddit previews — paid per search including admin key test), Firecrawl (`api.firecrawl.dev`, website scraping), Meta/Instagram Graph API (`graph.facebook.com`, `graph.instagram.com`), Reddit OAuth (`oauth.reddit.com` — Opportunity Intelligence & Research Center), X API (`api.x.com/2/tweets/search`, `users/me`, `tweets`), IPinfo Lite (`api.ipinfo.io/lite`), local GeoLite2/DB-IP Lite MMDB refreshes & public crawler range feeds (`crawlers.py`), Google Programmable Search Element (`OPPORTUNITY_GOOGLE_CX`), and optional Redis/Celery (`RESEARCH_TASK_MODE=celery` / volatile Redis for Research Reddit).
- **PostgreSQL test prerequisites (report only):** `backend/venv` already has `psycopg 3.3.9` and `C:\Program Files\pgAdmin 4\runtime\libpq.dll` exists (auto-added to `PATH` on Windows by `config.py:_configure_windows_libpq`). Missing locally: no PostgreSQL service, no `psql`/`pg_ctl`/`initdb`/`postgres`/`docker` on `PATH`, no `C:\Program Files\PostgreSQL`, and nothing listening on `5432`/`5433`/`5434`. To run the 3 skipped tests in `test_postgresql.py` plus the full API suite against PostgreSQL: provide an empty loopback database named **`misa_postgres_test`** (host `localhost`, `127.0.0.1`, or `::1`; driver `postgresql+psycopg://`) and set both `TEST_POSTGRESQL_URL` (schema owner/migration role) and `TEST_POSTGRESQL_APP_URL` (restricted runtime role with data privileges only — no `SUPERUSER`, `CREATEDB`, `CREATEROLE`, `REPLICATION`, `BYPASSRLS`, or `CREATE` on database/`public` schema). Never reuse port 15432 or the Hostinger database.

### Open items

- **PostgreSQL testing (not tested — no disposable DB available, 30 Dec 2026):** `TEST_POSTGRESQL_URL` and `TEST_POSTGRESQL_APP_URL` are unset; no PostgreSQL service is running; nothing listens on ports `5432`/`5433`/`5434`; no `psql`/`pg_ctl` on `PATH` (did not install anything and did not touch port `<tunnel-port>`, Hostinger DB, or `.env`). Needed to run: an empty loopback PostgreSQL database named `misa_postgres_test` plus both `TEST_POSTGRESQL_URL` (migration/owner role, `postgresql+psycopg://`) and `TEST_POSTGRESQL_APP_URL` (restricted runtime role, `postgresql+psycopg://`).
- **Bundle size warning:** initial bundle `656.85 kB` exceeds the `650kB` warning threshold (limit `700kB`).
- **Stacked old styles:** legacy/layered rules remain in `frontend/src/styles.scss` alongside `_design.scss`, `_controls.scss` and `_table-cards.scss`.
- **Previously open operational checks:** live provider verification (Gemini, Exa, Firecrawl, Meta, Reddit/X), Redis/Celery multi-worker reliability, production backup/DR rehearsal evidence, object-storage decision and screen-reader/full accessibility conformance.

### Archived tracker details (complete record from replaced trackers)

#### Step 6–7 frontend history (formerly `frontend/PROGRESS.md`)

- **Guard Brand Studio and issued credentials during navigation (`35431cd5`):** Shared confirmation, stale answer checks, native unload handling and sign-in device appearance. Chrome dummy checks covered palette, sidebar, Back, sign-out, reload and close on Markdown, plus issued credential Back and Forward. Fixed Enter also clicking the newly focused Cancel button. Verification: `191 passed (191)`, workaround compilation passed; logs in `outputs/misa-qa-20261221/step6b-89001850/s1final-*.log`.
- **Protect Company Information and Growth Profile edits (`388f424a`):** Compare current values with saved company and growth data. Guard cancel, company switch, tabs, library return and navigation. Later edits survive in-flight saves. Verification: `192 passed (192)`, workaround compilation passed; logs in `outputs/misa-qa-20261221/step6b-89001850/s2-*.log`.
- **Protect lead reviews, outreach replies and research briefs (`ce2a5cc5`):** Resumed five working-tree changes from `388f424a`. Owner reported a Linux snapshot of `650.73 kB` before follow-up fixes. Fixed a sort that dropped dirty tracking on the same lead and normalized missing note and reply values; added sorting and reversion regression. Chromium with intercepted fixtures passed lead changes, reverting, 422 and successful saves for both editors, simultaneous drafts, research scope and dropdown cancellation (`final3-browser.log`). Verification: `192 passed (192)`, workaround compilation passed; logs in `outputs/misa-qa-20261221/step6b-89001850/done3-*.log`.
- **Guard remaining workspace editors and dialog exits (`2fed919f`):** Extended shared guard to account and administration, company dialogs, chat, agents, competitor tools, discovery, post media and import, geo, reports and additional lead selections. Fixed an empty company field triggering a false warning after reversion and added a regression. Chromium passed 18 sampled editor paths (`final4browser.log`), prior-stage navigation (`guardfinal-browser.log`), lead selections and transcript discard (`verify3browser.log`, `verifyMedia.log`). Targeted checks, not a replay of every Step 6 matrix cell. Verification: `193 passed (193)`, workaround compilation passed; logs in `outputs/misa-qa-20261221/step6b-89001850/verify4-*.log`.
- **Document Step 7 screen plans for review (`3edd7ddb`):** Plans in `STEP7-PLANS.md` for Administration, Research Center and Opportunity Intelligence (superseded as plans once implemented). Verification: `193 passed (193)`, workaround compilation passed; logs in `outputs/misa-qa-20261221/step6b-89001850/plans-*.log`.
- **Redesign Administration (Step 7, `1674557f`):** Six HTML/SCSS files (`admin-center`, `policy`, `security`); no changes to permissions, routes, API contracts, requests or guards. Role badge beside title, feedback adjacent to active section, wrapping desktop tabs / narrow section picker (900–901 px gap closed), Unicode ellipsis (`…`), policy target banner (`scope-target`), distinct personal security border/label (`.box.personal`), aligned user identity/role/access columns and decorative `aria-hidden="true"` Active/Inactive icons. Dummy-data Chromium checks passed across all 8 style modes (0 contrast warnings on tested pairs, keyboard tab order/visible focus, 900/901 px breakpoints, personal security, loading, empty, offline retry, 6 guard checks). Verification: `193 passed (193)` across 5 sequential runs; workaround compilation `641.45 kB` raw initial (existing `research.component.scss` warning); logs in `outputs/misa-qa-20261221/admin-3edd7ddb/final-*.log`, `review-gate.log`, `guard7-final.log`.
- **Redesign Research Center (Step 7, `8ae103a6`):** Brief and `/research/:id` across `research.component.{html,scss,ts,spec.ts}`; no changes to permissions, routes, API contracts, requests or guards. Deduplicated `research.component.scss` locally to `13,790 bytes` raw (under `14.00 kB` warning budget; zero warnings). Grouped brief inputs into Objective and Scope & sources fieldsets, fixed letter-by-letter status pill wrapping in Recent research (full-width objectives above aligned Status, Date and Action columns; labelled cards on phones), separated Simulated result banner heading, added side-by-side sticky Finding Detail on wide screens (stacked with selected state, `aria-current` and focus return on Close on narrow widths), safe URL wrapping, and hardened live polling (no `findingLoading` flicker or reset of typing/scroll/focus/comparison; polite live region for meaningful transitions). Verification: `195 passed (195)` across 5 sequential runs; workaround compilation `641.45 kB` raw initial, `research-component` `113.64 kB`, 0 warnings. Matrix (`320/390/768/1440 x 8` style modes) and behavior checks passed with 0 errors, 0 writes, 0 contrast warnings on tested pairs. Logs in `outputs/misa-qa-20261221/research-1674557f/final2-*.log`, `after2.log`, `verify-behavior2.log`.
- **Keep Research Center background refresh failures silent (Step 7, `7f0d15f3`):** Failed background findings, iteration and job refreshes preserve displayed data and existing action errors; later successful findings polls leave bulk review errors visible; foreground requests still report failures; failed job poll still stops polling. Incoming findings regression failed on `8ae103a6`. All 17 Research Center tests passed; 5 sequential runs `197/197`; Windows workaround build `641.45 kB` raw initial, `research-component` `113.56 kB`, 0 warnings, `research.component.scss` `13,790 bytes`. Logs in `outputs/misa-qa-20261221/research-fix-8ae103a6/`. Reported `653.00 kB` Linux result applied to the prior redesign.
- **Show when Research Center live updates stop (Step 7, `25b4999c`):** Failed job poll shows a separate `"Live updates stopped"` alert; Retry reads only the job, clearing alert and resuming polling for queued/running jobs on success, keeping Retry on failure. Selected-iteration read failure keeps displayed detail while polling continues. New Retry test failed on `7f0d15f3`. All 18 Research Center tests passed; 5 sequential runs `198/198`; Windows workaround build `641.45 kB` raw initial, `research-component` `114.33 kB`, 0 warnings, stylesheet `13,790 bytes`. Logs in `outputs/misa-qa-20261221/research-retry-7f0d15f3/`.
- **Refresh final research results on Retry (Step 7, `7e82cddf`):** Retry uses the same read-only path as a scheduled poll, refreshing selected iteration, findings and conflicts even if the job finished while disconnected; only queued/running jobs resume polling; findings/conflicts refresh independently of iteration detail; typed notes, filters, selection and unrelated errors stay intact. Regression failed on `25b4999c`. All 20 Research Center tests passed; 5 sequential runs `200/200`; Windows workaround build `641.45 kB` raw initial, `research-component` `114.20 kB`, 0 warnings, stylesheet `13,790 bytes`. Logs in `outputs/misa-qa-20261221/research-final-25b4999c/`.
- **Retry stale final research results (`ae81a2dc`):** Owner accepted `7e82cddf` at `653.00 kB` on Linux with five `200/200` runs. When polling ends, failed background findings or conflicts show a results warning and Retry reads only failed resources. Three regression cases failed first; then all 23 Research Center tests passed. Logs in `outputs/misa-qa-20261221/opportunity-7e82cddf/research-*.log`.
- **Redesign Opportunity Intelligence (Step 7, `7656735a`):** Explicit active group/view; discovery and lead filters near results; selection count beside Save selected; two-column inbox stacking on narrow screens with focus transfer between list and conversation; score/identity before separate note and reply controls; lead-specific editors reject stale saves; background discovery keeps edited lead and version visible. Template parity with `7e82cddf`: all 34 permission conditions, 104 event bindings (mobile return focuses list), 48 model bindings and 21 API call expressions accounted for. Chromium intercepted fixtures: 3 roles covered 800 view/width/appearance combinations at `320/390/768/1440 px` across 6 styles + both System preferences, 0 horizontal overflow, 96 filtered inbox checks with 0 sampled contrast failures; checked focus, 200% zoom, empty queue, offline Retry, expiry, navigation guards, dropdown cancellation, two dirty editors, simulated 422 and double-click sending 1 request each. Five sequential runs `204/204`; Windows workaround build `641.45 kB` raw initial, `opportunities-component` `104.04 kB`, `research-component` `114.92 kB`, 0 warnings, local styles `11,423 bytes` raw. Logs in `outputs/misa-qa-20261221/opportunity-7e82cddf/`.

#### QA tracker snapshot (formerly `QA_PROGRESS.md`, 25 December 2026)

Release verification remained open. Rechecked **161 scenarios** (including 80 buttons) and retained **69 earlier results**, covering the **230 outstanding cases** from the **1,288-control** inventory (`ManualTests` columns I–K; `Retest` lists 29 priorities). Chromium used isolated data and some preset screen states. Across all 131 button cases, the browser clicked 127 (`X Paused` and `Search Google` disabled; two standalone buttons replaced by shared pagination in both authorized views).

| Evidence | Cases | What the test covered |
| --- | ---: | --- |
| UI state | 54 | Selected values, filters, validation or results. |
| External link | 33 | URL and return path with network access blocked. |
| Saved state | 24 | Read through local API or after reload. |
| Failure handling | 15 | Verified error path. Success remains open. |
| Panel toggle | 13 | Opening, closing and reopening a section. |
| Internal route | 8 | Destination screen and route. |
| Queued request | 8 | Verified submission. Worker completion remains open. |
| Mock response | 6 | Result with a simulated dependency. |

| Feature group | Cases | Controls checked |
| --- | ---: | --- |
| Research | 46 | Agents, research jobs, Instagram, Reddit and post analysis |
| Post recommendations | 39 | Style guides, post library and drafts |
| Competitors | 32 | Directory, profiles, discovery, LinkedIn and website analysis |
| Opportunity Intelligence | 28 | Lead search, watchlists, campaigns and outreach |
| Geo Locator | 9 | Location and traffic analysis |
| Other screens | 7 | Chat, reports and list filters |

- **Chat regression fixed:** double-click previously sent two requests and created two conversations; handler now ignores repeat submissions while pending (`Start a chat`, `New conversation`, `+ New` each created 1 on retest). Empty chat recovered after network failure; refreshing before request reached server left count unchanged. Evidence refs: `outputs/misa-qa-20261221/round5/{changes.diff,red.log,edge.jsonl,chatisolated.jsonl}`.
- **Permissions and session expiry:** Super Admin revoked/restored chat access (User received `403` while blocked, created 1 chat after restoration). Admin policy change returned `403`; stale update returned `409`. Forcing one session to expire in the test database returned that browser to login while 3 other sessions stayed signed in; natural expiry over time was not tested.
- **Regression results and limits (25 Dec 2026):** 656 distinct automated tests passed (156 frontend, 490 backend base run, +7 MySQL *(historical — MySQL is not supported at runtime)*, +3 PostgreSQL). Windows Application Control blocked SQL Server driver for 8 cases. Success remained open for 15 failure checks and completion for 8 queued actions; 6 checks used simulations; live OAuth, paid APIs and publishing excluded. Evidence refs: `outputs/misa-qa-20261221/{MISA-QA-Continuation.xlsx,round6/230.csv,round6/commands.txt,round6/index.html,MISA-QA-Round6.zip,round6/frontend.log,round6/backend.log,round6/mysql.log,round6/verify.log}`. `QA_PROGRESS.docx` is left unchanged as a binary archive.

---

## Historical log (through 17 December 2026)

## Traffic Intelligence · 17 December 2026

Implemented the [six-phase Geo Locator plan](GEO-TRAFFIC-INTELLIGENCE-PLAN.md). The deployed database is at r13_0018. See the [operator record](hostinger-postgresql-operations.md) for backup and migration checks. The feature applies to new log uploads. Legacy runs remain accessible.

The reference log retained 886 location results and 1,085 original page visits. Traffic Intelligence grouped 9,996 requests into 3,140 sessions. Four rows lacked a usable public grouping key. The classification rules identified 18 likely human sessions and left 1,520 unknown. These are estimates from unlabelled logs. Independent ground truth would be needed to measure field accuracy.

The production frontend build passed with three size warnings. All 137 frontend tests passed. Focused backend and migration tests reported 133 passed and 15 environment-specific skips. An additional run of the API and classification tests passed all 29 on disposable PostgreSQL. Chrome checked the full log, keyboard filtering, evidence, export parity and the likely human audience. Automated accessibility checks reported no violations in the traffic component in desktop light and mobile dark views. A local PostgreSQL run also exercised 50,000 synthetic requests with crawler feeds disabled.


## Geo Locator filter counts and colors · 17 December 2026

Confidence and Status now show counts across all pages using one grouped query per results request. Search and the other filter narrow each count. Keyboard navigation, type-ahead, colored labels and zero-count indicators work in light and dark themes. No migration is required.

All 134 frontend tests and 96 Geo Locator backend tests passed. A Chrome check with 886 synthetic results covered pagination, search, empty results, reset, keyboard selection and a 375 px viewport. Automated accessibility checks reported no violations in the two filter controls. The production build passed with three size warnings.

## Geo Locator pagination · 17 December 2026

Implemented numbered navigation, range labels, page-size preferences and direct jumps for results, flagged rows, history and verified locations. CSV and Excel support whole-run, filtered and current-page downloads. No schema migration. Existing history and override clients can still omit the limit parameter for a list response.

VERIFIED locally with 92 focused backend tests and 129 Angular tests. The production build passed with existing budget warnings. A Chrome walkthrough connected the built frontend to the FastAPI Geo Locator routes using synthetic authentication and disposable SQLite. With 886 generated results, page 9 showed 401–450 and page 18 showed 851–886. Tested resize, keyboard jump validation, filtering, sorting, CSV download, independent issue navigation, history, verified locations and a 375 px viewport. Scoped automated pagination accessibility checks flagged no violations in the tested mobile state. No production records were used.

## Geo Locator · 17 December 2026

The embedded Google Maps JavaScript integration and its setup prompts were removed. The detail panel shows the estimated radius as text and retains the optional external link for city-level results. After removal, all 114 Angular tests passed and the production build completed with the existing size warnings.

Phase 1 core logic is VERIFIED for the executed local cases. From backend, `venv\Scripts\python.exe -m pytest tests/test_geo_locator.py -q --tb=short` reported 82 passed in 1.64s. Dependency check passed. Coverage includes IP validation and masking, generated CSV/TXT/XLSX inputs, column mapping, log filtering, visit grouping, confidence, CIDR precedence, fake provider responses, missing and corrupt databases and partial failures. A separate synthetic 50,000-row CSV run took 2.16 seconds with 500 distinct addresses and 500 calls per fake city provider. This single local measurement does not establish concurrent API performance.

Phases 2–4 are implemented locally. See [Geo Locator setup and usage](GEO-LOCATOR.md). Revision r13_0017 adds five tables. The API, bounded background processing, corrections, retention cleanup and export controls are integrated. The Angular workspace includes keyboard entry, upload mapping, results, an external map link, audience breakdowns, history, privacy notices and deletion.

| Check | Evidence | Status |
|---|---|---|
| Core and API with SQLite and fake providers | backend · `python -m pytest tests/test_geo_locator.py tests/test_geo_api.py -q --tb=short` · 90 passed, including a concurrent history request and cancellation during a paused lookup | VERIFIED |
| Fresh SQLite and prior schema migration | backend · `python -m pytest tests/test_revision13_migrations.py -k "fresh_sqlite or existing_schema_upgrade" -q` · 2 passed | VERIFIED |
| Backend regression | backend · `python -m pytest -q --tb=short` · 407 passed, 18 skipped | VERIFIED for executed cases |
| Angular tests | frontend · `npm.cmd test -- --watch=false` · 114 passed in 21 files, including 9 Geo Locator tests | VERIFIED |
| Production compilation | frontend · `npm.cmd run build` · completed with initial bundle, app.scss and research.component.scss budget warnings | VERIFIED |
| Local browser smoke check | Built Angular application in isolated headless Chrome with synthetic API responses. Checked Enter submission, detail dialog, Escape focus restoration, keyboard tab changes, 375 px mobile width and main Geo Locator sections. Scoped axe checks reported no violations in tested states after fixing the hidden picker label. | VERIFIED for sampled states only |

The initial test suite ran without disposable PostgreSQL test URLs. Production load, screen-reader acceptance and full accessibility conformance remain unverified.

### Geo Locator hosted follow-up · 17 December 2026

After the SSH tunnel reconnected, the running API health check returned ok. The runtime role could access all five tables at r13_0017. GeoLite2 City dated 15 December was installed in private local storage and configured through GEO_GEOLITE_PATH. A transaction-isolated FastAPI test using a synthetic account, hosted PostgreSQL, GeoLite2, DB-IP Lite and IPinfo Lite processed two synthetic requests as one visit. Both databases agreed on Minneapolis with a 20 km GeoLite2 radius. With a matching log country the result was High. The test verified masked output, audience totals and both export formats. The outer transaction was rolled back and absence of the test rows confirmed. This checks provider integration and does not validate a visitor's actual location.

VERIFIED for [hosted migration and permissions](hostinger-postgresql-operations.md), API health and a transaction-isolated run through the backend worker using the runtime role. The local December 2026 DB-IP Lite City MMDB matched the published checksum. The earlier DB-IP-only test returned a city at low confidence and a masked prefix. No test run remained. A signed-in browser walkthrough against hosted data remains unverified.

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
- Migrations `r13_0001` through `r13_0016` in source and on the hosted PostgreSQL database as of 16 December 2026 *(historical snapshot; source chain now reaches `r13_0021`)*.

### Opportunity Intelligence (local implementation)

See [the delivery plan](OPPORTUNITY-INTELLIGENCE.md) for the milestone checklist and verification record. The dedicated page and API support company-specific discovery settings, optional AI source/query suggestions, bounded read-only provider adapters, phrase filtering, explainable lexical matching and internal lead review. The next increment adds background runs, scheduled campaigns, alerts, optional Gemini analysis, feedback, outreach approval and explicit publishing, analytics, aggregate reports and content ideas. See the [operator guide](OPPORTUNITY-OPERATIONS.md). Live providers, recurring deployment and production migrations remain unverified.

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

Active migration chain *(historical snapshot as of 16 December 2026; current source head is `r13_0021`)*:

```text
backend/alembic_revision13
misa_alembic_version
r13_0001 ... r13_0016
```

The database doctor is read-only. It reports application namespace, migration revision and schema state. The migration command is explicit and does not run automatically at API startup.

```powershell
python -m app.cli db doctor
python -m app.cli db migrate --confirm-main-misa
python -m app.cli db doctor
```

Before a main database migration, use a native backup/restore rehearsal and explicit approval. Existing application-shaped schemas must be reviewed; MISA migrations do not automatically rename or overwrite unrelated records. The hosted database reached `r13_0016` on 16 December 2026. See [Hostinger PostgreSQL operations](hostinger-postgresql-operations.md) for restore and permission checks.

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

## Brand Intelligence and Post Recommendations, 16 December 2026

Company Context → Post Recommendations now includes approved Brand Profiles, source analysis, review history and platform-specific ideas alongside evidence-only drafts. See [usage](BRAND-INTELLIGENCE.md) and [operations](BRAND-INTELLIGENCE-OPERATIONS.md). Source migration r13_0016 adds seven tables. The hosted migration is complete. Local model tests used fake providers.

| Scope | Command | Result | Status |
|---|---|---|---|
| Local media, profiles, fake generation, ownership and dialect compilation | backend · python -m pytest tests/test_brand.py -q --tb=short | 21 passed | VERIFIED |
| Disposable fresh migration and existing schema upgrade | backend · python -m pytest tests/test_revision13_migrations.py -k 'fresh_sqlite or existing_schema_upgrade' -q | 2 passed | VERIFIED |
| Backend regression | backend · python -m pytest -q --tb=short | 317 passed, 18 skipped | VERIFIED for executed cases |
| Angular tests | frontend · npm.cmd test -- --watch=false | 94 passed in 19 files | VERIFIED |
| Angular production build | frontend · npm.cmd run build | Completed with budget warnings for app.scss and research.component.scss | VERIFIED |
| Live SQL Server, Gemini output quality, browser walkthrough and distributed queue | Separate environment checks | Live acceptance pending | IN_PROGRESS |

Local media tests use generated FFmpeg footage, scanned and text-layer PDF fixtures and synthetic artwork. Tests exercise interrupted processing, isolated brands, approval gating, immutable generation references, permissions and rejection of unsupported claims. Fake responses do not establish live prompt compliance, real-world humor or performance. A human selects the crop for palette analysis and reviews the output. FFmpeg performs duration probing. Audio is excluded.

### Hosted PostgreSQL follow-up, 16 December 2026

VERIFIED for the hosted schema upgrade. From backend, python -m app.cli db migrate --confirm-main-misa completed at r13_0016. The subsequent python -m app.cli db doctor reported up_to_date with no pending revisions. See [restore details and runtime permissions](hostinger-postgresql-operations.md). Live model quality, distributed delivery and browser acceptance remain IN_PROGRESS.

### Dedicated Post Recommendations section, 16 December 2026

The sidebar opens /post-recommendations. The company selector and shortcuts use existing Company Context records. Company Style Guide replaces the new brand form. The first explicit upload or save uses the selected company name. Existing approved guides, saved ideas and earlier source tools remain accessible.

VERIFIED with npm.cmd test -- --watch=false from frontend. All 97 tests passed, including company selection, unavailable IDs, switching isolation and first save. npm.cmd run build completed with stylesheet budget warnings in app.scss and research.component.scss. Browser acceptance remains IN_PROGRESS. No schema changes were needed.
