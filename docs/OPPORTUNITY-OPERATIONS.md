# Opportunity Intelligence operator guide

Use with the [delivery checklist](OPPORTUNITY-INTELLIGENCE.md) and [PROGRESS.md](PROGRESS.md). The application name in this repository is MISA. The new page is /opportunity-intelligence. This guide describes the local implementation, with external services disabled by default.

## Explore Leads (default)

**Search Google** opens a new tab on google.com with a site restriction for Reddit or the selected subreddit and a time filter. Google controls ranking, date estimates and snippets. Posts and comments can appear together. Open a result and paste its permalink in Saved Reddit links. MISA stores only the link. This action requires no API credentials.

**Google in MISA** is optional. Create a [Programmable Search Engine](https://programmablesearchengine.google.com/controlpanel/all) for `www.reddit.com/r/*`. Copy its public Search engine ID into the project-root `.env` as `OPPORTUNITY_GOOGLE_CX=your_engine_id` and restart the API. Users with discovery permission can load the [Google Search Element](https://developers.google.com/custom-search/docs/element) on demand. Google renders its own results in a sandboxed frame. Inline search defaults to the last seven local calendar dates. Google estimates when a page changed and may show different dates from the original Reddit post. Results follow Google ranking. The application does not extract results. If the widget is blocked, use Search Google.

### Google verification and repeat searches

The embedded Google button starts a search only on a deliberate click. It changes to **View current results** for the same submitted query, subreddit and calendar dates. This focuses the existing results. A different draft hides the previous panel. Restore the old inputs to show it again. **Refresh results** explicitly reloads the current search.

Each launch starts a 15-second cooldown. Configure the duration in milliseconds via the Angular `GOOGLE_COOLDOWN_MS` injection token in `google-search.ts`. The only cooldown value saved to session storage is a timestamp. It survives reload in the same tab. If storage is unavailable, the open component guards repeat launches in memory. The timer never initiates a search. External links and Google's own controls remain separate.

Expand **Having trouble with Google verification?** above the panel if Google requests a human check. Complete it manually and avoid refreshing mid-check. The help links open the submitted search directly where supported. A script failure and a verification challenge are different conditions. MISA does not inspect the widget, track clicks, retry it automatically or solve challenges.

Clearing results, starting Exa, changing company, leaving Explore Leads or losing discovery permission discards the embedded panel. The cooldown remains in effect. Google controls the frequency of challenges, including those related to shared network traffic.

**Time range support**

| Range | Google in MISA | External Google | Reddit with a phrase | Exa |
| --- | --- | --- | --- | --- |
| Past hour or 24 hours | Disabled | Native preset | Native preset | Rolling hours |
| Past 6 or 12 hours | Disabled | Disabled | Disabled | Rolling hours |
| Week, month or year | Calendar dates | Native preset | Native preset | 7, 30 or 365 days |
| This month, custom dates | Estimated dates | Estimated dates | Disabled | Disabled |
| All time | Yes | Yes | Yes | Yes |

Use the displayed calendar dates to check the intended period. Google uses [date operators](https://support.google.com/websearch/answer/2466433) on estimated page updates. Exact posting and reply times need checking on Reddit. For subreddit browsing without a search phrase, the native Reddit feed is available under All time. Changing a filter clears previous results. Google can ask for verification after repeated searches. No provider is queried automatically.

**Exa previews** runs one [Exa search](https://docs.exa.ai/reference/search) for indexed Reddit discussions. It requires discovery permission, `DISCOVERY_PROVIDER=exa` and a server-side `EXA_API_KEY` in discovery settings. The action may consume Exa credits even when filtering leaves no cards. Verify commercial use rights before using live data. Neither automatic API collection nor X is required. See the [preview plan and verification checklist](REDDIT-SEARCH-PREVIEWS.md).

Exa receives the search phrase, Reddit domain or subreddit path and any publication window. The list shows up to ten results with excerpts when available. Newest sorts those results by indexed publication time. Bounded windows exclude undated results. Comments require a direct comment permalink. If results are sparse, try posts, a wider date range or the direct Reddit link. Clicking a title opens Reddit in a separate tab. Save link stores the URL only.

## Direct browser search

Open Opportunity Intelligence → Explore Leads. Choose Reddit, enter a phrase or pick a company query, optionally enter a subreddit, then choose posts or comments, time range and sorting. A subreddit alone opens its latest activity. Reddit controls search results and time filters. Browser search requires no Reddit credentials.

Copy a discussion permalink from Reddit and use Save link. Users with review permission can add and remove links. The workspace stores up to 500 links per company, strips tracking parameters and never fetches the pasted page. Existing imported leads remain separate. Bookmarks share the workspace revision with settings and stay out of provider requests and campaign snapshots.

`OPPORTUNITY_BROWSER_ONLY` defaults to true. Restart the API and any running opportunity worker after upgrading. This mode pauses X, Reddit API collection, scheduled discovery, API publishing and sender account verification. The browser disables Verify & connect and displays “Account verification is paused in browser-only mode.” Disconnect remains available for existing connections. Existing campaign schedules are retained. Workers cancel queued API runs when processing them in this mode. Review enabled schedules before turning browser-only mode off, since overdue schedules can run when the worker resumes. Optional AI suggestions still use the configured provider when requested.

## Deployment order

1. Follow [the database procedure](../README-MISA.md). Verify the intended target, native backup and restore rehearsal, then upgrade through r13_0014 and r13_0015 (minimum Opportunity Intelligence schema; the current repository head is `r13_0021`). The first adds workspaces and leads. The second adds campaigns, runs, lead workflow and revision locking. Never manually stamp an unverified schema. No hosted database was migrated during development.
2. Deploy backend and frontend together. Grant company_context/read and the appropriate opportunities actions. Standard users have read, manage, discover, campaigns, review, draft, approve, analytics and export by default. Connection management and publication require separate connect and publish grants. Owner checks apply even to a privileged user. Competitor data also requires competitors/read.
3. Start with providers disabled. Select a company containing offerings. Save a manual watchlist, add customer phrases, configure filters, save a paused campaign and open run history. An unavailable connector should produce an explicit warning, never fabricated conversations.
4. Verify provider permissions, credits, allowed content processing and deletion obligations for the intended business use before enabling access. Test a single approved source and inspect its links, attribution, rate-limit errors, dates and data retention. Check costs independently.
5. For schedules and retention, invoke the following once per minute from a single deployment scheduler with the same secrets, database and Python environment as the API. Configure it to skip simultaneous invocations. Running this command performs due work and can incur costs or expire data.

```powershell
Set-Location backend
.\venv\Scripts\python.exe -m app.modules.opportunities.execution
```

The worker is one-shot. On-demand HTTP requests use FastAPI background tasks and can continue after navigation. The worker picks up queued runs and retries interrupted work after 30 minutes, stopping after two attempts. Each completed source is a checkpoint. Cancellation operates between calls and may not prevent a billed request already in flight. Poll run status and check warnings even when matches appear. Recurring schedules are elapsed intervals anchored to activation time. Use lookbacks at least as long as the interval, preferably with overlap. Monitor means alert on changed content or replies present in subsequent discovery runs. It does not install a streaming subscription.

## Settings

Use [.env.example](../.env.example) for defaults. Inject credentials through protected deployment settings. Never log or commit tokens.

| Setting | Meaning |
| --- | --- |
| OPPORTUNITY_REDDIT_ENABLED, OPPORTUNITY_REDDIT_TOKEN, OPPORTUNITY_REDDIT_AGENT | Approved Reddit OAuth bearer and identifying user agent. Refresh externally. |
| OPPORTUNITY_X_ENABLED, OPPORTUNITY_X_TOKEN, OPPORTUNITY_X_ARCHIVE | X read bearer, with archive opt-in only when enabled on the account. |
| OPPORTUNITY_AI_ANALYSIS | Allow conversation excerpts to be sent to Gemini for classification and reply generation. The explicit suggestion button uses company context independently through the existing chat configuration. |
| OPPORTUNITY_AI_BATCH_CENTS | Estimated cost of a ten-conversation batch. |
| OPPORTUNITY_DAILY_CENTS, OPPORTUNITY_MONTHLY_CENTS | User-wide UTC reservation limits for discovery runs across companies. |
| OPPORTUNITY_RETENTION_DAYS | Age from publication after which original lead content, account, notes and drafts are removed by the worker. Set a permitted duration and verify purge operation. |
| OPPORTUNITY_SENDERS | Secret JSON mapping each company UUID to its permitted sender handles and user-context bearer tokens. |
| OPPORTUNITY_PUBLISH_ENABLED | Separate publication switch. Keep off for development, previews and tests. |

Sender mapping shape using placeholders only

```json
{"company-uuid":{"@official":"user-access-token","u/official":"reddit-access-token"}}
```

Verify the actual signed-in identity in Outreach before connecting. Use only accounts authorized for that company. Disconnect removes the local association and invalidates drafts. Revoke credentials at the provider as well and rotate deployment secrets. API reads use deployment-level tokens. Sender credentials are provisioned outside the app. This implementation does not provide self-service OAuth consent or token renewal.

## Controls and limits

- Source syntax and approved context ownership are checked server-side. A provider run checks actual access. Invalid or private communities, incomplete paging, unavailable archives and disabled platforms produce warnings. The source watchlist accepts matching URLs and canonical r/ and # names.
- Maximum ten active sources per run. Source reads cover at most two pages per feed. The run's conversation allowance is shared among sources. Query and combined modes also use search endpoints where available. Reddit comments are filtered locally. Phrases use case-insensitive substring matching after retrieval. Unavailable parent text and language fields stay unknown. Unknown language is excluded when a language is required.
- X estimates reserve for the page maximum, author expansions and both feeds. AI discovery reserves configured batches. Estimates are conservative. They are not invoice reconciliation or an enforceable vendor spending cap. Separate suggestion, drafting and publishing requests are outside the discovery reservation. Configure hard vendor limits independently.
- Lead review and history are internal. A template or Gemini reply can be edited, copied or discarded. Confirm community rules before approving. Only an explicit publish action with the exact approved sender, text and lead can send a response. No scheduled job publishes. Ambiguous delivery is locked to prevent retries. Inspect the original thread before logging a manual contact. Blocked authors remain suppressed within the company.
- Removal redacts the lead, replaces its external ID with a company-specific fingerprint and retains suppression for restricted or contacted authors. The worker does not receive provider deletion events. A deployment requiring automated takedowns must add that integration before collection.
- Reports aggregate currently retained lead and run records, grouped by lead publication and run creation time respectively. Source and query attribution can overlap. Aggregated JSON includes matched terms and query text. Restrict exports accordingly. Reports & Analysis links to these reports. Existing versioned research reports require an actual research job and iteration.

## API map

All routes below use /api/v1/opportunities and the existing authenticated API. Use an owned company UUID for {company}.

| Method and path | Function |
| --- | --- |
| GET /access, GET /{company}?offset=0 | Visibility, workspace settings, accounts, 200 leads per page, latest 50 runs |
| PUT /{company}, POST /{company}/suggest | Versioned settings and reviewed AI suggestions |
| POST /{company}/run?asynchronous=true | Reserve capacity, snapshot settings and queue a bounded search |
| GET /{company}/runs/{id}, POST /{company}/runs/{id}/{cancel or retry} | Progress, results, cancel or retry incomplete sources |
| POST /{company}/campaigns, POST /{company}/campaigns/{id}/{action} | Create or edit, run, duplicate, pause, resume or delete |
| GET, PATCH, DELETE /{company}/leads/{id} | Review one lead, record feedback and follow-up, remove source data |
| POST /{company}/leads/{id}/outreach | Template, AI draft, edit, discard, approve, publish or record manual contact |
| POST /{company}/accounts | Verify and connect a provisioned sender when browser-only mode is off, or disconnect an existing connection |
| GET /{company}/analytics?days=30 | Aggregates, attribution, topic suggestions and optional export |
| GET /links/{kind}/{id} | Owner-checked resolution of notification links |

## Verification and recovery

From backend, run `venv\Scripts\python.exe -m pytest --noconftest tests/test_opportunities.py -q` for isolated provider fixtures and SQLite migrations. From frontend, run `npm test -- --watch=false` and `npm run build -- --configuration development`. Also run full backend regression, the optimized build, live approved test accounts and both deployment database checks before release.

To suspend the module, turn off read and publish flags, pause campaigns and stop queued discovery. Maintain necessary retention processing. For rollback, preserve evidence and backups, drain background jobs and roll back application and schema together using the established migration process. Downgrading r13_0015 discards campaigns, runs and workflow metadata. Downgrading r13_0014 discards leads and saved configuration. Prefer a verified restore if that information must survive.
