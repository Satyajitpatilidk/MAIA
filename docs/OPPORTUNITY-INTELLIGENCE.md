# Opportunity Intelligence implementation plan

15 December 2026 · ver-2 · MAIA repository · MISA application

This is the implementation and acceptance checklist. Work in milestone order, allowing independent work against test fixtures while provider access is pending. Update the delivery record below after each verified increment. Mark a milestone complete only when its acceptance criteria pass. Record partial coverage, tests, migrations, deviations and external blockers separately. Keep existing data, unrelated changes and applied migrations intact.

## Product contract

A user selects a company and offerings, finds recent public discussions that reveal a business need, examines evidence and decides whether to respond. ERP is a test case only. Support other industries without changing the discovery engine. Reuse approved company knowledge and keep owners and company contexts isolated at every layer. Score the opportunity in the conversation, avoid guessing personal details, and never invent a source, account or capability.

### Release 1 — Discovery and review

| ID | Work and acceptance criteria |
| --- | --- |
| OI-00 | Audit app, providers, search depth, authentication, approval, AI use, retention, publishing and costs. Document what is verified, account-specific or blocked. |
| OI-01 | Add owner-scoped persistence, migrations, provider flags, feature permissions, audit events and schema adoption exclusions. Test fresh install, existing upgrade, rollback and ownership denial. |
| OI-02 | Add a dedicated Opportunity Intelligence sidebar entry below Competitor Directory, breadcrumb and Angular routes under /opportunity-intelligence. Default to Lead Inbox. Keep light, dark, system and mobile layouts, accessible controls, deep links and company switch safety. |
| OI-03 | Select one owned company and all or selected products and services. Use company profile, growth profile, segments, locations, target markets, documents, website evidence and selected competitors. Flag missing context and stale recommendations after revisions. |
| OI-04 | Query Studio derives verified capabilities → customer pain points → symptoms → buying signals → platform searches. Generate industry-specific AI suggestions, editable manual queries, negatives, templates and per-offering assignments. Explain provenance, preserve edits on regeneration, enable and disable individually, measure effectiveness. |
| OI-05 | Watchlist supports manual r/ communities, # hashtags, pasted source URLs, keywords, AI recommendations with reasons, validation, groups and offering associations. Add, pause, resume, remove, select one/many/all, run immediately, monitor, inspect last success and click through to leads. Never silently remove manual sources. |
| OI-06 | Support the nine combinations below, save campaigns and show estimated work. Filter platform, published date, language, geography, type, intent, offering, minimum score and competitor. Set analysis count and spend bounds. Allow excluding reviewed, resolved, educational, promotional or known-customer content. |
| OI-07 | Reddit connector validates permitted communities, retrieves posts and comments with pagination, thread context, IDs, authors, timestamps and permalinks. Explicitly report private, inaccessible or partial coverage. |
| OI-08 | X connector supports hashtag and natural-language searches, replies and thread context, pagination and account links. Enforce recent/archive availability and cost limits. Never silently shorten a requested window. |
| OI-09 | Normalize permitted content and evidence, preserve source, query, run and method provenance, deduplicate within and across runs, track edits and removals. Store only permitted fields for the permitted duration. |
| OI-10 | Classify intent, severity, urgency and resolution. Match verified offering evidence. Show score breakdown, confidence, unknowns, reasoning and model version. Validate structured output and exclude unsupported claims. |
| OI-11 | Split inbox and detail pane, full-screen mobile detail, filter chips, sorting, paging, bulk internal actions and remembered preferences. Show original excerpt, parent, author/profile, direct link, source, age, match, rationale and next action. Save and reopen leads. Test the entire authorized discovery path. |

**Source selection** is independent of **analysis**. Manual searches only chosen user sources. AI searches selected recommendations. Hybrid combines both. A reviews all retrievable conversations within selected sources and limits. B applies selected generated or custom queries. Both unions A and B, preserves attribution and analyzes each unique item once. Never silently broaden a manual search or an empty query set.

Support last 1, 6, 12 and 24 hours, last 3, 7 and 30 days, today, this week, this month and custom date/times. Use UTC storage and user-local calendar boundaries. A fresh reply to an old thread qualifies by its own timestamp. Keep older parent material as context. Different authors in one thread stay distinct. One author may have different needs. Never merge identities across platforms by username alone.

Generate direct requests, recommendations, symptoms, hidden needs, alternatives, dissatisfaction, migration, integration, failed projects, price concerns, growth and urgency searches. Distinguish active buyer, recommendation seeker, unresolved need, replacement, migration, dissatisfaction, implementation, integration, budget, future need, education, resolved, promotion, competitor, spam and uncertain. Separate explicit facts, inferences and unknowns.

| Initial score factor | Maximum |
| --- | ---: |
| Verified offering relevance | 25 |
| Buying intent | 25 |
| Problem severity | 15 |
| Freshness | 15 |
| Ideal customer profile fit | 10 |
| Unresolved evidence | 10 |

Hot 85–100, warm 70–84, potential 50–69, insight 30–49, irrelevant 0–29. Confidence is independent. Calibrate with reviewed examples, decay freshness, retain permitted score history and reassess changes. Treat scores as ranking signals.

### Release 2 — Automation and management

| ID | Work and acceptance criteria |
| --- | --- |
| OI-12 | Saved Leads supports notes, tags, assignment where allowed, follow-up dates, lifecycle history, do-not-contact, dismissal and loss reasons. Excellent/relevant/irrelevant feedback adjusts company-specific recommendations. |
| OI-13 | Automation supports manual, hourly, 3/6/12-hour, daily, weekly, custom and permitted continuous schedules. Save, duplicate, edit, pause, resume, cancel, retry and monitor conversations. Durable checkpoints, overlap protection, late arrivals, bounded retries and background progress survive page exit. |
| OI-14 | Show source/run history, counts, partial failures, retry timing, API and AI consumption, estimates, actual costs, daily/monthly caps, concurrency and automatic budget pause. In-app alerts, digests and optional authorized email/team channels. |
| OI-15 | Use selected Competitor Directory entries to discover pricing, support, feature, implementation, renewal and switching signals. Distinguish frustration from intent and cite company capability evidence. |

Lifecycle runs from discovered through qualified, reviewed, saved, drafted, pending approval, contacted, responded and sales opportunity to converted or closed/lost. Allow dismissal at review. Feedback reasons include wrong industry, customer, region, resolved, promotional, educational, unsupported need, duplicate, contacted and other.

### Release 3 — Assisted outreach

| ID | Work and acceptance criteria |
| --- | --- |
| OI-16 | Outreach supports personalized, evidence-backed replies, tone, regenerate, edit, copy, open conversation, manual contact logging, follow-up and approval history. Disclose relevant affiliation. |
| OI-17 | Connect and revoke authorized company accounts. Check community and provider permissions, account identity, contact restrictions and duplicate interactions. Bind explicit approval to message, target and sender. Changes invalidate approval. Log outcomes. No mass replies, unsolicited automation or live publishing during tests. |

### Release 4 — Market intelligence and production rollout

| ID | Work and acceptance criteria |
| --- | --- |
| OI-18 | Aggregate pain points, vocabulary, objections, pricing, feature gaps, requirements and competitor trends. Link to Company Context, Growth Profile, Website Explorer, LinkedIn Analysis, Post Recommendations, AI Chat and Research Center. Review suggestions before applying them. |
| OI-19 | Analytics covers retrieved/analyzed counts, duplicates, qualified tiers, coverage, source/query/platform effectiveness, cost per lead, contacts, responses, conversions by source and offering, time to contact and losses. Reports include daily digest, weekly discovery, monthly market, complaints, pain points, source/query and campaign performance. Respect export permissions. |
| OI-20 | Verify regression, privacy, accessibility, large datasets, live provider limits, production database compatibility, deployment flags, rollback and operational documentation. Release only tested capabilities. |

## Engineering map

- Angular app.html, app.ts and app.routes.ts own navigation. Use features/opportunity-intelligence for the shell, discovery configuration and progress, inbox, detail, saved, watchlist, groups, queries, pain points, campaigns, runs, monitoring, outreach, approvals, insights and analytics. Reuse authenticated ApiService. Add corresponding child routes including leads/:id, sources/:id, campaigns/:id and runs/:id. Integrate admin, notifications, company and competitor shortcuts and reports.
- Design for first visit, no company, missing offerings, unavailable connection, empty results, running/partial/cancelled runs, quota and AI failures, removed evidence and permission denial. Distinguish preview, simulated, live and incomplete results. Keep earlier results available where permitted.
- FastAPI registers /api/v1/opportunities in app/main.py. Use typed requests, owner checks, feature overrides, audit and provider settings. Separate connectors from normalization, attribution, classification, matching, scoring, workers, monitoring, outreach and analytics. Reuse existing integrations, reports, notifications and optional research execution patterns. Preserve durable state independently of broker or browser.
- API families cover context, pain-points, sources and suggestions, source-groups, queries and generation, campaigns and run, runs/events/cancel/retry, leads/evidence/status/feedback/notes/monitor/drafts, outreach, insights, analytics, reports, usage and connections. Check read, discovery, source/query/campaign/lead management, approval, publishing, analytics, export, integrations and budget permissions server-side.
- Start after r13_0013 with new reversible Alembic revisions. Use misa_ tables and owner/context constraints. Proposed sequence is configuration, execution, evidence, lead management, automation/outreach, usage/insights. Confirm head before each migration. Include adoption, upgrade tests, indexes and cleanup. PostgreSQL is primary, SQL Server legacy and SQLite isolated tests.
- Logical entities include source/group/membership, pain point/query, campaign and associations, run/source/event/checkpoint/usage, conversation/match/evidence, lead/assessment/offering match/status/note/feedback/monitor/contact restriction, draft/approval/interaction and insight. Normalize high-volume relationships as delivered. Record physical schema choices below.
- Filter timestamps and duplicates before AI. Batch, cache permitted fingerprints, skip unchanged material and draft on request. Treat external text as untrusted. Validate outputs, keep secrets out of logs, isolate tenants, honor edits/deletions and avoid exporting restricted data.
- Update README-MISA.md, PROGRESS.md, DECISIONS.md, database notes, handoff, environment examples and dedicated API, scoring, automation, test and deployment references as each capability ships.

## Provider review — OI-00

| Provider | Verified documentation | Pending before live use |
| --- | --- | --- |
| Reddit | [Responsible Builder Policy](https://support.reddithelp.com/hc/en-us/articles/42728983564564-Responsible-Builder-Policy) requires approval for API access and explicit written approval for commercial use. | Verify approved commercial use for discovery, AI, retention, account display and outreach. Confirm contractual cost, granted scopes, quotas, comment coverage, deletion and community rules. No scraping fallback. |
| X | [Search documentation](https://docs.x.com/x-api/posts/search/introduction) limits recent search to seven days. Older coverage requires eligible full archive access. [Pricing](https://docs.x.com/x-api/getting-started/pricing) lists $0.005 per post read and $0.010 per user read at review. | Recheck [developer policy](https://docs.x.com/developer-terms/policy), approved use case, AI processing, account-specific prices, credits, limits, archive access, retention and response permissions. Do not treat documentation as authorization. |

## Verification and delivery log

Test all nine discovery combinations, time boundaries including fresh comments, duplicate attribution, multiple authors and needs, irrelevant/resolved discussions, unsupported claims, changed offerings, wrong owners, unavailable credentials, quotas, retries, cancellation, deletion, scheduling, budget exhaustion and duplicate/unapproved outreach. Include ERP and unrelated industries. Use isolated fixtures, migration tests, provider contract tests, Angular tests, responsive review and end-to-end regression. Never count simulated tests as live certification.

- 2026-12-15 · OI-00 partial. Reviewed Angular navigation, FastAPI routers, owner and permission patterns, Revision 13 head, research workers and public platform documentation. Account-specific approval and live validation remain open.
- 2026-12-15 · OI-01–06 partial. Added r13_0014, ownership constraints, version checks, audit, read/manage/discover/review permissions and the sidebar route. Added inbox, saved leads, watchlist, group selection, Query Studio, modes, time presets, custom dates and limits. One versioned configuration per company stores embedded source/query entries. The second table holds leads. Separate campaigns and normalized run history remain future migrations.
- 2026-12-15 · OI-07–12 partial. Added bounded synchronous read-only adapters, direct links, deduplication, internal status/notes and optional Gemini suggestions based on company, offerings, audience and markets. Query mode currently filters fetched text locally by phrase. Combined mode reuses the same retrieval and records both matches. This cannot find older matches beyond the fetched pages. The score uses explicit lexical rules in English and leaves unknown customer fit at zero. No AI lead classification, generated replies or automatic outreach yet.
- Verified on isolated SQLite with `cd backend` and `venv\Scripts\python.exe -m pytest --noconftest tests/test_opportunities.py -q`. Fourteen tests passed including fresh migration, downgrade, restored-copy verification, upgrade, mode matrix, permissions, deduplication, and mocked provider responses. The shared conftest imports LangGraph and Windows Application Control blocked the ormsgpack extension. Full backend regression remains open.
- Angular development build and all 75 frontend tests passed. The optimized build requires a Rolldown native binding that Windows Application Control blocked. No live provider requests, publishing, deployment database changes or live PostgreSQL/SQL Server verification were performed.

## Current implementation record · 15 December 2026

This section supersedes the initial increment above. See [deployment, APIs and recovery](OPPORTUNITY-OPERATIONS.md). Local code spans all four releases. Production acceptance remains open.

| Milestones | Delivered locally | Remaining validation or scope |
| --- | --- | --- |
| OI-00–02 | Official platform documentation review, capabilities and roles, owner scoping, r13_0014 and r13_0015, new sidebar page, eight tabs, lead and notification links, responsive layout | Commercial approval, account entitlements, mobile/browser and accessibility review, hosted migration and deployment |
| OI-03–06 | Company products, offerings, growth data, markets, audience, locations, website references, approved competitors, context-version checks, source groups, offering associations, AI suggestions, manual phrases, filters, nine combinations and estimates | Document contents are not mined for discovery. Source existence is checked during runs. Full query template history and per-setting restoration remain open. |
| OI-07–09 | Bounded Reddit and X retrieval, provider phrase searches, comment/reply filters, publication windows, pagination, deduplication, attribution, update checks, redaction and retention worker | Live comment and parent coverage, deletion synchronization and platform compliance. Thread context depends on fields returned by the provider. |
| OI-10–12 | Optional Gemini classification with validated excerpt and offering indices, English lexical fallback, transparent ranking, feedback, notes, tags, restrictions, follow-ups, activity history and bulk saves | Calibrate ranking with reviewed examples. Owner-private access has no team reassignment. |
| OI-13–15 | Saved campaign snapshots, background runs, scheduled worker, source checkpoints, interrupted-run recovery, in-app notifications, monitored-thread alerts, estimated reservations and competitor switching queries | No recurring service installed. Scheduling uses intervals, not streaming. No vendor invoice reconciliation, external email/team notifications or multi-worker load validation. |
| OI-16–17 | Templates and optional Gemini drafts, edit/copy, approval, exact-message validation, provisioned official accounts, explicit user publication and duplicate guards | No live publication. Deployment-provisioned tokens require external consent, rotation and revocation. No self-service OAuth onboarding. |
| OI-18–19 | Aggregates, recurring terms, competitor and source performance, response and conversion metrics, time windows, exports, post idea handoff, workspace shortcuts and Reports entry point | Dedicated aggregate reports rather than research-job versions. Deeper AI Chat, LinkedIn and Research Center data exchange, time-series trends and automatic digests remain open. |
| OI-20 | Automated development build, Angular regression and isolated backend tests. Added deployment and recovery notes. | Full application regression, production optimization, live credentials, production database targets, load testing and operational acceptance pending. |

### Verification

- All 76 tests across 18 Angular test files passed. The development build compiled successfully. The optimized build failed at chunk optimization. Windows Application Control blocked the installed native Rolldown binding.
- All 24 isolated opportunity tests passed. Coverage includes all discovery combinations, owner and version checks, fresh migration, downgrade and re-upgrade on disposable SQLite, scheduled execution, reservations, follow-up notifications, duplicate and removal controls, mock publication and invalidated approval. Full backend collection remains blocked by the existing LangGraph dependency on the ormsgpack binary rejected by Windows Application Control.
- No production migration, live platform collection, live Gemini request, actual message, recurring deployment, commit or push occurred. Existing untracked Uvicorn logs remain outside the change set.

### Hosted database update · 15 December 2026

After local verification, the operator authorized a direct upgrade of Hostinger PostgreSQL without backup or restore. The schema is now at r13_0015. Runtime privileges, all five new tables, the opportunity schema guard and API health passed verification. See [PostgreSQL operations](hostinger-postgresql-operations.md). This supersedes the earlier pending hosted migration status.
