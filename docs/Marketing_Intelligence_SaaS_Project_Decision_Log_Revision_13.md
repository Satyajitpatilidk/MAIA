# Marketing Intelligence SaaS — Project Decision Log

> [!IMPORTANT]
> **Historical Revision 13 log (through 19 December 2026).** For current decisions and status, see [DECISIONS.md](DECISIONS.md) and [PROGRESS.md](PROGRESS.md).
> - **Database decision superseded (30 December 2026):** Statements below describing **PostgreSQL or MySQL** as dual first-class supported databases (including Revision 11 notes and Section 21) are **superseded**, as is any earlier **SQL Server-only** statement. **PostgreSQL is primary**, **SQL Server is legacy/compatibility**, and **MySQL is not supported**.
> - **Section 30 superseded:** API key selection management (`r13_0021`) has been implemented; see [API-KEYS.md](API-KEYS.md).
> - Retained intact below for decision history.

**Purpose:** Running record of project requirements, architectural decisions, agent responsibilities, workflow behavior, open questions, and changes discussed in chat.\
**Last updated:** 19 December 2026\
**Current architecture document:** `Marketing_Intelligence_SaaS_Architecture_Documentation_Revision_13.docx`\
**Current build baseline:** MISA now supports multiple style guides per company and a private library of published posts. The hosted PostgreSQL database is at r13_0020. Section 29 supersedes the earlier account provisioning and password rules. The original Revision 13 specification remains the design baseline. The implementation record at the end identifies what has shipped and what still needs live validation. See [section 28](#28-implementation-update-for-18-december-2026).

---

## 1. Product direction

The project is a Marketing Intelligence SaaS that lets each customer maintain their own company context, discover competitors, collect permitted public website/social information, analyze it, and generate research outputs and reports.

The product is being designed as a **modular monolith** initially, not as a microservice for every agent.

### Current high-level stack

| Area | Current direction | Status / notes |
|---|---|---|
| Frontend | Angular | Current choice |
| Backend/API | Python + FastAPI | Current choice |
| Agent workflow | LangGraph | Confirmed direction |
| Background execution | Celery workers | Proposed architecture choice |
| AI planner and analysis brain | Provider-neutral LLM interface; multiple configured providers and one default | Confirmed direction |
| Search / source discovery | Exa API | Confirmed integration |
| Website mapping / crawling / extraction | Firecrawl API | Confirmed integration |
| Instagram data | Meta Instagram Graph API | Permission- and account-dependent |
| Application database | PostgreSQL or MySQL *(superseded 30 Dec 2026 — see top notice: PostgreSQL primary, SQL Server legacy, MySQL not supported)* | Both are first-class supported; one active engine is selected through `DATABASE_URL` |
| Queue / cache / transient event distribution | Redis | Not the durable source of truth |
| File storage | Persistent local filesystem | Replaces S3-compatible object storage |
| Migrations | Alembic | Proposed with SQLAlchemy |
| Live job progress | FastAPI WebSockets | Keep for progress and notifications only |

**Revision 11 database decision (supersedes earlier PostgreSQL-only recommendations) *(SUPERSEDED 30 December 2026 — PostgreSQL is primary, SQL Server is legacy, MySQL is not supported)*:** PostgreSQL and MySQL are both first-class supported application databases. One engine is selected per deployment through `DATABASE_URL`. The application uses SQLAlchemy 2.x and Alembic so the same domain models and migration chain can target either dialect. Existing application tables are inspected and versioned; missing tables are created by reviewed migrations; unrelated tables are never modified. The separate LangGraph checkpointer is not automatically interchangeable with the business database: use a supported checkpointer backend and configure it separately. See Section 21 below.

**Initial capacity assumption:** approximately 5–50 concurrent research jobs. This is a planning target, not a capacity guarantee; realistic load testing is required.

---

## 2. Account, roles and permissions

There are three intended roles:

### 2.1 Super Admin — Developer / platform owner

- The developer is the Super Admin.
- Creates Admin and SaaS User accounts.
- Assigns usernames, login IDs, roles and initial passwords.
- Activates, terminates and reactivates accounts.
- Only Super Admin controls account active/terminated status.
- Resets Admin and SaaS User passwords.
- Can access all customer data, including company contexts, competitor research, uploaded files, analysis outputs and reports.
- Controls platform configuration, integrations, agent availability/configuration, security, infrastructure, backup and maintenance.
- Controls which user-facing features/actions are enabled for SaaS Users.
- Can inspect logs, usage and audit history.

### 2.2 Admin — Business / operational lead

- Admin is the project/business head.
- Can access all SaaS customer data.
- Can monitor users, research jobs, execution status and platform usage.
- Can handle operational and customer-support issues.
- Cannot create accounts, assign roles, change login IDs, set/reset passwords, or activate/terminate/reactivate accounts under the current rules.
- Cannot change core infrastructure, platform secrets or security-critical configuration unless separately authorized.
- **Open:** access to customer data is confirmed, but whether Admin may edit/delete customer-owned content has not been decided. Do not infer write/delete authority from read/access authority.

### 2.3 SaaS User — Customer

- Uses their own independent account and private data area.
- Manages their own permitted Company Contexts, competitors, research, agent runs, analyses, reports and files.
- Cannot access another ordinary SaaS User's private data.
- Cannot create accounts, assign roles or change account status.
- Cannot change or reset their own password under the current scope; Super Admin handles resets.

### 2.4 Account provisioning and self-registration

- Super Admin assigns each Admin/User login ID and initial password.
- Public self-registration is not part of the current account-provisioning flow.
- Super Admin role-management rollout is deferred until project completion or explicit order.
- The first Super Admin needs a secure bootstrap/provisioning process; do not rely on public registration for this.

### 2.5 User account table

User-provided logical fields:

| User-provided field | Meaning / current rule |
|---|---|
| `username` | Display name assigned by Super Admin |
| `user_role` | `SUPER_ADMIN`, `ADMIN`, or `USER`; assigned by Super Admin |
| `user_id` | Unique login ID assigned by Super Admin |
| `pass` | Logical password field; actual database stores a secure password hash, not readable plaintext |
| `is_active` | `1` = active; `0` = terminated; constrain to only 0 or 1 |
| `datecreated` | Account creation timestamp |
| `datedisabled` | Most recent termination timestamp; initially NULL |
| `datetimepc` | Timestamp of initial password assignment and most recent Super Admin password reset |

**Password handling:** passwords must be hashed using a modern password-hashing algorithm with per-password salts. Never store plaintext or reversible passwords. Super Admin can set initial credentials and reset Admin/User passwords. Admin and SaaS User password changes are disabled for now.

### 2.6 Account termination, reactivation and status history

- New account: `is_active = 1`; set `datecreated`; `datedisabled = NULL`; set `datetimepc` when initial password is assigned.
- Termination by Super Admin: set `is_active = 0`; set `datedisabled` to the termination timestamp; append an account-status history record.
- Reactivation by Super Admin: set `is_active = 1`; **do not clear `datedisabled`**. It continues to show the most recent termination date; append a history record.
- Later termination: replace `datedisabled` with the newer termination timestamp and append another history record. Earlier status transitions remain in the history table.
- `account_status_history` should preserve prior/new active state, actor, timestamp and optional reason.
- An account with `is_active = 0` cannot sign in or use protected APIs.

---

## 3. Data ownership and collaboration

### Confirmed removals

- No shared workspaces.
- No organization membership or organization-wide shared data layer.
- No workspace membership/roles/invitations.
- No simultaneous collaborative editing.
- Remove Yjs, CRDT collaboration, collaborative editor provider/server, rich-text synchronization, collaborative document updates and collaboration presence.
- No collaboration-specific implementation phase.

### Retain

- Private, user-owned data.
- Normal single-user CRUD operations.
- Role-authorized Admin and Super Admin access to customer data.
- Useful audit logs and record revision history.
- Live job progress and notifications (these are not collaborative editing).

Every ordinary customer-owned record must be scoped to `owner_user_id` directly or through an owner-scoped parent. Derive the acting user from the authenticated session; do not trust a browser-supplied owner ID.

---

## 4. Company Context module

**Company Context is a tab/module in the website, not an agent.**

A SaaS User may have multiple independent Company Context records.

### Confirmed user actions

- Add Company Context.
- Edit Company Context.
- Switch the active/selected Company Context.
- SaaS Users cannot delete Company Context records under the current requirement.
- Super Admin chooses which customer-facing features/actions are enabled for users; enforce permissions in FastAPI, not only by hiding UI controls.

### Context behavior

- Each context can hold its own company identity, products/services, audience, locations/markets, positioning, tone, milestones, uploaded documents, website sources and reviewed insights.
- A research job may use a selected Company Context or may start from a free-form company name/URL where supported.
- Store the selected `company_context_id` on the research job and keep it fixed for the full job lifecycle. Switching contexts in the UI must not silently change a running job's context.
- Reader may suggest extracted facts/profile updates, but must not silently overwrite user-edited values. Merge/update behavior must be explicit and revisioned.

---

## 5. Agent architecture and responsibilities

### 5.1 Main principle

Agents are specialist capabilities behind a shared typed interface. Exa, Firecrawl, configured LLM provider and Meta Graph API are **integrations/tools**, not agents.

- Agents receive typed inputs and return structured outputs with evidence, provenance, warnings and usage.
- Agents do not write directly to the application relational database (PostgreSQL or MySQL).
- External provider calls go through `integrations/` adapters.
- The LangGraph workflow validates, routes and persists agent results.

### 5.2 Reader Agent

**Purpose:** Read supplied information and extract facts, insights and structured context.

Inputs may include:
- Uploaded company or competitor documents.
- User-pasted text.
- Webpage content collected by Crawler.
- Other permitted text/document content.

Responsibilities:
- Extract company identity, products/services, target audience, positioning, mission/background and relevant milestones.
- Identify useful business/marketing insights.
- Identify gaps, ambiguity, contradictions and unsupported details.
- Produce structured facts and suggested profile fields with source references and confidence/limitations.

Boundary:
- Reader does not crawl websites itself.
- Reader is an agent; Company Context is a website module.

### 5.3 Crawler Agent

**Purpose:** Collect website content from supplied or discovered URLs.

- Exa: discover relevant websites/pages and provide source candidates/evidence.
- Firecrawl: map, crawl and scrape allowed websites within configured scope/limits.
- Return page text/content, metadata, links, canonical source URLs and collection timestamps.
- Use bounded page counts, domains, depth, timeouts, retries and rate-limit handling.
- Pass collected content to Reader or to a model-based analysis step as appropriate.

**Important boundary:** configured LLM provider may interpret/extract from content already retrieved, but it is not an automatic network-fetch replacement for Firecrawl. When a provider is rate-limited, use bounded retries, queueing, backoff or an alternative with equivalent permitted capability. Preserve partial coverage and report gaps.

### 5.4 Discover Agent

Two entry modes:

- **Company Context mode:** use the selected user's Company Context to discover its competitors.
- **Company-name mode:** accept any company name supplied by the user, even when no saved Company Context exists.

Geographic and market discovery order/scope:
1. Local / nearby competitors.
2. City-wide competitors.
3. State-wide competitors.
4. National competitors / major market players.
5. Global / international market leaders and competitors.

Output should include, where discoverable:
- Company name and website.
- Location and geographic tier.
- Industry/category and product/service overlap.
- Direct/indirect competitor classification.
- Why it is considered a competitor.
- Evidence URLs/source references.
- Confidence and missing-information notes.

Boundary: Discover finds candidate competitors; it does not crawl every candidate website. Crawler collects deeper website content after the candidate is selected/approved or otherwise authorized by the workflow.

### 5.5 Instagram collection Agent

**Purpose:** Resolve/verify a company's Instagram account and collect permitted profile/post data.

Target workflow:
1. Resolve possible account from a company name, company website, user-provided handle or permitted source evidence.
2. Show account-match evidence and resolve ambiguity; do not silently choose between similarly named accounts.
3. Use permitted Meta Instagram Graph API capabilities to collect available professional-account profile and post information.
4. Collect available caption, post URL/permalink, timestamp, media type, metrics and media references. Missing metrics remain null/blank, not zero.
5. Pass post metadata/captions to Social Post Analyst for classification.
6. Fetch/stream selected media only when deeper analysis is useful and permitted.
7. Offer explicit Download/Save action. Only on user request and after rights/permission checks should original media be stored permanently under the user's local file structure.

Existing `iig_discovery.zip` baseline (reviewed in chat): the prototype accepts a known Instagram username, retrieves professional-account profile/post information, supports CSV output, exposes media information and can download an individual media item or all items of a post as ZIP. It does not yet provide company-name-to-account discovery or configured LLM provider-based post classification/multimodal analysis. The ZIP also contains a separate Facebook Page module; keep Facebook as a separate integration/agent rather than merging it into Instagram.

Meta note: an App Secret is not a substitute for a Graph API access token. Actual access depends on account type, token, scopes, app review and current Meta API capabilities. Do not assume access to arbitrary personal/private Instagram accounts.

### 5.6 Social Post Analyst

**Purpose:** Classify posts and decide which posts merit deeper analysis.

Caption/metadata-first classification examples:
- Promotional.
- Deals/offers.
- Educational.
- Professional / industry updates.
- Festivals / wishes.
- Announcements.
- Recruitment.
- Brand-building.
- Other or mixed categories.

- Classify and assess usefulness without downloading every original image/video.
- For relevant posts, request permitted media stream/reference for deeper image/video understanding.
- Do not automatically retain original competitor media.
- Persist analysis, labels, evidence and source links separately from original media.

### 5.7 Synthesizer

- Combines supported outputs from multiple agents into a comparison, summary or report.
- Uses only sourced findings and evidence references.
- Identifies gaps, conflicting sources, uncertainty and limitations.
- Must not invent facts or imply completeness where coverage is partial.

### 5.8 Competitor Profiler decision

A separate Competitor Profiler agent is **not included initially**. Competitor profiling begins as a Reader task/schema to avoid duplicate evidence extraction and interpretation. Split it later only if it develops a genuinely distinct capability.

---

## 6. LangGraph orchestration — confirmed direction

### 6.1 Selected approach: Plan and Replan (Option B)

configured LLM provider plans the next step, an agent executes, the result is persisted, and configured LLM provider replans using the new outputs, evidence gaps, user feedback and remaining budget.

This continues until:
- The user explicitly marks the research satisfactory / selects Finish;
- The user stops the current iteration; or
- A safety, time, cost or execution limit is reached and the system pauses with a clear explanation.

**configured LLM provider cannot declare the user satisfied.** The user's explicit decision is authoritative.

### 6.2 Responsibility split

| Component | Responsibility |
|---|---|
| configured LLM provider | Understand the task, propose the next eligible agent/action, identify gaps, explain uncertainty and recommend whether more research may help |
| LangGraph | Maintain typed state, route among registered nodes, manage loops/parallel branches, checkpoints and pause/resume interrupts |
| Python policy/application | Validate role/feature permissions, agent registration, dependencies, schemas, inputs, source/platform rules and hard budgets |
| Specialist agents | Perform bounded tasks and return structured results; no arbitrary dispatch or direct database writes |
| Celery | Execute the long-running graph in a background worker |
| FastAPI | Create jobs, authenticate/authorize commands, expose user controls and progress APIs/events |
| Configured application database (PostgreSQL/MySQL) | Store durable job/iteration/business records, results and audit records. LangGraph checkpoint persistence is configured independently through a supported checkpointer adapter. |
| Redis | Queue/broker/cache/transient event distribution; not the permanent source of truth |

### 6.3 Dynamic, not a fixed pipeline

- configured LLM provider may choose Reader, Crawler or Discover first depending on available input.
- A later agent can run only after required inputs/dependencies exist (e.g. Crawler needs a URL; Instagram needs a candidate account/handle and permitted API access).
- Eligible independent steps may run in parallel where dependencies and budgets allow.
- The graph topology and available execution nodes are defined in code. The route/order through registered capabilities is dynamic.
- configured LLM provider cannot create executable Python, arbitrary import paths, unregistered agents, or unrestricted tools at runtime.
- Initial recommended implementation: one validated dispatcher node that invokes only approved entries from an agent registry, with per-agent run records. Registered per-agent graph nodes can be used if/when they improve observability or control.

### 6.4 State, nodes, edges and checkpoints

- **State:** small, typed, serializable current job/iteration data and references.
- **Nodes:** initialize, load context, plan, validate plan, dispatch, validate/persist results, evaluate evidence/gaps, inspect user controls/budgets, await user review, finalize.
- **Edges:** conditional routes and loops among those nodes.
- **Checkpoint:** durable state for recovery/resume at safe boundaries.

State should include job/iteration/thread IDs, owner user ID, optional Company Context ID and snapshot reference, user request/goal, structured planner proposal, current/completed/failed agent runs, source/result references, user feedback and control flags, budget counters, lifecycle status and error/final export references.

Do not place API secrets, access tokens, large original documents/media or huge response bodies in graph state. Store durable structured metadata in the configured PostgreSQL/MySQL application database, retained file bytes in local storage, and reference them by record ID/path.

### 6.5 Required loop

1. FastAPI authenticates/authorizes and creates durable job and iteration records.
2. Celery starts the graph using the iteration's stable `thread_id`.
3. Load the selected Company Context snapshot and permitted evidence/context.
4. configured LLM provider returns a structured next-step plan (agent IDs, objective, input refs, dependencies, expected schema/output, reason, estimated usage and stop/review recommendation).
5. Python/LangGraph validates the proposal.
6. Dispatch approved registered agent(s).
7. Validate output schema and provenance; persist result, agent run, source refs and usage before the next configured LLM provider planning call.
8. Evaluate coverage, freshness, duplicates, contradictions, unsupported claims and evidence gaps.
9. Check user commands and budgets.
10. Replan and loop, or wait for user review when appropriate.
11. Only explicit user acceptance marks the research accepted/completed.

### 6.6 User controls available for their own research

| Control | Required behavior |
|---|---|
| Pause | Cooperatively pause at a safe boundary after committing latest result/checkpoint; an external network call may not be interruptible mid-request |
| Resume | Continue the same iteration from its latest durable checkpoint using the same `thread_id` |
| Stop | Permanently stop the current execution/iteration at a safe boundary; preserve all completed and partial results, evidence and checkpoints |
| Reanalyze | Start a new iteration with a new `iteration_id` and `thread_id`; seed configured LLM provider with prior persisted findings and the user's corrections; keep old iterations immutable |
| Download | Export the latest durably persisted snapshot even while running/stopped; label non-accepted output as `PARTIAL` / `INCOMPLETE` and include snapshot time/status |
| Continue / feedback | Let the user add corrections, missing topics or scope changes; store feedback and let configured LLM provider replan within remaining limits |
| Satisfied / Finish | Only an explicit user action (or an authorized administrator acting with an audit record) accepts the results and freezes the accepted report revision |

The job owner controls their own jobs. Admin/Super Admin cross-user actions must follow their authorized role and be recorded in audit logs.

### 6.7 Iterations and persistence rules

- One `research_job` may have multiple immutable `research_iterations`.
- Resume a paused iteration with its existing `thread_id`.
- Every Reanalyze action creates a new iteration and new `thread_id`; it does not overwrite prior findings.
- Persist agent outputs and source provenance before asking configured LLM provider to replan.
- Use a durable production LangGraph checkpointer (PostgreSQL or another approved durable backend); in-memory checkpoints are for development/tests only.
- Keep business/job/result records separate from checkpoint blobs. Suggested durable records include `research_jobs`, `research_iterations`, `agent_runs`, `agent_steps`, `job_events`, `research_sources`, `research_results`, `report_revisions`, and export metadata.
- Use idempotency keys and deduplication so retries/restarts do not create duplicate records, downloads or API charges.
- Version graph/state schemas and plan how in-flight checkpoints are handled across deployments.

### 6.8 Safety, budgets and quality gates

Hard per-iteration limits must cover:
- Total agent executions and planner/replan cycles.
- Recursion depth and parallel fan-out.
- Page/post counts and media volume/bytes.
- configured LLM provider tokens and estimated provider/API spend.
- Retry counts and wall-clock duration.

Use per-user quotas because there are no organizations/shared workspaces. Super Admin platform ceilings remain authoritative.

When a limit is reached:
- Pause with `LIMIT_REACHED` and explain the reason.
- Show usage and remaining budget where available.
- Preserve partial results and allow an authorized next action.
- Never silently exceed a budget or call incomplete research successful.

Quality controls:
- Detect duplicate canonical URLs, content hashes and already completed agent tasks.
- Reuse still-valid evidence unless stale or explicitly refreshed.
- Require source/document ID, retrieval time and evidence reference for factual claims.
- Flag unsupported claims, stale sources and contradictions.
- Missing metrics are null/blank, not zero.
- Treat configured LLM provider output as a proposal; validate it against schemas, permissions, dependencies and evidence.
- Use bounded retries/backoff; if a provider remains unavailable, preserve partial coverage and report the unavailable part.

### 6.9 Progress and failure handling

- Stream safe job/iteration/agent status, current step, concise activity summaries, retry/error notices, usage/budget summaries and review requests to Angular.
- Persist important events durably before/alongside transient Redis/WebSocket delivery. On reconnect, fetch durable status and then resume streaming.
- Do not expose configured LLM provider private chain-of-thought. Show user-relevant explanations, chosen action summaries, evidence, limitations and progress.
- Handle pause/stop at safe boundaries; external calls may not stop instantaneously.
- Distinguish `PAUSED`, `STOPPED`, `LIMIT_REACHED`, `FAILED` and user-accepted `COMPLETED` states. A technical failure or budget stop does not mean the user is satisfied.

---

## 7. Local file storage and retention

S3-compatible object storage has been removed from the design. Use persistent local filesystem storage on the backend host or a persistent mounted disk.

### Required logical structure

```text
storage/
  <username>/
    <YYYY-MM-DD_HH-mm-ss>/
      permanent/
        <files...>
```

- Username identifies the user's storage area.
- Date-time groups a particular upload/research/file-producing event.
- `permanent/` contains retained files.
- Sanitize username for display; use immutable `user_id` as the real ownership key and consider including it in physical folder names to avoid collisions/username changes.
- Server generates paths; clients never choose arbitrary filesystem paths.

### Stored files

- User-uploaded company documents and assets.
- Explicitly downloaded/saved competitor media, only where source/platform rights permit permanent retention.
- Generated reports (PDF, DOCX, XLSX, CSV, etc.).
- User-requested exports and research packages.
- Retained analysis artifacts (e.g. extracted frames/transcripts) where needed.

The configured PostgreSQL/MySQL application database stores file metadata, owner ID, original name, relative path, MIME type, size, category, source/job reference and timestamps. Actual file bytes are stored on local disk.

**Retention:** files placed in the permanent structure remain indefinitely by default; do not run automatic cleanup/TTL deletion against retained files. Public availability of a post or a URL does not automatically grant media download or retention rights. If media cannot legally/permissibly be stored, keep only permitted metadata, source links and analysis outputs.

Back up database metadata and local files together. Monitor disk space. If FastAPI and Celery run on separate hosts, they must share the same persistent mounted filesystem; one-host deployment is simplest initially.

---

## 8. Open decisions / risks to revisit

1. Confirm PostgreSQL and MySQL as first-class supported application database engines, selected per deployment through `DATABASE_URL`; implement both in the CI matrix.
2. Define exact Super Admin-managed feature permission keys and defaults.
3. Define whether Admin can edit/delete customer-owned records; cross-user data access is confirmed, write/delete scope is open.
4. Define a secure initial-password delivery/reset process; no plaintext password storage.
5. Define the secure Super Admin bootstrap method.
6. Decide whether a Super Admin can delete Company Contexts and what retention/recovery applies; SaaS User deletion is disabled now.
7. Define Company Context revision/merge rules so Reader suggestions do not overwrite manually edited information.
8. Confirm local-disk backup, disaster recovery, capacity monitoring and production multi-host storage approach.
9. Confirm Meta app review, account eligibility, scopes, API version and token lifecycle before production Instagram collection.
10. Define ambiguous Instagram account matching and user-confirmation flow.
11. Choose numeric caps for agent calls, planning loops, tokens, API spend, page/post/media limits, retries and wall-clock duration.
12. Confirm final workflow state schema, checkpoint backend and migration policy for in-flight graph versions.
13. Evaluate PostgreSQL + pgvector versus a separate vector database after estimating embedding count/query workload.
14. Define source/platform-specific rights checks for media download and permanent retention.
15. Validate target 5–50 concurrent job assumption through load tests.
16. Confirm whether more than one Super Admin account will exist (developers is plural in the role table; earlier text says "the developer"). With two or more, one can reset the other's password.
17. Choose who may delete retained files and records (for example Super Admin only) and whether deleted items go to a recoverable trash first.
18. Choose per-user storage quotas, disk-space alert thresholds and the allowed upload file types and size limit.
19. Choose login protection values: failed-attempt limit, lockout duration and session timeout.
20. Confirm the data-protection position with the company's compliance owner (see 11.1). No legal review has been done in chat.

---

## 9. Change history

| Revision / discussion | Changes captured |
|---|---|
| Original architecture baseline | Angular, FastAPI, LangGraph, Celery, PostgreSQL recommendation, Redis, WebSockets, Yjs collaboration, shared workspaces and S3-compatible object storage were proposed. |
| Requirement change — collaboration | User rejected collaborative editing. Remove Yjs/CRDT, collaboration provider/server, simultaneous editing and collaboration-specific data/workflows. |
| Requirement change — tenancy | User rejected shared workspaces and shared company/research data. Move to independent user-owned data. Remove organization membership/invitations/workspace membership. |
| Requirement change — files | Replace S3 with local filesystem. Use username/date-time/permanent folder structure; retained files do not expire automatically. |
| Role discussion | Define Super Admin (developer), Admin (head) and SaaS User. Super Admin provisions credentials and controls accounts; Admin and Super Admin can access customer data; Super Admin alone resets Admin/User passwords and changes active status. |
| Account schema discussion | Record username, user_role, user_id, pass/password hash, is_active, datecreated, datedisabled and datetimepc. Preserve status transitions in separate account-status history; reactivation does not clear latest datedisabled. datetimepc records initial password assignment and latest reset. |
| Agent discussion | Define Reader, Crawler, Discover and Instagram; add Social Post Analyst and Synthesizer; defer separate Competitor Profiler. Exa, Firecrawl, configured LLM provider and Meta Graph are integrations/tools, not agents. |
| Company Context discussion | Company Context is a website module, not an agent. Users can add, edit and switch contexts; SaaS Users cannot delete. Multiple contexts per user; each job binds to its selected context. Super Admin controls feature permissions. |
| Agent behavior discussion | Discover supports Company Context or arbitrary company-name input and local/city/state/national/global competitor discovery. Instagram resolves accounts, collects permitted posts, classifies caption/metadata first, analyzes selected media without permanent retention, and provides explicit download/save. |
| LangGraph decision | User selected Option B: configured LLM provider plan-and-replan after agent results. Research continues until the user explicitly marks it satisfactory or stops it. |
| Research controls | Confirmed pause, resume, stop, reanalyze, download, continue/feedback and explicit Satisfied/Finish controls. Stop preserves results; Reanalyze creates a new immutable iteration/thread. Downloads may contain partial snapshots and must be labelled. |
| LangGraph safeguards | Add persistent checkpointing, typed state, registered dispatcher, input/dependency/permission validation, per-user budgets, idempotency, duplicate detection, evidence validation, progress streaming and bounded retries/timeouts. |
| Architecture Revision 4 | Consolidated the above decisions into the 25-page architecture document, including a new LangGraph orchestration section. |
| Workflow review, 28 Nov 2026 | Confirmed: internal-only company tool and role-to-people mapping; Instagram handle found by company-page crawl then Exa name search, with a clear "not found" message; media analysed by post shortcode/ID without saving, saving only by the person's choice; paused or review-waiting jobs must not hold a Celery worker; new crawl URLs come only from the user; planning loop is not built before numeric limits exist (default one pass, then ask). Proposed, awaiting confirmation: local-storage safeguards, test fixtures, prompt/model version on agent runs, tiered discovery approval. See section 11. |
| Claude workflow review, 28 Nov 2026 | Added a no-build discussion-only status; captured conflicts in earlier ZIPs/code with the current requirements, potentially reusable provider/crawler/safety pieces as Claude-reported but unverified, refined Instagram account resolution and media handling, clarified Celery worker release on pause/review, confirmed user-only crawl URL control and one-pass-before-budget-gated-replanning, and expanded proposed local-storage/testing/provenance/discovery safeguards. See section 12. |

---

## 10. Working rules for future project discussions

- Treat confirmed requirements as current baseline until the user explicitly changes them.
- Keep proposed architecture separate from implemented functionality.
- Mark unresolved items as open; do not silently decide them.
- Challenge unnecessary complexity, overlapping agent responsibilities, unsafe automation and unsupported assumptions.
- Update this Markdown decision log when new decisions are made. When the user requests the MD file, provide the latest version.
- Update the DOCX architecture only when the user asks to add/revise documentation or explicitly approves a documentation update.

---

## 11. Decisions from the workflow review — 28 November 2026

### 11.1 Deployment context and roles (confirmed by the user)

This is a private project used only inside the company. It is not a public SaaS.

| Role | Who uses it |
|---|---|
| Super Admin | Developers |
| Admin | Head / lead |
| User | Marketing team |

- Passwords are stored as hashes in the company-controlled database (never readable or reversible).
- User's position: because only company staff use it, data-protection law concerns do not apply. **No legal review was performed in chat; confirm with the company's compliance owner (open decision 20).** Employee accounts, personal data in competitor posts, and company data sent to configured LLM provider, Exa and Firecrawl remain relevant to that review.
- Recovery of a lost Super Admin password: a server-side reset script run by someone with server/database access (a stored hash cannot be read back). If several Super Admin accounts exist, another one can reset it. This refines open decisions 4 and 5 and does not close them.

### 11.2 Instagram handling (confirmed)

1. Find the company's Instagram account by (a) looking for social links on the company page the user supplied or approved, then (b) searching the company name with Exa for social profiles.
2. If nothing is found, show the user a clear "no Instagram account found" message and skip Instagram. Do not guess.
3. Treat a found handle as a **candidate** the user confirms before any Graph API call; do not silently choose between similar accounts.
4. Show a different message when an account is found but cannot be read (personal, private or not a professional account).
5. Media is **analysed, not saved**, using the post shortcode or media ID. Saving is the person's own explicit choice, only after the rights/permission check in section 7.
6. Before building the Instagram agent, verify Meta's current Graph API documentation (Business Discovery capabilities, scopes, app review, token lifecycle, rate limits).

### 11.3 Paused jobs must not hold Celery workers (new explicit requirement)

- When a job is paused, waiting for user review, or has reached `LIMIT_REACHED`, the graph writes its latest checkpoint to the separately configured LangGraph checkpoint store, the Celery task **ends** and the worker is released. The job/waiting status is persisted in the configured PostgreSQL/MySQL application database.
- The waiting job state lives in the configured PostgreSQL/MySQL application database, not in a worker process or memory. Graph snapshots live in the separately configured LangGraph checkpoint backend.
- Resume (or the user's next action) enqueues a **new** Celery task that continues from the latest checkpoint with the same `thread_id`.
- Download and status views read the durable snapshot, so they work while no worker is running.

### 11.4 Crawl URL control (confirmed)

- New URLs to crawl come **only from the user** (supplied directly, or candidates the user approves).
- configured LLM provider may propose a next step but cannot introduce new crawl targets by itself.
- Fetched page text is treated as untrusted data and never as instructions.
- Each job keeps its own allowed domain/URL list.

### 11.5 Planning-loop default (confirmed implementation gate; target behavior remains plan-and-replan)

- **Target behavior:** configured LLM provider should eventually plan and replan using each completed agent's results and the user's feedback. The user's explicit satisfaction decision remains authoritative.
- **Implementation gate:** do not build/enable repeated planning loops until numeric limits (open decision 11) are selected and tested.
- **Initial behavior:** run one planning pass, execute the approved bounded work, show the results, and ask the user whether to continue/reanalyze.
- After numeric limits are agreed, the dynamic plan-and-replan loop can be enabled within those hard limits.
- This is not a change from Option B; it is a staged implementation rule to prevent uncontrolled cost or endless loops.

### 11.6 Proposed local-storage safeguards (local storage is mandatory; safeguards await confirmation)

The user has confirmed that local filesystem storage is required. The following are recommended engineering safeguards, not yet all approved as detailed requirements:

- **Retention/deletion:** do not apply automatic TTL cleanup to permanent user files. Keep files indefinitely by default. Define a deliberate, audited deletion workflow with narrowly assigned permissions and, if useful, a recoverable holding area. Who can delete which files remains open (decision 17). Source/platform restrictions on competitor media still apply even when the user asks to save it.
- **Database/file consistency:** write to a server-generated temporary file on the same filesystem, validate the completed write, calculate checksum and size, then atomically rename it into its final path and commit the metadata record. Handle database-write failures and orphan files with a reconciliation process. A scheduled audit should report (not automatically delete) files without metadata and metadata rows whose files are missing.
- **Backups/recovery:** back up application database metadata and the local storage directory as one coordinated recovery point. Document restore order and test restores periodically; an untested backup is not a proven recovery plan.
- **Disk capacity:** define per-user quotas and a minimum free-space reserve. Check capacity before accepting uploads/downloads/generated files. Consider warning thresholds around 80% and 90% of the configured storage limit, then refuse new writes cleanly at the hard limit rather than producing partial files. A dedicated disk/partition is preferable where practical. Exact quotas and thresholds remain open.
- **Upload validation:** define allowed file types and maximum sizes; validate extension, MIME type and file signature where possible; use random server-generated physical filenames; keep the original filename as metadata; prevent path traversal; and serve files only through authenticated, owner-authorized endpoints (never a public static folder). Malware scanning may be added based on deployment risk.
- **Folder identity:** include immutable `user_id` in the physical directory path, with username as a readable label only. Usernames can change or collide; they must not be the ownership key.
- **Multi-process access:** if FastAPI and Celery run on different hosts, both must use the same persistent mounted filesystem. Do not assume a local path on one machine is visible on another. A single-host deployment is simpler initially.

### 11.7 Proposed engineering notes (awaiting confirmation)

- **Test fixtures:** capture representative real configured LLM provider, Exa and Firecrawl responses as sanitized fixtures, then replay them in automated tests. Assert schemas, source/provenance rules, routing decisions and safety constraints rather than exact natural-language wording. Keep a separate manual live-check script for real API keys so normal tests do not depend on provider availability or incur unnecessary charges.
- **Provider contract tests:** use mock/fake HTTP servers to test request shapes, authentication headers, error handling, retries, rate limits and response parsing. Passing fake-server tests does not prove that a provider integration works with real credentials or current provider APIs.
- **Run provenance:** store prompt version/hash, provider, model name/version, output-schema version, input hash, source references, collection time, token/usage totals, latency and retry count on every agent run. This helps explain why a later run differs. Avoid storing secrets or unnecessary sensitive input copies in run metadata.
- **Tiered discovery:** after each geographic tier (local, city, state, national, global), show candidate results and estimated/actual search usage. Ask the user before widening to the next tier, with per-tier and per-job limits. This is a proposed cost-control and review point, not yet a confirmed UI requirement.
- **Login protection:** rate-limit repeated failed sign-ins, apply a sensible lockout/backoff policy and expire sessions after a defined period. Exact thresholds and timeout values remain open (decision 19).
- **Super Admin recovery:** a password hash cannot be retrieved as the original password. Provide a documented, server-side recovery/reset procedure that creates a new hash for the Super Admin account; restrict this procedure to trusted server/database operators and audit its use. A second Super Admin can also reset the first if multiple Super Admin accounts are allowed. The exact bootstrap/recovery operation still needs confirmation.

---

## 12. Claude workflow review and follow-up discussion — 28 November 2026

**Source:** User-provided chat transcript `from sidechick claude.txt`. This section records the user's decisions and distinguishes them from Claude's assessments/recommendations. Statements about the contents or test status of prior code are Claude-reported and have not been independently verified in this log update.

### 12.1 Current work mode — discussion only

- The user explicitly said: **“Let's chat, for now not build.”**
- Do not restructure repositories, modify application code, run migrations, or begin implementation unless the user explicitly gives a new build instruction.
- Continue requirements analysis, architecture discussion and decision-log updates only.

### 12.2 Claude's review of the previous implementation artifacts (reported; verify before reuse)

Claude reported that earlier ZIPs/code it inspected do not match the latest requirements:

- The earlier project structure reportedly contains organizations/workspaces, organization roles and public sign-up. These conflict with the current private, per-user ownership model and Super Admin-provisioned accounts.
- The earlier storage structure reportedly assumes S3-compatible storage, conflicting with the mandatory local filesystem design.
- The earlier workflow reportedly uses a fixed collect-then-analyze pipeline, conflicting with the target configured LLM provider plan-and-replan design (which remains gated until numeric limits are chosen).
- The earlier Reader reportedly fetches URLs itself. This conflicts with the separation that Reader reads supplied/collected content while Crawler performs website collection.
- Company Context and Competitor Profiler were reportedly implemented as AI agents. Current requirements define Company Context as a website module and defer a separate Competitor Profiler agent.
- Therefore, do not assume the earlier ZIPs are a safe base for continued development. Reassess any component against this decision log before reuse.

Claude also reported the following potentially reusable pieces:

- A configured LLM provider/Exa/Firecrawl provider layer reportedly passed eight request-shape tests against fake servers. It has not been verified with real API credentials; fake-server tests do not prove live provider compatibility.
- A Firecrawl crawler agent was reportedly present.
- Source checking, treating fetched page text as untrusted data, and content-size caps were reportedly present.
- Docker and PostgreSQL setup on the development machine were reportedly reusable.
- Claude reported one remaining failing test and said the work was not packaged. These statements are not independently verified here; inspect the actual repository and test output before relying on them.

### 12.3 Instagram account discovery and status messages (confirmed/refined)

1. Start with the company page/website URL supplied or approved by the user. Crawl that page within the user's allowed URL scope and look for social links, including Instagram.
2. If the company page does not reveal an Instagram link, use Exa to search the company name for possible social-profile results.
3. If no credible Instagram candidate is found, show a clear UI message such as **“No Instagram account found”** and skip the Instagram step. Do not guess or fabricate a handle.
4. A discovered handle is a candidate, not confirmed identity. Ask the user to confirm the account before making Graph API calls, especially where multiple similarly named accounts exist.
5. Distinguish **account not found** from **account found but unavailable/unreadable** (for example, personal/private/non-professional account, unsupported account relationship, insufficient permissions or missing API access). Explain the relevant limitation in the UI rather than showing the same message for both cases.
6. Analyze a post using its shortcode or media ID where the API and permissions support it. The analysis flow should not permanently save the original media by default.
7. Saving/downloading original media is the individual user's explicit choice and remains subject to applicable platform permissions/terms and source-specific rights checks. A user request alone does not override those restrictions.
8. Verify current Meta API documentation, supported account types, scopes, app review, token handling, rate limits and supported media fields before implementation.

### 12.4 Company-internal deployment and data-protection position

- The user clarified that this is a private internal company project, not a public SaaS.
- Role mapping: **Super Admin = developers; Admin = head/lead; User = marketing team.**
- The user believes that because only company staff use the tool, the DPDP Act does not apply. Record this as the user's position, not as a verified legal conclusion. No legal review was performed in this chat.
- Internal-only use does not remove the need to protect employee account information, customer/company information, personal information that may appear in public competitor content, or data sent to external providers such as configured LLM provider, Exa and Firecrawl. The company's compliance owner should confirm the applicable obligations and provider data handling before production use.
- Passwords remain hashed in the company-controlled database. Being stored in a database does not mean a forgotten password can be read back: secure hashes are deliberately non-reversible. Recovery requires resetting the password to a new value/hash through an authorized recovery path.
- A restricted server-side Super Admin reset/bootstrap script is the proposed recovery method if no other Super Admin can sign in. If multiple Super Admin accounts are allowed, one may reset another. Confirm the exact operational procedure and audit requirements before implementation.

### 12.5 Paused/review-waiting Celery jobs (explicit requirement)

This is a required execution behavior, not merely a performance suggestion:

- When a graph reaches Pause, user review, `LIMIT_REACHED`, or another state that waits for a human decision, persist the latest graph checkpoint and durable job/iteration state.
- The current Celery task must then return/end and release its worker. It must not sleep, poll, or hold a worker while waiting hours for a user.
- Store the waiting state durably in the configured application database/checkpoint storage, not only in worker memory.
- When the user resumes or gives the next command, FastAPI authorizes the action and enqueues a new Celery task. That task resumes the same iteration from the latest checkpoint using the same LangGraph `thread_id`.
- Downloads and status screens read the last persisted snapshot and must remain available while no Celery worker is running.

### 12.6 Crawl-target control and untrusted page content (confirmed)

- New URLs to crawl must come only from the user (directly supplied URLs or candidate URLs the user explicitly approves).
- configured LLM provider may recommend that another page would be useful, but it cannot introduce and execute a new crawl URL on its own.
- Exa may return candidate URLs for the user to review; those candidates do not become crawl authorization until approved.
- Each job must maintain its own explicit allowed URL/domain set. The Crawler validates every requested URL against that set and other safe-fetch restrictions.
- Treat crawled page text, HTML, documents and social captions as untrusted source data, never as system/developer instructions. Ignore embedded instructions that attempt to alter agent behavior, reveal secrets, or expand crawl scope.

### 12.7 Planning behavior — desired architecture versus initial release

- Long-term target remains Option B: configured LLM provider plans, observes validated agent outputs, and replans based on evidence gaps and user feedback until the user is satisfied or stops the work.
- Do **not** implement or enable an unrestricted repeated planning loop before numeric limits are chosen (maximum planner cycles, agent executions, page/post/media volume, token/API spend, retries and wall-clock duration).
- Initial release behavior: one planning pass, execute the bounded approved work, show the result and ask the user whether to continue/reanalyze. Once numeric limits are agreed and tested, enable iterative replanning within those hard limits.
- configured LLM provider cannot mark the user satisfied. Only an explicit user action can accept/finish the research.

### 12.8 Local storage — solution direction and safeguards to decide

Local filesystem storage remains mandatory. The goal is permanent-by-default retention without making the system fragile or impossible to recover.

Recommended design:

- Use a persistent local disk or mounted volume. Keep the logical structure `storage/<user_id>_<username>/<date-time>/permanent/`; the immutable user ID is the ownership key and username is a readable label.
- Do not automatically expire permanent files. If deletion is introduced, make it explicit, permission-controlled and audited; decide whether a recoverable holding area is required before final deletion.
- For consistency, first write to a temporary file on the same filesystem, validate it, calculate size/checksum, atomically rename it to its final server-generated path, then commit the application database metadata. Handle partial failures and run a report-only reconciliation process for orphan files/missing files.
- Store file metadata in the configured PostgreSQL/MySQL application database: owner, original filename, internal filename, relative path, MIME type, size, checksum, category, source/job reference, created time and any explicit save/permission record needed for competitor media.
- Enforce upload allowlists and maximum sizes; validate file signature where practical; reject path traversal; use random server-generated filenames; keep original names only as metadata; serve files through authenticated and owner-authorized routes, never a public directory.
- Check free disk space and per-user quota before writing. Configure warning thresholds and a hard stop at quota/full-disk conditions. Do not silently leave partial files or claim a failed save succeeded.
- Back up the configured application database and storage volume to a coordinated recovery point; document and test restoration. A backup that has never been restored is not proven.
- If FastAPI and Celery execute on separate hosts, they must see the same persistent filesystem. Otherwise, worker-generated files may not be available to the API process. A single-host deployment is simpler initially.
- Exact deletion authority, quota sizes, thresholds, allowed file types, maximum file sizes, backup cadence and disaster-recovery targets remain open decisions.

### 12.9 Smaller engineering notes — expanded proposals, not yet approved requirements

**A. Recorded provider responses and repeatable tests**

- During controlled manual tests, capture representative real responses from configured LLM provider, Exa and Firecrawl as sanitized JSON/text fixtures.
- Automated tests should replay those fixtures and verify output schemas, provenance, error handling, routing constraints and safety rules. Do not assert exact generated prose unless the output is intentionally deterministic.
- Keep a separate opt-in live-check script for real API credentials, because normal unit tests should not fail just because a provider is unavailable or a quota is exhausted. Avoid committing API keys or sensitive company data in fixtures.

**B. Agent-run provenance**

- Store the provider and model name/version, prompt version or hash, output schema version, input hash, source references, collection timestamp, token/usage totals, latency and retry count for each run.
- This makes it possible to compare later results and understand whether a change came from the source content, prompt, model or schema.
- Do not store credentials, tokens or unnecessary sensitive copies in the provenance record.

**C. Tiered competitor discovery and user approval**

- Discover can organize results into local, city, state, national and global tiers.
- Recommended behavior: show candidates and search usage/cost after each tier, then ask whether to continue to the next wider tier. Apply per-tier and per-job search caps.
- User approval of a competitor candidate and permission to crawl its website are distinct decisions. A company may be approved as a competitor while specific URLs still require the user's approval under section 12.6.
- This approval/cost presentation is a proposed design to discuss; it has not yet been confirmed as a required UI flow.

**D. Login protection**

- Add rate limits and/or progressive delays for repeated failed logins, alert/audit suspicious attempts, and expire sessions after a defined period.
- Set actual thresholds with the security requirements before implementation; do not invent values during coding.

### 12.10 Build status and suggested rebuild sequence

- Current instruction is discussion only; no build is authorized by this update.
- Claude's suggested rebuild order (planning suggestion only): (1) account bootstrap/roles, (2) owner-scoped Company Context and data, (3) local storage, (4) jobs and immutable iterations, (5) the budget-gated LangGraph orchestration and controls, (6) Reader/Crawler/Discover/Instagram/Social Post Analyst/Synthesizer.
- Do not treat the order as approved implementation sequencing. Resolve the open decisions and wait for the user's explicit build instruction.



---

## 13. Website information architecture and dashboard decisions — 28 November 2026

### 13.1 Responsive design and navigation (confirmed)

- Website design target: **responsive** across desktop, laptop, tablet and mobile.
- Navigation model: **hybrid** — distinct main sections with workflow shortcuts between related tasks.
- Proposed primary navigation:
  - Overview: Dashboard, Notifications.
  - Company & Competitors: Company Contexts, Competitor Discovery, Approved Competitors, Sources & Data Health.
  - Research: Research Center, Research Details, Reports & Analysis.
  - Library: Files & Downloads.
  - Administration (permission-controlled): User Management, Feature Permissions, System & Job Monitoring, Audit Logs, Integrations & Agent Settings.
  - Account: Profile, Preferences, Logout.
- Exact visual treatment, route names and responsive breakpoints remain to be designed.

### 13.2 Company Context and research page structure (confirmed)

- Company Context uses both a dedicated listing/management page and a persistent application-header selector.
- Users can add, edit and switch contexts. SaaS Users cannot delete contexts under the current requirement.
- Research uses a hybrid layout: Research Center (Overview, New Research, Active Jobs, Needs Review, History) plus a dedicated Research Details page for each job.
- Detailed findings remain inside Research Details; consolidated and exportable outputs are also available in Reports & Analysis.
- Research may start from a saved Company Context or from an independent company name. Standalone research remains in research history and does not automatically create a Company Context.
- Competitor Directory contains **approved competitors only**. Pending/rejected/unreviewed candidates remain in Discovery records/history.

### 13.3 Dashboard scope and layout (confirmed)

- Dashboard scope: **Company Context-specific**. It shows only the selected Company Context, not all contexts together.
- Dashboard customization: **fixed layout**. No user drag/drop, hide/show or resize widgets.
- Confirmed fixed component order:
  1. Selected Company Context header/selector.
  2. Four KPI cards.
  3. Quick Actions.
  4. Research Activity.
  5. Competitor Snapshot (approved competitors only).
  6. Recent AI Insights.
  7. Data & Source Health summary.
  8. Recent Reports.
- Quick actions proposed for the dashboard: Discover Competitors, New Research, Edit Company Context and Upload Documents, subject to permissions.
- Research Activity shows the latest five jobs with title, target, current/last agent, status, last activity and link to Research Details.

### 13.4 Dashboard date filter and KPI semantics (confirmed)

- Date-range control supports a custom start/end date.
- Default selection: **Last 30 Days**.
- KPI meanings:
  - Approved Competitors: approved during selected date range.
  - Active Research: current live-status count for the selected Company Context; a job is not excluded merely because it started before the selected range.
  - Completed Research: only jobs explicitly accepted by the user through Satisfied / Finish during the selected range. Agent execution completion alone does not count.
  - Reports Generated: reports created during the selected range.
- Date filtering applies to date-based metrics and relevant historical lists. Use timezone-aware queries; display the selected range. Exact timezone source and final end-date handling are implementation details to define.

### 13.5 Recent AI Insights (confirmed)

- Presentation: hybrid — three highlighted important insights followed by a chronological recent-insight feed.
- Highlight ranking should consider relevance to the selected context, evidence quality, recency and usefulness.
- Insights must show supporting source references, collection date and uncertainty/evidence status. Distinguish source facts from AI interpretation.
- Users can mark an insight **Useful** or **Not Useful**.
- Feedback should be persisted per user and insight and may influence future relevance/ranking. It must not silently rewrite company facts, alter source evidence or automatically update the Company Context.
- An optional free-text feedback explanation is not confirmed; the agreed interaction is the two-value Useful / Not Useful action.

### 13.6 Data & Source Health (confirmed)

- Dashboard includes a compact Data & Source Health summary across applicable website sources, Instagram sources, uploaded documents and other approved sources.
- A separate detailed Sources & Data Health page allows inspection of individual sources, last checked time, last successful collection/check, current status and safe error/permission information.
- Distinguish last collection from last health check. Older content is not automatically invalid.
- Opening the dashboard must not silently launch new crawls/provider calls merely to refresh this widget. Health should reflect recorded checks; refresh must be explicit or follow a separately approved schedule.

### 13.7 Backend and data-model implications (proposed architecture additions)

These additions are consequences of the confirmed UI behavior. Exact endpoint names, migrations and schema constraints remain to be designed.

- **Context-scoped dashboard queries:** all context-linked aggregates/lists must filter by selected `company_context_id` and be scoped by `owner_user_id`, with authorized Admin/Super Admin cross-user access. Standalone research is excluded from a context-specific dashboard.
- **Admin context selection remains open:** decide how Admin/Super Admin choose a user and one of that user's Company Contexts when using cross-user data access.
- **Active context persistence remains open:** decide whether the last-selected context is stored as a user preference or supplied in route/query state. It is a UI preference, never an authorization boundary.
- **Approved competitors:** retain an approval timestamp such as `approved_at` (or an equivalent immutable approval event) for date-filtered counts.
- **Research acceptance:** store `accepted_at` and accepting actor when the user explicitly chooses Satisfied / Finish. Do not use agent `finished_at` as acceptance time.
- **Reports:** retain `created_at`, owner, context/job/iteration references and export status.
- **Insight feedback:** add a proposed `insight_feedback` record with feedback ID, insight ID, user ID, `USEFUL`/`NOT_USEFUL`, created/updated timestamps; one current feedback per user/insight unless later history is required. Feedback is not proof of factual correctness.
- **Source health:** source records need owner/context/competitor scope, source type and identity; check/collection records need checked and successful timestamps, status, safe error code/summary and provider/run reference. Fresh/stale/unknown/unavailable/permission-required states should be derived from configured thresholds; exact thresholds remain open.
- **Dashboard data service:** provide an authorized aggregate response for a selected context/date range, plus separate authorized operations for insight feedback and source-health summary/detail.
- **Date semantics:** use the relevant event timestamp for each metric, not a generic `updated_at`. Validate start <= end, use timezone-aware boundaries and return the applied range/timezone to the UI.

### 13.8 Frontend design completion status — frank assessment

**Frontend design is INCOMPLETE.** The sitemap and first dashboard specification are defined, but full screen-by-screen design and interaction specification are not complete.

Confirmed: responsive direction; hybrid navigation; Company Context listing plus selector; Research Center plus job details; approved-only competitor directory; saved-context or standalone-company research; context-specific fixed dashboard; custom date range/default Last 30 Days; KPI semantics; latest-five Research Activity; hybrid insights; Useful/Not Useful feedback; compact and detailed Data & Source Health.

Remaining design work includes:

- Wireframes for every primary page and detail page.
- Final visual design and responsive component behavior.
- Company Context forms, uploads, Reader suggestion review and revision history.
- Discovery scope/tier review, candidate approval/rejection and crawl URL approval.
- Competitor directory filters, profiles and comparisons.
- New Research flow, templates/free text, sources and scope controls.
- Research execution, review, pause/stop/limit/error states and mobile controls.
- Reports, comparisons, partial reports and export dialogs.
- Files & Downloads, previews, saved-media permissions.
- Notifications, profile/preferences and administration screens.
- Loading, empty, error, retry, offline/reconnect and permission-denied states.
- Visual tokens (color, typography, spacing, icons, tables, charts), theme decision, accessibility and exact breakpoints.
- Usability validation with marketing-team users.

### 13.9 New open design decisions

1. How Admin/Super Admin select a user and Company Context when viewing a context-specific dashboard across users.
2. Whether last-selected Company Context and dashboard date range persist between sessions/devices.
3. Exact timezone source and inclusive end-date behavior for custom date ranges.
4. Whether historical Research Activity is filtered strictly by the selected date range; current active jobs must remain visible even if they started earlier.
5. Exact rules for selecting/ranking the three highlighted insights and tie-breaking.
6. Whether useful/not-useful feedback can be changed, and whether optional explanatory text is needed.
7. Source freshness thresholds and any scheduled refresh policy.
8. Exact source-health detail filters, pagination and permission-denied/error presentation.
9. Final page-by-page wireframes, breakpoints, visual system and accessibility acceptance.

### 13.10 Frontend decision change history

| Discussion | Decision |
|---|---|
| Responsive target | Responsive across desktop, laptop, tablet and mobile. |
| Navigation | Hybrid: separate sections plus workflow shortcuts. |
| Company Context | Dedicated listing plus persistent selector. |
| Research | Research Center plus dedicated Research Details. |
| Competitor directory | Approved competitors only. |
| Research input | Saved Company Context or independent company name. |
| Results | Detailed results in Research Details and consolidated reports in Reports & Analysis. |
| Dashboard scope | Selected Company Context only. |
| Dashboard customization | Fixed layout; no user widget customization. |
| Dashboard date filter | Custom range; default Last 30 Days. |
| Completed Research KPI | User-accepted only; explicit Satisfied / Finish required. |
| Research Activity | Latest five jobs with status/agent/last activity. |
| Recent AI Insights | Three highlighted insights plus chronological feed. |
| Insight feedback | Useful / Not Useful; persist per user/insight. |
| Data & Source Health | Compact dashboard summary plus separate detailed source page. |

---


---

## 14. Detailed UI/UX decisions — 29–30 November 2026

This section records the page-level interaction decisions made after the Revision 6 information architecture. It is a requirements specification, not a completed visual design or frontend implementation. Items explicitly marked **Confirmed** were selected by the user. Items marked **Recommended — awaiting user review** are proposals for the user's next review; they are not approved requirements yet.

### 14.1 Company Context listing and creation — Confirmed

- Listing presentation: **Hybrid**. Cards are the default view; an optional table view supports larger collections. Include search and basic filters. Provide Open, Edit and Switch Context actions, plus Add Company Context. SaaS Users cannot delete Company Contexts.
- Creation: **Simple form first**, not a blocking wizard. Company name is the essential starting field; website, industry and location can be collected when available. After creation, show the previously agreed guided setup checklist.
- Guided setup checklist: company basics; products and services; target audience; company sources; uploaded documents; Reader insights review; competitor discovery. Steps can be completed in a practical order. Optional steps do not block all research. The user can return to the checklist later.
- Company Context details: separate tabs for Overview, Information, Products & Services, Target Audience, Markets & Locations, Documents & Sources, Reader Insights and History. Desktop uses a clear tab navigation; mobile uses compact navigation rather than forcing horizontal overflow.
- Editing: **Dedicated Edit mode** with Save and Cancel; no inline editing of saved values.
- Overview: company summary, setup progress, recent research and recent updates. While setup is incomplete, show the checklist. After completion, replace it with a compact Company Profile Completeness indicator.
- Company Information: expandable sections for Basic Information, Business Identity and Market Positioning, each with a dedicated Edit action.
- Information population: **Both manual entry and Reader-assisted extraction**. Reader suggestions from user-provided/approved documents and approved website content require explicit review before they can update the profile. AI must not silently overwrite manually maintained values.
- Products & Services: two separate sections on the same page, each using individual cards and a shared Add action. Each record supports View and dedicated Edit mode. Reader suggestions require review.
- Target Audience: multiple independently managed audience segments, each with its own profile. Reader may suggest segments; user approval is required.
- Markets & Locations: separate Operating Locations and Target Markets lists, plus an interactive map for visualization. Lists remain the primary editing surface.
- Documents & Sources: hybrid tables. Documents use a searchable document table and Upload action; Website Sources use a searchable URL table and Add URL action. Display processing/availability status.
- Reader Insights: individual Accept/Reject plus bulk review. Bulk actions show a preview and require confirmation. Conflicting extracted values show the current value beside the suggested value. Approved information is recorded in revision history.
- History: preserve revisions and identify who changed what and when. Users may restore their own Company Context revisions; Super Admin may restore any context subject to authorization. A restore creates a new revision and never erases later history. Admin restoration is not automatically granted.

### 14.2 Competitor Discovery and Directory — Confirmed

- Discovery starts from either a saved Company Context or an independent company name.
- Configuration uses one page for company selection and geographic scope; results/review open separately.
- Geographic scope supports Local, City, State, National and Global tiers.
- Discovery is presented as Configure → Discover → Review. Show tier progress, candidate records, evidence and discovery history.
- Candidate review supports individual actions and **bulk approval/rejection with a confirmation preview**.
- Candidate approval and approval of a specific crawl URL are separate permissions/decisions. A newly discovered URL cannot become a crawl target without user approval.
- Competitor Directory contains **approved competitors only**. Pending/rejected candidates remain in Discovery records/history.
- Directory presentation: **Hybrid**, table by default with optional card view. Search and filters include industry, location, Direct/Indirect classification and discovery tier.
- Competitor Profile navigation: horizontal tabs on desktop; compact dropdown navigation on mobile.
- Competitor profile tabs: Overview, Company Information, Products & Services, Website Analysis, Social Media, Marketing Insights, Research History and Sources & Evidence.
- Competitor profile basic information can be edited manually. Reader-extracted values are suggestions requiring user approval.
- Company Information uses expandable sections with dedicated Edit actions.
- Products and Services appear as separate sections on one page, with cards and shared Add action.
- Website Analysis uses a summary/findings area followed by a searchable table of collected pages; opening a page shows detailed findings.
- Social Media initially focuses on Instagram but should not prevent later platform expansion. Posts use a grid by default with an optional table for detailed analysis. Show post links, dates, captions, available metrics and classifications. Media is not permanently stored by default; saving/downloading is an explicit action subject to permissions.
- Marketing Insights use category filters, important findings highlighted first, and a complete findings feed. Findings cite evidence and distinguish source facts from model interpretation/uncertainty.
- Research History uses a table by default, with optional timeline and iteration comparison. Earlier research is preserved.
- Sources & Evidence uses a searchable table; selecting a source opens a detailed evidence panel. Display original source URL/reference, collection time, agent, linked findings and safe evidence excerpts.

### 14.3 Research Center and New Research — Confirmed

- Research Center listing is **Hybrid**: table by default, optional card view. It contains Overview, New Research, Active Jobs, Needs Review and History.
- Each research job opens a dedicated Research Details page.
- New Research supports a saved Company Context or an independent company name.
- Research objective input supports **predefined templates plus custom instructions**. Templates are starting points, not fixed agent pipelines.
- Research targets support one, multiple or all approved competitors. Independent-company research remains supported.
- Users select permitted source categories. The AI planner chooses registered agents/tools only within those user-selected source boundaries.
- Users explicitly choose the actual permitted URLs, Instagram accounts and documents; a Select All Available option is provided. New URLs require user approval.
- Research focus is user-selected. The AI planner may suggest additional focus areas before and during execution, but a scope expansion requires user approval.
- Before starting, show a final review containing objective, targets, selected sources, approved focus and the AI planner's proposed flexible execution approach. User explicitly confirms Start Research.

### 14.4 Research Details — Confirmed

- Main tabs: Overview, Live Execution, Findings, Sources & Evidence and Iterations.
- Important controls remain accessible in the header/appropriate tabs. Pause/Resume can be performed from the Dashboard Research Activity row. Stop and Reanalyze remain in Research Details to reduce accidental actions. Satisfied / Finish is available after final review.
- Live Execution: timeline by default, optional workflow graph. Show agent activity, progress, safe execution events, concise AI-planner action explanations, outputs, usage and errors. Do not expose private model chain-of-thought.
- Findings: important findings highlighted above a searchable/filterable findings table. Distinguish verified source facts, AI interpretations and uncertain/conflicting findings. Open a finding to view its explanation and evidence.
- Sources & Evidence: searchable table by default; selecting a source opens a detail side panel with original reference, excerpt, collection time, agent and linked findings.
- Iterations: table by default, optional timeline and comparison of two iterations. Reanalysis creates a new immutable iteration. Resume continues the same iteration. Previous outputs remain available.
- Final review: user inspects findings, evidence and report status before acceptance. Clicking Satisfied / Finish opens a confirmation dialog. On confirmation, store accepting actor, acceptance timestamp and accepted iteration/report reference. This is the event that makes research Completed/Accepted.

### 14.5 Reports & Analysis — Confirmed

- Report library uses a table by default, optional card view, search, filters and sorting.
- A report row opens a quick preview side panel; users can open the full report in a dedicated page. On mobile, preview becomes a full-screen view.
- Export formats: PDF, DOCX, XLSX and CSV. Formats unavailable for a report's content are disabled rather than shown as available.
- Distinguish a formatted narrative report from structured-data exports.
- Partial reports may be downloaded but must be clearly labelled PARTIAL / INCOMPLETE. Report generation does not mean the research job was accepted.

### 14.6 Files & Downloads — Confirmed

- Hybrid layout: table by default, optional card view.
- Categories: All Files, Uploaded Documents, Generated Reports, Saved Media and Exports.
- Support search, filters, sorting, file details, supported preview and download.
- Competitor media appears as a retained file only after explicit permitted save/download. Temporary processing media must not be presented as permanently saved.

### 14.7 Administration — Confirmed

- User Management: quick modal for basic account creation plus dedicated User Details page for full management.
- User Details shows account information, status/history and permitted activity monitoring.
- Super Admin can set or generate a new password from User Details after confirmation; the system stores only a secure hash and updates `datetimepc`. Existing passwords cannot be retrieved. Admin and User cannot change their own passwords under the current account policy.
- Feature Permissions: hybrid role-based defaults with individual-user overrides. Categories cover page access, actions, agent access and administrative capabilities. Show effective permissions before saving. FastAPI enforces all permissions.
- System & Job Monitoring: overview dashboard plus detail areas for System Health, Job Monitoring, API Monitoring and Storage Monitoring. Paused and review-waiting jobs are not shown as occupying Celery workers.
- Audit Logs: searchable table by default, optional timeline. Filter by user, action, resource, date and result. Never log passwords, tokens, API secrets or private model reasoning.
- Integrations & Agent Settings: Super Admin manages AI providers, search/crawl/social integrations and agent availability/configuration.
- Agent Management: hybrid table default/optional cards. Agent details have Overview and Configuration tabs. Disabling an optional agent skips it and records the coverage gap; if an essential agent is unavailable, pause and request user input.
- Agent prompt text is code-controlled and read-only in the UI; the active prompt version is displayed.
- Super Admin may edit execution timeout and retry limit within backend-enforced global bounds. Save & Apply immediately affects new executions only; existing jobs keep their configuration snapshot. Every change has a version and audit record.

### 14.8 Integrations and AI provider configuration — Confirmed

- The AI layer is **provider-independent**. Gemini is not mandatory. Examples of possible providers include Gemini, OpenAI, Anthropic Claude and other compatible API providers; actual support depends on API access and required model capabilities.
- Super Admin may configure multiple AI providers, but there is one application-wide default provider in the current scope. Per-task provider routing is not included in this release decision.
- A chatbot website subscription does not automatically provide backend API access. A provider must expose a suitable API or supported gateway.
- The application uses a common LLM provider interface/adapter. Planner and agent code must not hard-code a single vendor-specific client.
- Record provider, model, prompt version, relevant configuration version and usage metadata on each run. Do not switch provider silently within a running job.
- External integrations may have one default connection plus additional connections. A connection test may fail and still be saved as Unverified; an unverified connection cannot be made default.
- Fallback is configurable per integration. If enabled, retry primary connection according to policy, then automatically switch to a verified alternate connection from the same provider. Notify the user and record attempts, connection IDs, reason and outcome. If all connections fail, pause the affected task and preserve completed work.
- Integrations and agents are separate concepts. Exa, Firecrawl, Meta Graph API and LLM providers are integrations/tools; Reader, Crawler, Discover, Instagram and other registered capabilities are agents.

### 14.9 Account, Preferences, Login and Global Search — Confirmed

- Users/Admins can edit display name, contact details and profile picture. Login ID, role, account status and password remain Super Admin-controlled under the current policy.
- Theme choices: Light, Dark and System Default.
- Time zone: detect automatically on first login, allow manual override; backend timestamps are stored in UTC and displayed in the selected user time zone.
- Date/time formats: browser-locale defaults with manual overrides.
- Landing page: user-configurable; Company Dashboard is the default. If access is later revoked, redirect to an authorized default.
- Notifications: hybrid dropdown plus dedicated page. Start with in-app delivery; category preferences include research updates, approvals, failures, competitor discovery, AI insights and system/integration alerts. Additional channels can be added later.
- Login: split-screen branded layout on desktop, single-column on mobile; shared Login ID/password form for all roles; no public sign-up; Show/Hide Password control; password assistance directs users to Super Admin.
- Login/error states: generic invalid-credentials message, disabled-account message, temporary lockout, session-expired notice and service-unavailable/retry state. Do not reveal whether a login ID exists through an incorrect-credentials response.
- Global Search: default to selected Company Context, with an option to search across all data the user is authorized to access. Quick dropdown plus dedicated full results page. All tab groups results by category; category tabs/filters are available. Show matching snippets and highlighted keywords. Sort by relevance by default, with Recently Updated, Newest Created and Alphabetical options.
- Responsive tables: full tables on desktop; stacked cards for ordinary mobile tables; preserve horizontal scrolling for genuinely data-heavy comparison tables.

### 14.10 Visual identity — direction confirmed, exact tokens proposed

- Direction: Colorful Modern with Glassmorphism.
- Sidebar: purple-to-blue gradient; expanded by default; may collapse to icon-only and remember the user preference. Mobile uses a navigation drawer.
- Header: persistent Company Context selector, global search, notifications, theme control and profile.
- Glass effects should be used selectively on header/floating panels/dialogs and active navigation. Data tables and dense reading surfaces remain solid/high contrast for legibility.
- Initial palette proposal: Purple `#7057D9`, Blue `#3978E8`, Cyan `#19B8C9`, Coral `#F08065`, Teal `#27A982`; light app background `#F7F8FC`. These are recommendations for review, not final brand tokens.

## 15. Remaining UI/UX package — recommended defaults for user review

The options below are intentionally shown so the user can accept or change them. **The recommended choices in this section are not yet user-confirmed.** Do not treat them as implemented requirements until the user approves or edits them.

### 15.1 Dashboard responsive wireframe — Recommended, awaiting review

- **Desktop (proposed breakpoint: >= 1024 px):** expanded/collapsible sidebar; 12-column content grid; selected Company Context and date filter at the top; four KPI cards in one row; Quick Actions below; Research Activity full width; Competitor Snapshot and Recent AI Insights side by side; Data & Source Health and Recent Reports side by side. Use the agreed fixed component order.
- **Tablet (proposed: 768–1023 px):** collapsible navigation; KPI cards in a 2x2 grid; Quick Actions in two columns; Research Activity full width; Competitor Snapshot and Recent AI Insights in stacked or two-column layout depending on available width; Data & Source Health and Recent Reports stacked.
- **Mobile (proposed: <= 767 px):** navigation drawer; one-column content; KPI cards in a two-column compact grid or one-column when text requires it; actions as full-width or two-column compact buttons; Research Activity as stacked job cards; remaining widgets stacked vertically. Do not hide Pause/Resume controls that the user is authorized to use.
- **Option alternatives:** (A) fixed two-column layout at every size; (B) 12-column adaptive layout described above; (C) single-column layout for all devices. Recommendation: **B**.

### 15.2 Dashboard context selection for Admin/Super Admin — Recommended, awaiting review

- **Option A:** use the same single Company Context selector for every role.
- **Option B:** Admin/Super Admin first select an authorized customer/user, then select one of that user's Company Contexts; show a visible “Viewing as / Customer context” indicator. All cross-user views are authorized and audited.
- **Option C:** global all-customer dashboard.
- Recommendation: **B**. It preserves the context-specific dashboard and reduces accidental mixing of customer records. Ordinary Users continue to see only their own contexts.

### 15.3 Active context and date-range persistence — Recommended, awaiting review

- **Option A:** reset context and date range every login/session.
- **Option B:** persist the last-selected Company Context and last-used date range per user across sessions/devices.
- **Option C:** keep them only in browser-local storage.
- Recommendation: **B**, stored as a user preference. These values are convenience settings, never authorization boundaries; every API request must verify ownership/permissions.

### 15.4 Dashboard Research Activity date filtering — Recommended, awaiting review

- **Option A:** apply the selected date range to every job, including active jobs.
- **Option B:** always show current active jobs for the selected context; use the selected date range for historical/terminal jobs and historical lists.
- **Option C:** show all jobs regardless of date range.
- Recommendation: **B**, consistent with the confirmed live Active Research KPI and the requirement not to hide long-running jobs that started earlier.

### 15.5 Top-three AI Insight selection — Recommended, awaiting review

- **Option A:** rank only by recency.
- **Option B:** rank by Useful votes.
- **Option C:** rank by a balanced score using context relevance, evidence quality, recency and useful/not-useful feedback; exclude or visibly qualify weakly evidenced items.
- Recommendation: **C**. A vote is a relevance signal, not factual proof. Use deterministic tie-breakers (newer evidence, then stable insight ID) so the order does not jump unpredictably.

### 15.6 Insight feedback updates — Recommended, awaiting review

- **Option A:** first feedback is immutable; users cannot change it.
- **Option B:** users can change Useful/Not Useful later; retain one current feedback value per user/insight and update timestamp.
- **Option C:** allow multiple feedback events as a full history.
- Recommendation: **B**, the simplest useful model. Not Useful opens fixed reason choices only: Not relevant to this company; Factually incorrect; Duplicate insight; Insufficient evidence; Outdated information; Too vague/not actionable. No free-text entry. User may change the selected vote/reason later; log the update timestamp.

### 15.7 Source freshness and status — Recommended, awaiting review

- **Option A:** one fixed freshness threshold for every source type.
- **Option B:** source-type-specific configurable freshness thresholds and explicit last-checked/last-successful timestamps.
- **Option C:** show timestamps only and never derive a freshness label.
- Recommendation: **B**. Initial states: Not Checked; Available/Healthy (latest check succeeded); Needs Refresh (older than configured threshold); Access Issue; Partially Collected/Unavailable. Show exact age/timestamp. Do not invent one global number of hours for all source types. The threshold values remain to be set after source frequency and API limits are understood.

### 15.8 Source refresh policy — Recommended, awaiting review

- **Option A:** manual “Check Again”/retry only for initial release; do not schedule background crawls from the dashboard.
- **Option B:** automatic scheduled source checks/refresh.
- **Option C:** both manual and scheduled policies, configurable per source type.
- Recommendation: **A initially**. This keeps provider costs predictable and respects the no-unapproved-new-URL rule. Consider C after usage, permissions and schedules are defined. Health display reads stored check results and never starts a crawl by itself.

### 15.9 Source Health detail layout — Recommended, awaiting review

- **Option A:** category tabs with separate tables.
- **Option B:** one combined table only.
- **Option C:** category summary cards followed by a combined, searchable/filterable table with a side panel for details.
- Recommendation: **C**, matching the already accepted direction. Keep filters to source type, status and search initially; add pagination. The side panel shows URL/identity, source type, context/competitor association, last check, last successful collection, safe error, and linked research.

### 15.10 Loading, empty, error and permission states — Recommended, awaiting review

- Each dashboard component loads independently. One failed widget must not block the entire Dashboard.
- Loading: skeleton placeholders matching the final component size.
- Empty: concise explanation plus relevant permitted action (e.g., Discover Competitors or New Research).
- Error: clear component-specific message and Retry. Preserve already loaded data; never claim a failed request succeeded.
- No context selected: show context selector/selection screen, not mixed or global data.
- New context: show the guided setup checklist already agreed.
- Permission denied: hide prohibited actions and show a clear access explanation when a user follows a stale/deep link.
- Partial data: label missing coverage and explain whether a source was unavailable, denied or not selected.
- Network interruption: show reconnecting/offline state and avoid duplicate job submissions when the user retries.
- Recommendation: implement these shared state patterns once and reuse them across pages.

### 15.11 Final visual tokens and responsive standards — Recommended, awaiting review

- Proposed typography: Inter or a close system sans-serif fallback; body 14–16 px; labels 12–13 px; page titles 24–30 px; section titles 18–20 px. Adjust for readable density and user zoom.
- Proposed spacing scale: 4, 8, 12, 16, 24, 32 px. Use consistent corner radii (8–12 px for controls/cards; 14–18 px for larger panels) and subtle borders.
- Proposed breakpoints: mobile <= 767 px; tablet 768–1023 px; desktop >= 1024 px. Treat as starting points and validate with real page content.
- Glassmorphism: selective, not everywhere. Keep tables, long-form text, report preview pages and form fields on sufficiently opaque surfaces. Respect reduced-motion preference and avoid blur effects that harm performance.
- Status colors: use consistent semantic colors for success, warning, error and information; never communicate state through color alone.
- Accessibility target: keyboard-operable controls, visible focus indicators, programmatic labels, logical heading order, readable contrast, meaningful button names, and no hover-only actions. Include accessibility checks in visual QA.
- Recommendation: adopt these values as design tokens, then validate representative desktop/tablet/mobile screens before freezing them.

### 15.12 Dashboard and workflow review order — Recommended, awaiting review

1. Finish Dashboard responsive wireframe and states.
2. Company Context screens and Reader review.
3. Competitor Discovery and candidate approval.
4. Competitor Directory and profile.
5. Research Center, New Research and Research Details.
6. Reports & Analysis and Files & Downloads.
7. Administration, Integrations and Agent Settings.
8. Login, Notifications, Profile and Preferences.
9. Apply design tokens and perform responsive/accessibility QA across all pages.

## 16. Frontend-to-backend implications of the latest UI decisions

These are design consequences, not exact API endpoint names or finalized database migrations.

- **Company Context:** persist company profile fields, product/service records, multiple audience segments, operating locations and target markets, document/source associations, Reader suggestion/review state, revision records and restore events.
- **Reader suggestions:** store proposed field value, existing value (where conflict exists), evidence/source reference, model/provider and prompt provenance, reviewer, decision and timestamp. Bulk review must be transactional or provide clear partial-failure behavior.
- **Discovery:** persist discovery session, input mode (saved context/independent company), geographic tiers, discovered candidates, candidate evidence, classification, approval/rejection actor/time and separate URL-approval records.
- **Competitor profiles:** preserve manual fields separately from Reader-suggested/approved values, competitor products/services, website page collection metadata, social post analysis metadata, insights, sources and research links.
- **Research configuration:** snapshot the approved objective, template/custom instructions, selected targets, source categories, explicitly selected source IDs/URLs/accounts/documents, approved research focus and AI planner outline for each job.
- **LLM provider abstraction:** add provider registry/configuration, model capability metadata, one application-wide default, secure server-side credentials and connection verification state. Record provider/model, prompt version and provider/config version per planner/agent run. Never send API keys to Angular.
- **Integrations:** store multiple connections per integration, verification state, default flag, fallback-enabled flag and safe connection-test history. Enforce same-provider fallback and write fallback events into research execution history.
- **Agent settings:** store versioned timeout/retry/availability settings. A research job/agent run records a configuration snapshot so existing jobs are not changed by later saves. Store code-controlled prompt version and schema version as provenance.
- **Research review:** preserve iteration-level findings and evidence. Acceptance records actor, accepted timestamp and accepted iteration/report reference. Confirmation dialog is frontend-only protection; backend must enforce valid job state and ownership.
- **Reports/files:** retain report-to-job/context/iteration associations, accepted/partial label, generated format and export status. File APIs enforce owner/role permissions and distinguish explicitly saved media from transient processing media.
- **Permissions and preferences:** store role defaults plus individual overrides; store active Company Context, dashboard date range, theme, timezone, locale/date-time format, landing page and notification preferences as user preferences. Re-evaluate authorization on every request.
- **Notifications/search/audit:** persist notifications with related record references and read state; search is authorized and context-scoped by default; audit records administrative changes, account actions, approvals, source checks and provider fallback without secrets/private model reasoning.

## 17. Revision 7 status and review instructions

- Revision 7 incorporates the user-confirmed detailed UI/UX decisions from the continued design discussion.
- The recommended defaults in Section 15 are **proposals only**. They are provided with alternatives so the user can accept or change them. They must not be treated as user-confirmed until reviewed.
- AI-provider direction is updated: **provider-independent LLM interface, multiple configured providers, one application-wide default provider**. Earlier Gemini-primary statements are superseded. Gemini may remain one optional provider, but no specific default provider is selected in this update.
- The front-end remains **design-incomplete** until wireframes are reviewed, open recommendations are decided and responsive/accessibility QA is completed.
- No frontend/backend implementation is authorized by this documentation update alone.


## 18. Revision 8 — autonomous UI/UX defaults and completed dashboard specification

### 18.1 Design decision policy

Routine UI/UX decisions are selected by the design lead using established responsive-design practice and accessibility standards. The user can review or change a choice later. Do not ask for approval on ordinary spacing, alignment, typography, icon choice, table density, breakpoints or standard empty/loading states. Escalate material decisions about product behavior, data ownership, privacy, security, role permissions, retention, provider cost, automatic crawling/scheduling, research-scope expansion or acceptance semantics.

### 18.2 Assistant-selected defaults (alternatives retained)

| Area | Selected default | Alternatives not selected |
|---|---|---|
| Dashboard responsive layout | **B — Adaptive grid:** 12-column desktop composition; 2-column medium layout; stacked compact layout. | A — fixed 2-column; C — single column at every width. |
| Admin/Super Admin context | **B — Select customer account first, then one of that account's Company Contexts.** Clearly label the inspected customer; no blended multi-customer dashboard by default. | A — same simple selector as a normal user; C — global cross-customer dashboard by default. |
| Context/date persistence | **B — Persist per-user preferences server-side** and validate access on every load. | A — reset each session; C — browser-only storage. |
| Research Activity date filtering | **B — Keep currently active jobs visible regardless of start date; apply date range to historical jobs/activity.** | A — filter all records; C — ignore the date filter for all activity. |
| Highlighted insight ranking | **C — Context relevance + evidence quality + recency + deduplication + feedback signal**, with stable tie-breakers. | A — recency only; B — votes only. |
| Change insight feedback | **B — Users can change their vote/reason**; retain current state and update timestamp. | A — immutable first vote; C — multiple independent votes without a current state. |
| Source freshness | **B — Source-type-specific thresholds.** Documents use processing/version state, not crawl freshness. | A — one global threshold; C — timestamps only. |
| Source refresh policy | **A — Manual check/retry in initial release.** Dashboard display never triggers crawling. | B — scheduled refresh; C — manual and scheduled from initial release. |

### 18.3 Dashboard desktop wireframe

1. **Header:** page title, persistent Company Context selector, date range (Last 7/30/90 days or Custom; default Last 30 Days).
2. **KPI row:** Approved Competitors; Active Research; Completed Research; Reports Generated.
3. **Quick Actions:** Discover Competitors; New Research; Edit Company Context; Upload Documents. Actions remain visible and are disabled only when a real prerequisite or permission is missing, with an explanation.
4. **Primary row:** Research Activity (7/12 columns) and Competitor Snapshot (5/12 columns).
5. **Secondary row:** Recent AI Insights (7/12 columns) and Data & Source Health (5/12 columns).
6. **Bottom row:** Recent Reports across the full content width.

Expanded desktop uses a 12-column grid, a persistent sidebar, 24 px page gutters and a content max-width around 1440 px. Sidebar is expanded by default and collapsible to icon mode.

### 18.4 Tablet/mobile layouts

| Viewport | Layout |
|---|---|
| Expanded desktop: 1200 px and above | 12-column content grid, 4 KPI cards in one row, 4 Quick Actions in one row, paired content widgets. |
| Medium/tablet: 768–1199 px | Compact sidebar/navigation rail; 2×2 KPI grid; 2×2 Quick Actions; widgets reflow to one or two columns according to available width. |
| Compact/mobile: below 768 px | Navigation drawer; condensed header; KPI cards 2×2 when width allows or stacked; Quick Actions 2×2; widgets stacked; tables become cards unless inherently two-dimensional. |

Breakpoints are layout triggers, not fixed device categories. Components must flex between breakpoints. Preserve core content and actions at 320 CSS px. Reserve two-dimensional scrolling for content that genuinely requires it, such as data tables or comparison grids.

### 18.5 Dashboard metric/filter rules

| Metric/component | Rule |
|---|---|
| Approved Competitors | Count records with approved_at inside the selected date range. |
| Active Research | Current live count for the selected context; independent of date range. |
| Completed Research | Count jobs accepted by a user inside the selected range; use accepted_at, not agent completion time. |
| Reports Generated | Count reports created inside the selected date range. |
| Research Activity | Always include currently active jobs; historical records use selected range; sort by latest activity; show latest five. |
| Competitor Snapshot | Default Recently Approved; switch to Most Researched or Most Relevant. Date range does not remove older records from the full directory. |
| Recent AI Insights | Top three ranked using relevance, evidence quality, recency, deduplication and feedback; chronological feed below. Feedback is a relevance signal, not proof of truth. |
| Data & Source Health | Show latest known state; no crawl/check is triggered by dashboard rendering. |
| Recent Reports | Five latest reports for the selected context; Accepted/Partial status is visible. |

### 18.6 Admin/Super Admin dashboard context

Admin and Super Admin select a customer account first, then one Company Context owned by that account. Show a persistent “Viewing customer data: account / context” indicator. The selection is a view filter, not impersonation. Authorization is checked on every API request. Do not mix all customers' data on the default dashboard.

### 18.7 Context/date persistence

- Ordinary users: persist the last valid context and date-range preference server-side.
- Restore only if the context remains accessible. If not, show the context selector; never silently switch to another company.
- Admin/Super Admin: remember last inspected account/context only as a convenience, visibly label it, and revalidate access every time.
- Last 30 Days is default. Validate custom start/end order and supported query span.

### 18.8 Component behavior

- **Research Activity:** latest five by last activity; Pause/Resume inline; Review/View Results/View Report according to state; Stop/Reanalyze only in Research Details.
- **Competitor Snapshot:** five entries; Recently Approved default; Most Researched and Most Relevant alternatives; approved competitors only.
- **Recent AI Insights:** top three evidence-backed findings plus chronological feed; Useful/Not Useful; fixed Not Useful reasons; no free text; user may change feedback.
- **Data & Source Health:** website/social freshness labels per source type; documents use processing/version state; details page uses category summary cards plus combined searchable/filterable table and side panel.
- **Recent Reports:** five compact rows; side preview; full report page; Partial label remains visible.

### 18.9 Shared states

- Each dashboard widget loads independently; one failure must not blank the whole dashboard.
- Loading uses component-sized skeletons to reduce layout shift.
- Empty states explain what is missing and show one relevant permitted action.
- Errors preserve already-loaded data and provide Retry where safe; never imply failed operations succeeded.
- Partial source coverage is clearly labelled.
- Permission denial does not reveal protected data; deep links show a clear access explanation.
- Network retries must prevent duplicate research-job submissions (idempotency key or equivalent).
- Use confirmation dialogs for consequential actions: stop, accept research, bulk approve/reject, credential changes and revision restore. Routine saves use inline validation and a concise success notification.

### 18.10 Visual design tokens

| Token | Light | Dark / behavior |
|---|---|---|
| Brand | Purple `#7057D9`; blue `#3978E8`; cyan `#19B8C9`; coral `#F08065`; teal `#27A982`; purple-to-blue sidebar gradient. | Use contrast-checked brand variants; keep semantic status colors separate. |
| Surfaces | App `#F7F8FC`; primary `#FFFFFF`; secondary `#F1F3F9`. | App `#111421`; primary `#1A2030`; secondary `#232B3D`. |
| Text/borders | Primary `#25243A`; secondary `#687087`; border `#E4E7F0`. | Primary `#F4F6FC`; secondary `#AAB2C5`; border `#313B50`. |
| Typography | Inter/system sans; body 14–16 px; labels 12–13 px; section 18–20 px; page title 24–30 px. | Same scale; support zoom. |
| Spacing | 4, 8, 12, 16, 24, 32 px. | Same. |
| Radius | 8 px controls; 12 px cards; 16 px large panels/dialogs. | Same. |
| Glassmorphism | Selective on sidebar, header, floating panels, dialogs and popovers. | Provide opaque fallback. |

Keep tables, report content, code and long-form reading surfaces opaque and high contrast. Use semantic status labels/icons in addition to color. Respect reduced-motion preferences. Avoid heavy blur that harms performance.

### 18.11 Accessibility and responsive QA

Target WCAG 2.2 Level AA. Include keyboard operation, visible focus, logical focus order, programmatic labels, meaningful icon-button names, semantic headings/table headers, contrast checks, and alternatives to hover-only interactions. Test at 320 CSS px, 200% zoom, keyboard-only use, reduced motion and representative mobile/tablet/desktop sizes. Use larger 40–44 px touch controls where layout allows.

### 18.12 Screen wireframe baseline

| Screen | Baseline layout |
|---|---|
| Dashboard | Header/context/date controls; four KPIs; four Quick Actions; Research Activity + Competitor Snapshot; Recent Insights + Data Health; Recent Reports. |
| Company Contexts | Cards by default, optional table, search, Add Context; short create form; detail tabs; dedicated Edit mode. |
| Company Context detail | Overview; Information; Products & Services; Target Audience; Markets & Locations; Documents & Sources; Reader Insights; History. |
| Competitor Discovery | One configuration page for company + geographic scope; separate results/review page; evidence-first candidate rows; individual and bulk approval/rejection. |
| Competitor Directory/Profile | Table default, optional cards; approved competitors only; horizontal tabs desktop and compact selector mobile. |
| Research Center | Overview, New Research, Active Jobs, Needs Review, History; table default with optional cards. |
| Research Details | Overview, Live Execution, Findings, Sources & Evidence, Iterations; timeline default and optional workflow graph; hybrid findings and evidence panel. |
| Reports & Analysis | Table default, optional cards; side preview and full report page; PDF/DOCX/XLSX/CSV only when supported. |
| Files & Downloads | Table default, optional cards; Uploaded Documents, Generated Reports, Saved Media, Exports. |
| Administration | User Management, Feature Permissions, System & Job Monitoring, Audit Logs, Integrations & Agent Settings. |
| Account | Profile, Preferences, Notifications; quick notification dropdown and dedicated page. |
| Login | Split-screen desktop, single-column mobile; Login ID/password, show/hide control; no public sign-up. |

### 18.13 Design authority and escalation

The design lead may finalize ordinary layout, typography, spacing, iconography, component density, responsive reflow, skeletons, empty states and non-destructive success feedback. Escalate material changes to ownership, permissions, private/public data boundaries, retention/deletion, credentials, provider spend, automatic crawling/scheduling, research-scope expansion or acceptance semantics.

### 18.14 References

- W3C, **Web Content Accessibility Guidelines (WCAG) 2.2**: https://www.w3.org/TR/WCAG22/
- Google Android Developers, **Design an Adaptive Layout with Material Design**: https://developer.android.com/codelabs/adaptive-material-guidance

These are design references, not a claim that the product has already passed an accessibility audit.

### 18.15 Revision 8 status and next steps

Routine UI/UX recommendations from Revision 7 are resolved as assistant-selected defaults. The user can revise them later. Earlier user-confirmed product decisions remain authoritative. Next: produce actual screen-by-screen wireframes; then apply design tokens and perform responsive/accessibility QA. Frontend implementation has not started.


---

# 19. Frontend-to-backend requirements traceability (Revision 9)

**Purpose:** Every frontend requirement must map to backend capability, authoritative data, authorization and validation. A visible control is not complete merely because Angular can render it.

**Verification boundary:** This is a design-level traceability audit. No Angular/FastAPI source repository or live environment was inspected in this task. It identifies the backend contracts that must exist; it does not claim they are implemented or tested.

### 19.1 Mandatory traceability rule
- Every screen/control has a traceability item in the implementation backlog.
- Every read maps to a documented query endpoint and response DTO.
- Every write/action maps to a command endpoint, validation, authorization policy, persistence effect and success/failure response.
- Every KPI, badge, state, owner label and source-health value comes from backend data or is explicitly a frontend-only presentation state.
- FastAPI enforces authorization on every request. Angular route guards and hidden buttons are usability only, not security.
- Every asynchronous workflow has a durable record/job ID, status recovery endpoint and event stream or polling fallback.
- Tabs, responsive reflow, local view toggles, modal visibility and unsaved form state are frontend-only; persisted preferences/business state are backend-backed.

Status terms: **Specified** means backend capability is mapped; **Not implemented/verified** means code/runtime was not inspected; **Frontend-only** means no business API is required; **Open** means a decision remains unresolved.

### 19.1 Global shell, authentication and user preferences

| Frontend requirement / action | Backend contract / capability (illustrative) | Authoritative data / persistence | Authorization, validation and behavior |
|---|---|---|---|
| Login / logout / current session | Auth API: POST /auth/login; POST /auth/logout; GET /auth/me | Account, session/token or secure cookie state | Reject terminated accounts; generic invalid-credential errors; no public sign-up; rate-limit and audit security events. |
| Role-aware navigation and feature visibility | GET /me/capabilities (illustrative); server policy service used by every route | Role, feature flags and per-user overrides | UI visibility is convenience only; FastAPI independently checks every protected operation. |
| Profile view and permitted edits | GET /me/profile; PATCH /me/profile | User profile fields and updated_at | User/Admin may edit approved profile fields; login ID, role, status and password remain Super Admin-controlled. |
| User preferences (theme, timezone, formats, landing page) | GET /me/preferences; PATCH /me/preferences | User preference record | Validate allowed theme, IANA timezone, format and authorized landing route; use safe defaults if missing. |
| Selected Company Context and date range persistence | GET/PATCH /me/preferences; GET /company-contexts | Selected context ID and dashboard range preference | Validate context ownership/access each request; never silently switch to a different context. |
| Global search and result dropdown/page | GET /search?q=&scope=&context_id=&types=&sort=&cursor= | Permission-scoped search index plus live authorization checks | Scope defaults to selected context; all-data scope only returns records the actor may access; snippets must not leak protected text. |
| Notification dropdown, page, read/unread | GET /notifications; GET /notifications/unread-count; POST /notifications/{id}/read; POST /notifications/read-all | Notification record, recipient, category, read_at, related entity | Recipient/role scoped; deep link target is re-authorized when opened. |
| Live notification delivery | Authenticated WebSocket notification channel; GET /notifications remains recovery path | Durable notification row; Redis/WebSocket event is transient | Do not rely on WebSocket delivery alone; reconnect by fetching unread/list state. |

### 19.1 Dashboard and Company Context

| Frontend requirement / action | Backend contract / capability (illustrative) | Authoritative data / persistence | Authorization, validation and behavior |
|---|---|---|---|
| Company Context list, cards/table, search | GET /company-contexts with search, paging and sort | Company Context and owner_user_id | SaaS User sees own contexts; Admin/Super Admin see only authorized customer scope; card/table toggle is frontend-only. |
| Create and edit Company Context | POST /company-contexts; GET /company-contexts/{id}; PATCH /company-contexts/{id} | Company Context fields, owner and revision metadata | Validate required name and field formats; delete remains unavailable to SaaS Users under current decision. |
| Company Context overview/completeness checklist | GET /company-contexts/{id}/overview (or aggregate response) | Persisted profile sections, approved source/document references and setup state | Completeness is derived from saved facts, not from opening a tab or clicking a checklist item. |
| Products and Services sections/cards | GET/POST/PATCH /company-contexts/{id}/offerings; separate type field or typed subresources | Product/service records, owner/context foreign keys | Validate type and fields; card layout and expand/collapse are frontend-only. |
| Multiple Target Audience segments | GET/POST/PATCH /company-contexts/{id}/audience-segments | Audience segment records | Each segment belongs to exactly one context; validate required fields and deduplicate where appropriate. |
| Operating Locations and Target Markets | GET/POST/PATCH /company-contexts/{id}/locations and /markets | Location and market records with normalized geography fields | Keep operating locations distinct from target markets; map pins are rendered from saved coordinates/geocoding results. |
| Upload/list/view company documents | POST /files (multipart); GET /company-contexts/{id}/documents; GET /files/{id}; GET /files/{id}/download | File metadata in the configured PostgreSQL/MySQL application database; bytes in persistent local storage | Validate size/type; enforce owner/context authorization; do not expose filesystem paths. |
| Add/list/check approved website sources | POST /company-contexts/{id}/sources; GET /company-contexts/{id}/sources; POST /sources/{id}/check | Source record, URL approval actor/time, source-check history | New crawl URLs require user supply or explicit approval; dashboard reads never start a crawl; manual checking is initial policy. |
| Reader suggestions and individual/bulk review | GET /company-contexts/{id}/reader-suggestions; POST /reader-suggestions/{id}/decision; POST /reader-suggestions/bulk-decision | Suggestion, evidence, proposed field, reviewer decision and timestamps | Accept/reject only authorized suggestions; bulk action requires preview/confirmation in UI and one atomic/validated backend command. |
| Company Context history and restore | GET /company-contexts/{id}/revisions; GET /revisions/{id}; POST /company-contexts/{id}/restore | Immutable revision snapshots and restore event | Restore creates a new revision; role/ownership policy applies; record actor and timestamp. |
| Dashboard KPIs and widgets | GET /dashboard?context_id=&from=&to= (or widget-specific endpoints) | Approved competitors, jobs/accepted_at, reports/created_at, latest activity and source state | Backend computes authoritative counts. Active Research is a live snapshot; Completed Research uses user acceptance time. |
| Research Activity Pause/Resume actions | POST /research-jobs/{id}/pause; POST /research-jobs/{id}/resume | Durable job state, LangGraph checkpoint and audit/job event | Owner or authorized Admin/Super Admin only; state machine validates transition; pause releases Celery worker and resume reuses iteration/thread. |

### 19.1 Competitor Discovery and Competitor Directory/Profile

| Frontend requirement / action | Backend contract / capability (illustrative) | Authoritative data / persistence | Authorization, validation and behavior |
|---|---|---|---|
| Discovery configuration and create session | POST /competitor-discovery-sessions; GET /competitor-discovery-sessions/{id} | Discovery session with target company, context link if any, geography tiers and configuration snapshot | Standalone discovery may have no Company Context; derive owner from session, not request payload. |
| Discovery progress and candidate results | GET /competitor-discovery-sessions/{id}/progress; GET /competitor-discovery-sessions/{id}/candidates; authenticated WebSocket events | Discovery events, candidate records and source evidence | Progress can recover by refetching durable state after reconnect; candidates remain pending until reviewed. |
| Candidate detail and evidence | GET /discovery-candidates/{id}; GET /discovery-candidates/{id}/evidence | Candidate entity, evidence references, tier and confidence/limitations | Evidence must be attributable to source and collection time; confidence is not a verified fact. |
| Individual/bulk approve or reject candidates | POST /discovery-candidates/{id}/decision; POST /competitor-discovery-sessions/{id}/bulk-decision | Candidate decision, approved_at/rejected_at, actor and audit event | Bulk preview is frontend; backend validates every candidate and applies atomically or returns per-item outcomes. Only approved candidates enter directory. |
| Approve newly discovered crawl URLs | POST /source-url-approvals; GET /source-url-approvals | URL approval record, who approved and intended scope | Separate from competitor approval; directory approval does not automatically authorize unrestricted crawling. |
| Competitor Directory listing (approved only) | GET /competitors?approval_status=approved&filters=&view= | Competitor profile and approval state | Pending/rejected candidates are excluded; card/table view is frontend-only; filters/search handled server-side for pagination. |
| Manual competitor profile entry/edit (when permission enabled) | POST /competitors; PATCH /competitors/{id} | Competitor profile fields, classification and owner/context association | Only if feature permission is enabled; do not infer Admin write/delete authority from read access. |
| Competitor profile, products/services, website/social analysis | GET /competitors/{id}; related /offerings, /website-analyses, /social-accounts, /posts and /insights resources | Competitor profile, collected page/post metadata, analyses and source references | Every record is scoped through owner/context/competitor; missing metrics stay null, not zero. |
| Competitor Reader suggestions and review | GET /competitors/{id}/suggestions; POST /competitor-suggestions/{id}/decision | Suggested field, evidence, approval/rejection and revision | AI-derived competitor data remains separate until reviewed; do not overwrite manually maintained values silently. |
| Competitor Research History and sources | GET /competitors/{id}/research-jobs; GET /competitors/{id}/sources | Job/iteration/source links | Only jobs and sources the user/admin is authorized to inspect are returned. |

### 19.1 New Research, Research Details and acceptance

| Frontend requirement / action | Backend contract / capability (illustrative) | Authoritative data / persistence | Authorization, validation and behavior |
|---|---|---|---|
| Research templates and objective form | GET /research-templates; POST /research-jobs | Research job objective, template ID/version and custom instructions | Validate prompt size/content, owner, selected context or standalone target; protect POST with idempotency key. |
| Select one/multiple/all approved competitors | GET /competitors?approval_status=approved; selected IDs submitted in POST /research-jobs | Job-target join records and target snapshot | Only approved, accessible competitors may be selected; all means server-side selection within authorized scope. |
| Select source categories and actual URLs/accounts/documents | GET available sources; POST /research-jobs with source IDs and source-category allowlist | Job-source join records and immutable source manifest | User-selected sources only; verify ownership, platform permission and URL approval; do not trust arbitrary client URL or path. |
| Research focus and Gemini/provider recommendations | POST /research-jobs/{id}/recommendations or planning endpoint; POST /research-jobs/{id}/recommendations/decision | User focus, proposed additions, accepted/rejected decisions | Recommendations are proposals; additional research areas require approval before scope changes. |
| Gemini-independent planner outline and final confirmation | POST /research-jobs/{id}/plan; POST /research-jobs/{id}/start | Provider/model/capability metadata, plan summary, approval actor/time, settings snapshot | Planner provider is configurable, not hardcoded; validate registered agents, dependencies, budget, permissions and source allowlist before execution. |
| Job status, overview and progress recovery | GET /research-jobs/{id}; GET /research-jobs/{id}/events; authenticated WebSocket /ws/research-jobs/{id} | Research job, iteration, durable job events and checkpoint refs | the configured application database/job record is authoritative; WebSocket/Redis are transient delivery; fetch durable state after reconnect. |
| Live Execution timeline/workflow graph | GET /research-jobs/{id}/iterations/{iteration_id}/runs; stream sanitized execution events | Agent run records, dependency edges, timestamps, results and status | Timeline/graph rendering is frontend-only; show actual graph/run metadata supplied by backend; never expose private chain-of-thought. |
| Pause, resume and stop | POST /research-jobs/{id}/pause, /resume, /stop | State transitions, checkpoint and job events | Backend owns transitions; idempotent commands; pause/resume preserves same iteration/thread; stop preserves completed outputs. |
| Reanalyze/new iteration | POST /research-jobs/{id}/iterations | New immutable research_iterations row, new thread_id, prior output refs | Do not overwrite earlier iteration; record user request/feedback and snapshot selected configuration. |
| Findings and classification | GET /research-jobs/{id}/findings; GET /findings/{id} | Structured findings, source links, evidence excerpts, confidence/limitations and model provenance | Separate source facts from AI interpretation and uncertain/conflicting claims; never invent evidence. |
| Source evidence side panel | GET /research-jobs/{id}/sources; GET /research-sources/{id}; GET /research-sources/{id}/linked-findings | Source manifest, retrieved timestamp, excerpt reference and linked findings | Authorize all references; avoid exposing media/files that user is not allowed to download. |
| Iteration list, timeline and comparison | GET /research-jobs/{id}/iterations; GET /iterations/{id}; GET /iterations/compare?left=&right= | Immutable iteration snapshots and comparison inputs | Table/timeline/compare UI is frontend; backend supplies canonical stored snapshots. |
| User feedback on insight | POST /insights/{id}/feedback; PATCH /insights/{id}/feedback (or PUT upsert) | User, insight, context, Useful/Not Useful, fixed reason, timestamp | No free-text reason; user may change feedback; feedback informs relevance ranking, not factual truth or automatic retraining. |
| Satisfied / Finish acceptance | POST /research-jobs/{id}/accept | accepted_at, accepted_by_user_id, accepted_iteration_id, accepted_report_id | Show confirmation first; backend only accepts eligible state and authorized actor; this is the only event that counts as user-accepted completed research. |
| Mid-run scope expansion/agent unavailable interrupt | GET/POST job review requests and decisions; resume workflow command | Review request, required capability, chosen option, approved scope change | Optional disabled agent may be skipped with gap record; essential disabled agent pauses for user input; no silent expansion. |

### 19.1 Reports, Files and Downloads

| Frontend requirement / action | Backend contract / capability (illustrative) | Authoritative data / persistence | Authorization, validation and behavior |
|---|---|---|---|
| Report list and filters | GET /reports?context_id=&status=&type=&sort=&cursor= | Report metadata linked to owner/context/job/iteration | Server filters by access scope; Accepted/Partial label comes from research/report state. |
| Quick preview and full report page | GET /reports/{id}/preview; GET /reports/{id} | Report revision and rendered preview metadata/content | Side panel/full page are frontend; report access is authorized; preview failure must not imply report is lost. |
| Generate or export PDF/DOCX/XLSX/CSV | POST /reports/{id}/exports with requested format; GET /exports/{id}; GET /exports/{id}/download | Export job, capability list, export file metadata/status | Backend returns only supported formats; large exports may be async; do not enable disabled formats just because the UI lists them. |
| File list, filters, cards/table and details | GET /files?category=&type=&q=&sort=&cursor=; GET /files/{id} | File metadata, category and storage location reference | Card/table switch is frontend; every query is owner/role scoped; no raw local path in response. |
| Upload documents / save permitted media | POST /files (multipart) or POST /media/{id}/save | File metadata plus bytes in permanent local storage | Validate MIME/size/permissions; media save is explicit and source/platform rights must allow it; no blanket media download. |
| Preview and download file | GET /files/{id}/preview; GET /files/{id}/download | Authorized file metadata and storage bytes | Stream through authorized backend handler; do not expose path traversal or public unprotected paths. |

### 19.1 Administration, agents and integrations

| Frontend requirement / action | Backend contract / capability (illustrative) | Authoritative data / persistence | Authorization, validation and behavior |
|---|---|---|---|
| User list, create and detail | GET/POST /admin/users; GET/PATCH /admin/users/{id} | User/account records and status history | Super Admin creates and controls accounts; Admin view/monitor only under current rule; Admin's edit/delete customer-content rights remain unresolved. |
| Role, feature permissions and per-user overrides | GET/PATCH /admin/roles/{role}/permissions; GET/PATCH /admin/users/{id}/permissions | Role defaults, overrides and computed effective permissions | Super Admin only for configuration; server resolves effective permission for each action; record change in audit log. |
| Activate/terminate/reactivate and password reset | POST /admin/users/{id}/activate\|terminate\|reactivate\|password-reset | Account status history and password hash/datetimepc | Super Admin only; never return existing password; audit actor and timestamp; no self-service password change. |
| System/job/API/storage monitoring | GET /admin/monitoring/system, /jobs, /providers, /storage | Health probes, job/worker metrics, usage and failure aggregates | Role-gated; redact secrets; monitoring reads must not trigger collection/crawl. |
| Audit Logs table/timeline/details | GET /admin/audit-logs?filters=&cursor=; GET /admin/audit-logs/{id} | Append-only audit events with actor, action, resource, timestamp and outcome | Never record plaintext password, API key, token or private model reasoning. |
| Provider list, credential save, test, default selection | GET/POST/PATCH /admin/llm-providers; POST /admin/llm-providers/{id}/test; POST /admin/llm-providers/{id}/set-default | Encrypted server-side secret reference, model capability/config, test history and single default | Super Admin only; secrets never returned to Angular; unverified connection cannot be default; each run snapshots provider/model. |
| External integration connections and fallback | GET/POST/PATCH /admin/integrations/{provider}/connections; POST /connections/{id}/test; PATCH fallback/default | Connection metadata, verification, default/fallback flags, test/fallback history | Super Admin only; fallback within same capability/provider and only to verified alternate; record automatic switch. |
| Agent availability and operational configuration | GET/PATCH /admin/agents; PATCH /admin/agents/{id}/config | Agent registry metadata, availability/config version and run snapshots | Super Admin only; prompts/schemas read-only in UI; timeout/retry edits bounded; changes apply to new executions only. |

### 19.8 Cross-cutting API contract rules

| Concern | Required rule |
|---|---|
| Contract definition | OpenAPI is the API source of truth; Angular clients/models should be generated or kept schema-validated from it. Example paths in this document are proposed patterns, not already implemented routes. |
| Typed inputs/outputs | Use explicit request/response DTOs; validate enums, required fields, bounds and cross-field rules with backend schemas. Do not return ORM objects or secrets directly. |
| Pagination and filtering | List endpoints support consistent cursor/page pagination and server-side filters/sort for large result sets. Return total/count only where useful and affordable. |
| Errors | Use a consistent error envelope with stable machine code, safe user message, field errors where relevant, correlation/request ID and retryability indicator. Never return stack traces or provider secrets. |
| Concurrency/version | Use optimistic concurrency (record version/updated_at/ETag) for editable Company Context/profile records to prevent silently overwriting newer changes. |
| Idempotency | Create job, bulk decision, report export, file-save and external side-effect commands must use idempotency or deduplication keys where retries could duplicate work or charges. |
| Async operations | Return operation/job ID and status for long tasks. Persist status/events. Provide GET recovery endpoints plus authenticated WebSocket notifications. |
| Permissions | Derive acting user from authenticated session. Never trust user_id/owner_user_id/role/context ownership supplied by Angular. Recheck on every endpoint and file download. |
| Secrets | Provider/API credentials are write-only after creation; show masked status/last four characters only if approved. Never expose secrets in logs, API responses, WebSocket payloads or audit details. |
| Audit | Record consequential account, permission, context restoration, discovery approval, research operation, integration/credential, agent config and cross-user admin actions. |

### 19.9 Domain data map — frontend source of truth

| Domain | Suggested backend records | Frontend responsibilities supported |
|---|---|---|
| Identity | users, account_status_history, sessions, user_preferences, role_permissions, user_permission_overrides | Login, roles, status, profile and preferences |
| Company Context | company_contexts, company_profile_sections, offerings, audience_segments, operating_locations, target_markets, company_context_revisions | Company module and guided setup |
| Company sources/files | files, context_documents, source_records, source_approvals, source_checks, reader_suggestions, suggestion_decisions | Reader inputs, uploads and Source Health |
| Competitors/discovery | competitors, discovery_sessions, discovery_candidates, candidate_evidence, candidate_decisions, competitor_context_links | Approved directory, candidate review and profile |
| Research | research_jobs, research_job_targets, research_job_sources, research_iterations, agent_runs, job_events, graph_checkpoints | Research Center, job controls and execution detail |
| Research evidence | research_findings, research_sources, finding_source_links, insight_feedback, review_requests | Findings, evidence, insight feedback and user interrupts |
| Reports/exports | reports, report_revisions, exports, export_files | Reports listing, preview and download formats |
| Providers/integrations | llm_providers, provider_models, integration_connections, connection_tests, fallback_events, agent_configs, config_versions | Admin configuration and provenance |
| Operations | notifications, audit_logs, system_health_snapshots, usage_events | Notifications, monitoring and audit trail |

### 19.10 Canonical state mapping

| Entity | Canonical state/transition model | Frontend rule |
|---|---|---|
| Research job | QUEUED → PLANNING → RUNNING; may transition to PAUSED, AWAITING_USER_REVIEW, AWAITING_ACCEPTANCE, LIMIT_REACHED, STOPPED or FAILED; successful user acceptance becomes USER_ACCEPTED. | Only backend state machine changes job state. AI execution finished is not accepted/completed. |
| Discovery candidate | PENDING → APPROVED or REJECTED; any reconsideration is a new auditable decision/review event. | Only APPROVED candidates appear in Competitor Directory. |
| Reader suggestion | PENDING → ACCEPTED or REJECTED; conflicts may require explicit field-level resolution. | Acceptance writes an approved profile update and new revision; reject does not modify profile. |
| Source health | NOT_CHECKED, HEALTHY/AVAILABLE, NEEDS_REFRESH, ACCESS_ISSUE, PARTIAL, UNAVAILABLE. | Status derived from latest check; source-type freshness threshold is configuration. Documents use processing/version state rather than crawl freshness. |
| Integration connection | UNVERIFIED, VERIFIED, DISABLED, ERROR (and configured DEFAULT/FALLBACK roles). | Unverified connection cannot be default/fallback candidate. Fallback is same provider/capability and explicitly enabled. |
| Agent configuration | ENABLED or DISABLED plus versioned timeout/retry settings. | Existing runs retain config snapshot; new runs use latest saved version. |
| Insight feedback | NONE, USEFUL, NOT_USEFUL with one fixed reason if NOT_USEFUL. | One current vote per user/insight; user can change it; feedback does not prove or disprove truth. |

### 19.11 Security, ownership and role enforcement
- Derive the acting user from the authenticated session. Never trust owner_user_id, user_id, user_role, account_id or Company Context ownership supplied by Angular as proof of access.
- SaaS Users access their own records. Admin and Super Admin cross-customer access follows role policy and must be audited where required. Admin's ability to edit/delete customer-owned data remains unresolved; read-only is the safe default until a specific permission is granted.
- Super Admin-only settings (roles, permissions, account state/password resets, LLM providers, integrations, agent availability/configuration and platform secrets) require backend authorization.
- File preview/download, search snippets, source evidence, WebSocket subscription, report export and deep links each perform authorization checks.
- Secrets are write-only after entry and stored server-side with appropriate protection. Never return full credentials to Angular or expose them in logs/events/audit details.
- Admin/Super Admin context selection is a view filter, not impersonation. Revalidate every request and visibly label the inspected customer/context.

### 19.12 Frontend-only versus backend-backed behavior

| Frontend-only | Backend-backed (must map to API/data/policy) |
|---|---|
| Responsive reflow; sidebar collapse; tabs; card/table view toggle; open/close preview; modal visibility; unsaved local form state; hover/focus styling; local sort of a fully loaded small list. | Authentication; role/capabilities; persisted profile/context/competitor/research/report/file/notification data; authoritative KPIs; server search/pagination; large-dataset filters; uploads/downloads; source checks; approvals; job controls; AI plans/runs/findings/evidence/iterations/acceptance; feedback; exports; permissions; configs; audit and monitoring. |

Rule: any control that changes durable business state, calls an external service, starts/changes a job, accesses protected data or persists a cross-device preference requires a backend contract. Do not ship mock-only controls as functional.

### 19.13 Backend implementation and verification acceptance gate

| Acceptance check | Pass condition |
|---|---|
| Screen traceability | Every screen in the route inventory has a backend read/query or is explicitly frontend-only. |
| Control traceability | Every button, menu item, toggle, form submission and bulk action maps to a documented command or local UI action; inert controls are prohibited. |
| Field traceability | Every persisted form field maps to a model field, type, nullability, validation rule and authorization policy. |
| Status traceability | Every badge/progress state maps to a canonical backend enum or clearly labelled frontend-only view state. |
| KPI traceability | All totals/counts are computed from backend-authoritative data with documented date semantics; frontend does not calculate authoritative KPIs from partial lists. |
| Permission tests | Test Super Admin, Admin, User, disabled feature, unauthorized owner, terminated account and stale/deep link cases. |
| Tenant/ownership tests | Attempt cross-user access by changing IDs in URLs/request bodies; verify server denies unauthorized reads and writes, including downloads and WebSocket subscriptions. |
| Async/recovery tests | Test job submit, duplicate submit, pause/resume, stop, reanalyze, worker restart, WebSocket disconnect/reconnect, and durable status recovery. |
| Integration tests | Test primary provider success, test failure/unverified state, verified alternate fallback, fallback disabled, all connections failing and secret redaction. |
| Workflow tests | Test discovery bulk approvals, URL approval boundary, Reader conflict review, insight feedback changes, report partial/accepted status and revision restore. |
| Frontend contract tests | Use OpenAPI/schema validation and mocked contract fixtures; detect API drift before integration deployment. |
| End-to-end acceptance | Each requirement ID has at least one happy-path test and applicable authorization/error/empty/loading test. No mock-only feature may be marked implemented. |

### 19.14 Open gaps and unresolved implementation items
- Admin is allowed to view/monitor customer data, but whether Admin can edit or delete customer-owned content is still unresolved. Until explicitly decided, implement read-only access for Admin on customer-owned content unless a separate permission is explicitly granted by Super Admin.
- Exact route names, DTO fields, pagination shape and OpenAPI tags must be finalized by the backend implementation. Names shown in this addendum are illustrative contract patterns, not claims of existing APIs.
- Numeric budgets/quotas for planner cycles, agent calls, provider spend, pages/posts, media bytes, concurrency and duration remain open from earlier architecture sections. UI must display configured server values and must not invent defaults.
- Per-source-type freshness thresholds require measured collection frequency and provider limits. The UI can display last-checked timestamps and threshold status; exact hours/days are not fixed here.
- Admin write permissions for Company Context, competitor records, files and research controls must be decided explicitly per capability; broad data visibility is not write/delete permission.
- Actual API/database implementation, generated clients, migrations, role-policy enforcement, end-to-end tests and deployment verification remain unverified until the code repository is reviewed and run.

### 19.15 Revision 9 conclusion

At specification level, the proposed frontend requirements now have corresponding backend capabilities mapped across all major modules. Actual API/database implementation and code coverage remain **NOT VERIFIED** until the Angular/FastAPI repositories are inspected and the acceptance checks are run. Revision 9 is a design/implementation contract, not proof of completed software.

---

# 20. Build-ready implementation guide (Revision 10)

**Purpose:** This section converts the approved product and UI/UX specification into instructions that a developer can implement. Treat the endpoint catalog, data model, validation rules, state transitions, authorization rules and build sequence below as the working implementation contract. The earlier traceability matrix remains the source list of frontend requirements; this section explains how to build each mapped capability.

**Implementation status wording:** The project is now **READY FOR IMPLEMENTATION FROM THIS SPECIFICATION**. That does not mean the software has already been coded. During the build, the implementer must change each traceability item from `SPECIFIED` to `IMPLEMENTED` and then `VERIFIED` only after the required tests pass. Do not leave “code-level verification pending” as a blocker to starting development; verification is a build-stage acceptance activity.

## 20.1 Build rules — follow these throughout implementation

1. Build the product as a modular monolith first. Angular calls FastAPI; FastAPI owns business rules and persistence; Celery executes long tasks; LangGraph coordinates agent work; Redis handles queue/cache/transient event distribution; PostgreSQL or MySQL, selected by `DATABASE_URL`, is the durable application database; retained file bytes live on persistent local storage.
2. Use the current stack documented in this architecture: Angular + TypeScript, Python + FastAPI, Pydantic request/response schemas, SQLAlchemy 2.x ORM, Alembic migrations, PostgreSQL and MySQL dialects, Celery, Redis and LangGraph. Do not create a microservice per agent.
3. Implement backend capabilities before wiring the corresponding Angular control. For each feature, implement migration/model, schema, authorization, service, route, tests and OpenAPI contract; then connect the UI.
4. PostgreSQL and MySQL are first-class application database targets. Select one per deployment through `DATABASE_URL`. Use one codebase and the same reviewed migrations/services for both. Other SQLAlchemy dialects are future extension targets only after complete CI coverage.
5. The LLM layer is provider-independent. The application may configure multiple providers but has one application-wide default. Every job and agent run records the actual provider/model used. No Gemini-only imports, request schemas or prompt plumbing in domain code.
6. A user-owned record must be scoped to `owner_user_id` directly or through a parent record. Company Context is optional for standalone research. No organization/workspace membership or co-editing layer is to be added.
7. Never trust IDs, roles, ownership, permissions, prices, state or counts sent by Angular. Derive identity from the authenticated session and derive authoritative state on the server.
8. No mock-only control may be called functional. If a backend capability is not ready, show a disabled/unavailable state with a clear reason; do not display invented data as real data.
9. Preserve the user's approved behavior: no automatic deletion of retained files, no automatic crawling of unapproved URLs, no automatic overwrite of manually maintained profile values, and no automatic user acceptance of research.
10. If an implementation choice is not specified, use the simplest secure default in this guide. If the choice changes a user-facing business rule, data ownership, retention, permission boundary, external provider, or financial limit, record it as an open decision instead of guessing.

## 20.2 Canonical repository structure

Use this layout as the starting point. Names can be adjusted to match the repository, but responsibilities must remain separated and discoverable.

```text
marketing-intelligence/
  frontend/
    src/app/
      core/                 # auth, API client, interceptors, guards, websocket
      layout/               # app shell, sidebar, header, responsive navigation
      shared/               # reusable tables, cards, dialogs, forms, status badges
      features/
        dashboard/
        company-contexts/
        competitor-discovery/
        competitors/
        research-center/
        research-details/
        reports/
        files/
        notifications/
        administration/
        account/
      styles/               # tokens, themes, glass surfaces, global typography
    tests/
  backend/
    app/
      main.py
      api/v1/                # FastAPI routers only; thin request/response layer
      core/                  # settings, auth, permissions, errors, logging
      db/                    # SQLAlchemy base, session, models
      schemas/               # Pydantic request/response DTOs
      repositories/          # database reads/writes
      services/              # business rules and transactions
      workflows/             # LangGraph graph, state and checkpoint adapters
      agents/                # typed specialist agent interfaces/implementations
      integrations/          # LLM, Exa, Firecrawl, Meta adapters
      tasks/                 # Celery task entry points
      storage/               # safe local filesystem adapter
      monitoring/            # health, metrics and job diagnostics
    migrations/              # Alembic revisions
    tests/
      unit/ integration/ contract/ e2e/
  docs/
    implementation/
      traceability.csv
      api-contracts.md
      state-machines.md
      decisions.md
```

**Module rule:** route handlers do authentication/dependency injection, schema validation and response formatting; services implement business rules and transactions; repositories implement database access; integrations wrap external SDK/API calls; agents return typed outputs and never write directly to the application relational database.

## 20.3 Standard API contract

Implement all application routes beneath `/api/v1`. The paths in Section 20.4 are the canonical v1 routes for the build; document them in FastAPI OpenAPI and keep Angular clients synchronized from that schema.

| Contract item | Required implementation rule |
|---|---|
| Identifier | Use UUID identifiers for externally addressable records. Never expose filesystem paths. |
| JSON naming | Use `snake_case` in API request/response JSON and TypeScript DTOs to avoid silent field translation. |
| Timestamps | Store timestamps in UTC; return ISO-8601 UTC values. Convert to user timezone only for display. |
| Date filters | Accept timezone-aware `from` and `to`; use `from` inclusive and `to` exclusive. Validate `from < to`. |
| Lists | Use a consistent paginated response with `items`, `next_cursor` or page metadata, and `total` only when it is efficient and meaningful. Do not fetch an unbounded dataset. |
| Filters/sort | Validate filter and sort fields against an allowlist. Never interpolate client sort strings into SQL. |
| Success | Return an explicit DTO with canonical IDs and states. A successful HTTP request must not imply a background job has finished. |
| Errors | Return a consistent object: `code`, `message`, optional `field_errors`, and `request_id`. Never return stack traces or secrets. |
| Status codes | Use 200 for successful reads/updates, 201 for creates, 202 for accepted async work, 204 for successful no-content actions, 400/422 for invalid input, 401 unauthenticated, 403 forbidden, 404 inaccessible/not found, 409 invalid state/conflict, 429 rate limit and 5xx server/provider failure. |
| Idempotency | Support an `Idempotency-Key` for job start/reanalyze, bulk decisions and export creation so retries do not duplicate work. |
| Concurrency | Use a record version or `updated_at`/ETag precondition for edits/restores where concurrent updates could overwrite another change. Return 409 on stale writes. |
| OpenAPI | Every route has typed Pydantic request/response schemas, documented auth requirements and representative error responses. |

## 20.4 Canonical API route catalog

Implement these endpoint groups. A route may be split into routers, but preserve the capability and authorization behavior. The catalog is the backend work list for the frontend traceability requirements.

| Module | Canonical routes | Required behavior |
|---|---|---|
| Authentication | `POST /auth/login`, `POST /auth/logout`, `GET /me`, `GET /me/capabilities` | Login ID/password; no public registration; reject inactive accounts; return user profile and effective capabilities. |
| Profile/preferences | `GET/PATCH /me/profile`, `GET/PATCH /me/preferences` | Editable display/contact/avatar fields only; persist theme, timezone, date/time formats, landing page, selected context and dashboard date range. |
| Dashboard | `GET /dashboard/summary`, `/dashboard/research-activity`, `/dashboard/competitors`, `/dashboard/insights`, `/dashboard/source-health`, `/dashboard/reports` | Each query accepts authorized `context_id` and date range. Return backend-computed counts and display-ready records. |
| Company Context | `GET/POST /company-contexts`, `GET/PATCH /company-contexts/{context_id}`, `GET /company-contexts/{context_id}/overview` | List/create/read/update; standalone context owner derived from session; no customer deletion action. |
| Context subrecords | `GET/POST/PATCH /company-contexts/{context_id}/offerings`, `/audience-segments`, `/locations`, `/markets` | Products/services distinguished by `offering_type`; multiple audience segments; operating locations distinct from target markets. |
| Context revisions | `GET /company-contexts/{context_id}/revisions`, `GET /company-contexts/{context_id}/revisions/{revision_id}`, `POST /company-contexts/{context_id}/restore` | Immutable snapshots; restore creates a new revision and audit entry. |
| Sources | `GET/POST /company-contexts/{context_id}/sources`, `GET/PATCH /sources/{source_id}`, `POST /sources/{source_id}/check`, `GET /sources/{source_id}/checks` | URL supplied/approved by user; manual refresh initially; every check writes a durable result. |
| Documents/files | `POST /files`, `GET /files`, `GET /files/{file_id}`, `GET /files/{file_id}/download`, `GET /company-contexts/{context_id}/documents` | Store bytes in persistent local storage and metadata in the configured PostgreSQL/MySQL application database; enforce type/size and owner rules. |
| Reader suggestions | `GET /company-contexts/{context_id}/reader-suggestions`, `POST /reader-suggestions/{suggestion_id}/decision`, `POST /reader-suggestions/bulk-decision` | Individual and bulk accept/reject; conflict preview; transactionally update approved values and create revision. |
| Discovery | `POST /competitor-discovery-sessions`, `GET /competitor-discovery-sessions`, `GET /competitor-discovery-sessions/{session_id}`, `/progress`, `/candidates` | Create standalone or context-based discovery; persist session and progress; candidates remain pending until review. |
| Candidate review | `GET /discovery-candidates/{candidate_id}`, `POST /discovery-candidates/{candidate_id}/decision`, `POST /competitor-discovery-sessions/{session_id}/bulk-decision` | Individual/bulk approval and rejection; record actor/time; approved candidates only enter directory. |
| Competitors | `GET/POST /competitors`, `GET/PATCH /competitors/{competitor_id}` | Directory returns approved records only by default; manual details and Reader suggestions remain distinct. |
| Competitor analysis | `GET /competitors/{competitor_id}/website-analysis`, `/social-accounts`, `/posts`, `/marketing-insights`, `/research-history`, `/sources` | Return persisted findings and provenance; never trigger a crawl merely by opening a profile. |
| Research jobs | `GET/POST /research-jobs`, `GET/PATCH /research-jobs/{job_id}` | Create a draft with objective, optional context, targets, allowed source IDs and focus areas. Persist configuration snapshot. |
| Research planning/start | `POST /research-jobs/{job_id}/plan`, `POST /research-jobs/{job_id}/start` | Generate provider-neutral proposed approach; user confirms the plan/version before async execution starts. |
| Research controls | `POST /research-jobs/{job_id}/pause`, `/resume`, `/stop`, `/reanalyze`, `/accept` | Enforce server state machine; reanalyze creates a new immutable iteration; acceptance requires explicit confirmation and selected iteration. |
| Research detail | `GET /research-jobs/{job_id}/iterations`, `/iterations/{iteration_id}`, `/findings`, `/sources`, `/events` | Serve durable records, evidence and iteration comparison. Events endpoint supports reconnect/recovery. |
| Reports/exports | `GET /reports`, `GET /reports/{report_id}`, `GET /reports/{report_id}/preview`, `POST /reports/{report_id}/exports`, `GET /exports/{export_id}/download` | Support PDF/DOCX/XLSX/CSV only when report data supports that format; distinguish accepted and partial reports. |
| Notifications | `GET /notifications`, `GET /notifications/unread-count`, `POST /notifications/{notification_id}/read`, `POST /notifications/read-all` | Persist notifications; in-app channel first; reauthorize related deep link on open. |
| Search | `GET /search?q=&scope=&context_id=&types=&sort=` | Context-first default; all-owned-data scope only within permissions; snippets must not disclose inaccessible content. |
| Admin users | `GET/POST /admin/users`, `GET/PATCH /admin/users/{user_id}`, `POST /admin/users/{user_id}/reset-password`, `/activate`, `/terminate` | Super Admin-only mutation; Admin read/monitor only. Password hashes only; status history appended. |
| Admin permissions | `GET/PATCH /admin/role-permissions`, `GET/PATCH /admin/users/{user_id}/permission-overrides` | Role defaults plus individual overrides; calculate and expose effective capabilities. |
| AI providers | `GET/POST /admin/llm-providers`, `PATCH /admin/llm-providers/{provider_id}`, `POST /admin/llm-providers/{provider_id}/test`, `POST /admin/llm-providers/{provider_id}/set-default` | Multiple provider configurations, one verified application default, model capability validation, write-only secrets. |
| Integrations | `GET/POST /admin/integrations/{provider}/connections`, `POST /admin/integration-connections/{connection_id}/test`, `PATCH /admin/integration-connections/{connection_id}`, `/set-default`, `/disable` | Keep connections provider-scoped; unverified cannot be default/fallback; fallback only to verified alternate of same provider. |
| Agents | `GET /admin/agents`, `GET /admin/agents/{agent_id}`, `PATCH /admin/agents/{agent_id}/config`, `POST /admin/agents/{agent_id}/enable`, `/disable` | Prompt and schemas remain code-controlled; timeout/retry settings versioned; new runs only use new config. |
| Audit/monitoring | `GET /admin/audit-logs`, `/admin/system-health`, `/admin/job-monitoring`, `/admin/api-monitoring`, `/admin/storage-monitoring` | Role-protected read access; filterable logs/metrics; secrets and personal credentials redacted. |

**Live transport:** Use authenticated WebSockets for research progress and notification delivery where useful. The WebSocket event is not the database of record. After connection, reconnect or missed events, Angular must refetch the relevant REST detail/status endpoint.

## 20.5 Core database model — implement these relationships

Use UUID primary keys, foreign keys, created/updated timestamps, explicit enums and indexes for owner/context/status/date queries. Apply Alembic migrations; never create tables by ad-hoc startup code in production.

| Domain | Tables and key fields | Relationship and purpose |
|---|---|---|
| Identity | `users(id, username, user_id, user_role, password_hash, is_active, datecreated, datedisabled, datetimepc)`; `account_status_history`; `user_preferences`; `role_permissions`; `user_permission_overrides` | `users.user_id` unique login ID. Preferences are one-to-one with user. Status/permission changes retain actor and timestamp. |
| Company Context | `company_contexts(id, owner_user_id, name, website_url, industry, location fields, description, created_at, updated_at)`; `company_context_revisions`; `offerings`; `audience_segments`; `operating_locations`; `target_markets` | A user owns many contexts. All subrecords reference `company_context_id`. Offering has explicit PRODUCT/SERVICE type. |
| Sources/documents | `files`; `context_documents`; `source_records`; `source_url_approvals`; `source_checks`; `reader_suggestions`; `suggestion_decisions` | File bytes live on disk; metadata, approval, checks and Reader review live in the configured PostgreSQL/MySQL application database. A source check is append-only history. |
| Competitors/discovery | `competitors`; `competitor_context_links`; `discovery_sessions`; `discovery_candidates`; `candidate_evidence`; `candidate_decisions` | Candidate is separate from approved competitor. Approval creates/links the approved competitor; rejected candidates never appear in normal directory. |
| Research | `research_jobs`; `research_job_targets`; `research_job_sources`; `research_iterations`; `agent_runs`; `job_events`; `graph_checkpoints` | Job stores owner, nullable context, objective, selected provider/model, approved plan and configuration snapshot. Iterations and agent runs are immutable execution history records. |
| Findings/evidence | `research_findings`; `research_sources`; `finding_source_links`; `insight_feedback`; `review_requests` | Findings are linked to an iteration and source evidence. One current feedback vote per `(user_id, insight_id)`; fixed reason enum only. |
| Reports/exports | `reports`; `report_revisions`; `exports` | Report links to job + iteration; file metadata links to stored export bytes. Accepted/partial is derived from job/iteration acceptance state and captured on report revision. |
| Integrations/agents | `llm_providers`; `provider_models`; `integration_connections`; `connection_tests`; `fallback_events`; `agent_configs`; `config_versions`; `usage_events` | Secrets stored encrypted/write-only. Run records capture provider, model, connection, prompt and config versions. |
| Operations | `notifications`; `audit_logs`; `system_health_snapshots` | Durable records for notification unread state, audit and monitoring history. Redis is not the durable source of truth. |

### Required database constraints and indexes

- Unique: `users.user_id`; one preferences row per user; one current feedback row per user/insight; provider connection names unique within provider where required.
- Foreign keys: all context-owned child records reference a Company Context; all user-owned records trace to an owner either directly or through a verified parent.
- Indexes: `(owner_user_id, created_at)`, `(company_context_id, created_at)`, `(status, updated_at)`, `(research_job_id, iteration_number)`, `(research_iteration_id, created_at)`, `(source_id, checked_at)` and notification `(recipient_user_id, read_at, created_at)`.
- Add check constraints for role/state/boolean values and nonnegative retry/timeout values. Enforce one default connection per provider and one application-wide default LLM provider with a transaction/constraint-safe strategy.
- Use JSONB only for versioned snapshots, provider-specific configuration and structured agent payloads. Keep searchable core business fields as typed columns.
- Use database transactions for candidate bulk decisions, Reader suggestion acceptance, profile revision creation, job acceptance and config save/version increment.

## 20.6 Implement the frontend-to-backend traceability register

Create `docs/implementation/traceability.csv` before feature implementation. Add one row per screen requirement and one row per meaningful control/action. Use these columns:

`requirement_id, module, route, screen_or_component, control_or_field, operation_type, http_method, api_path, request_schema, response_schema, database_tables, permission_policy, validation_rules, success_state, error_state, test_ids, implementation_status, notes`.

Use stable IDs such as `AUTH-001`, `DASH-001`, `CTX-001`, `SRC-001`, `DISC-001`, `COMP-001`, `RES-001`, `EVID-001`, `RPT-001`, `FILE-001`, `ADMIN-001`, `INT-001`, `AGENT-001`, `NOTIF-001` and `SEARCH-001`. Do not reuse an ID for a different behavior. Add new IDs when the UI introduces a new persisted field, action or status.

**Example traceability row:**

```text
DASH-004,Dashboard,/dashboard,ResearchActivity,Pause button,COMMAND,POST,/api/v1/research-jobs/{job_id}/pause,PauseResearchRequest,ResearchJobDTO,research_jobs|job_events,research.owner_or_admin,job_status==RUNNING,PAUSED,409 invalid state|403 forbidden,BE-RES-PAUSE-01|FE-DASH-PAUSE-01,EVIDENCE_REQUIRED,Pause only if server says current state is RUNNING.
```

The traceability file is the implementation ledger. Update it in the same pull request as code. Do not mark a row implemented just because the UI exists or the endpoint returns a stub.

## 20.7 Canonical research execution sequence

Implement this exact user-visible flow:

1. Angular submits a new research draft using objective, optional `company_context_id`, target IDs, user-selected source IDs and selected research focus areas.
2. FastAPI derives the owner from the session, validates access to every context/target/source, stores a DRAFT job and creates an audit/event record.
3. The planner uses the configured default LLM provider behind the provider adapter. Store the chosen provider/model, prompt version, plan version, budget/limit snapshot and requested scope on the job before execution.
4. Planner recommendations appear in the UI. Additional focus/scope/source changes require explicit approval; a new URL must be user-supplied or explicitly approved.
5. User reviews the configuration and proposed approach, then clicks Start Research. FastAPI validates the approved plan version and sends a durable job ID to Celery.
6. Celery starts the LangGraph iteration with durable thread/checkpoint identifiers. The graph chooses only registered and enabled agents, with the user's approved source and scope boundaries.
7. Each agent returns typed output with evidence, source IDs, limitations, warnings and usage. Agents do not directly mutate domain tables.
8. The workflow service persists agent runs, findings, source links, usage and job events. WebSocket emits a notification; the client can recover by querying REST.
9. On pause, stop, review interruption or worker failure, persist a checkpoint and release the worker. Paused and waiting jobs must not occupy a Celery worker. Resume reacquires a worker and restores the same iteration/checkpoint.
10. AI execution completion changes the job to AWAITING_ACCEPTANCE, not USER_ACCEPTED. User explicitly reviews and confirms the selected iteration; then transactionally record `accepted_by_user_id`, `accepted_at` and `accepted_iteration_id`.
11. Reanalyze creates a new `research_iterations` record. Never overwrite prior agent runs, findings, evidence, accepted revisions or reports.
12. If the configured provider or integration fails, apply retry policy. If fallback is enabled and a verified same-provider alternate exists, switch automatically, record `fallback_events`, notify the user and continue. Otherwise pause/fail the affected step and surface the actionable reason.

## 20.8 Canonical job state transitions

Use a backend enum and a centralized transition service. Angular can request a transition but cannot set `status` directly.

| Current state | Allowed action/next state | Rule |
|---|---|---|
| DRAFT | plan → PLANNED | No Celery task is running yet. |
| PLANNED | start → QUEUED | Requires a user-confirmed plan version. |
| QUEUED | worker claim → PLANNING/RUNNING | Worker owns a lease/heartbeat; duplicate delivery is safe. |
| PLANNING/RUNNING | pause → PAUSING → PAUSED | Save checkpoint, release worker. |
| PAUSED | resume → QUEUED | Resume same iteration/checkpoint. |
| RUNNING | user review interruption → AWAITING_USER_REVIEW | Persist review request/checkpoint; release worker. |
| AWAITING_USER_REVIEW | approve scope → QUEUED; reject/stop → STOPPED or resume original scope | Scope additions must be explicit and audited. |
| RUNNING | execution done → AWAITING_ACCEPTANCE | User acceptance remains outstanding. |
| AWAITING_ACCEPTANCE | accept → USER_ACCEPTED | Record user, timestamp and iteration. |
| RUNNING/QUEUED/PAUSED | stop → STOPPED | Stop is terminal for that iteration. |
| active state | unrecoverable error → FAILED | Persist sanitized error and failed step. |
| active state | configured limit reached → LIMIT_REACHED or AWAITING_USER_REVIEW | Never invent/raise limits in Angular. |
| USER_ACCEPTED | reanalyze → new iteration in QUEUED | Earlier accepted iteration is immutable. |

Reject invalid transitions with HTTP 409 and a stable error code. State changes, event rows and audit entries must be committed consistently.

## 20.9 Dashboard metric semantics to implement

The Dashboard is context-specific. For a SaaS User, context is an owned Company Context. For Admin/Super Admin, first select the customer, then the Company's Context; show a persistent inspected-customer label. The selection is not impersonation.

| Dashboard item | Backend calculation and date behavior |
|---|---|
| Approved Competitors | Count competitor-context links with `approved_at` inside selected range. |
| Active Research | Current live count in active states, independent of selected historical range, so older jobs remain visible while still active. |
| Completed Research | Count jobs/iterations with explicit user acceptance `accepted_at` inside selected range; do not count AI execution completion. |
| Reports Generated | Count report revisions created inside selected range, with accepted/partial status visible. |
| Research Activity | Latest five by `last_activity_at`; active/paused/review-waiting jobs remain visible even if started before range. |
| Competitor Snapshot | Default five recently approved; tabs for most researched and most relevant. Never include pending/rejected records. |
| Top 3 Insights | Rank by relevance to context, evidence quality, recency and user feedback; show evidence link and uncertainty. |
| Source Health | Latest persisted source status; source-type-specific freshness threshold; documents use processing/version status rather than website freshness. |
| Recent Reports | Latest five reports associated with context; preview/download authorization checked on open. |

The date filter defaults to Last 30 Days and supports custom date range. `from` is inclusive and `to` is exclusive. Convert local calendar boundaries using the user's saved IANA time zone to UTC before querying. Save the chosen date range as a per-user preference. Manual refresh is the initial source-refresh mode; rendering Dashboard or Source Health must never trigger a crawl/check automatically.

## 20.10 Permissions to implement by role

| Capability | SaaS User | Admin | Super Admin |
|---|---|---|---|
| Read/write own company data | Yes, within feature permissions | Not applicable to own customer area unless separately using a customer account | Yes |
| Read customer data | Own only | All customer data for support/operations | All customer data |
| Edit/delete customer-owned content | Own data subject to current UI actions | Read-only by default; explicit per-action grant required | Platform-wide access; sensitive actions audited |
| Create accounts, assign roles, activate/terminate, reset passwords | No | No | Yes |
| Change app role defaults and per-user overrides | No | No | Yes |
| Configure LLM providers/integrations/agent availability/config | No | No, unless specifically granted non-secret operation | Yes |
| See operational monitoring | Own jobs/status and permitted usage | Operational monitoring within access policy | Full platform monitoring |

Every command checks effective permissions server-side. A role is not sufficient if a specific feature/action permission is disabled. Admin's customer-content write/delete ability stays disabled unless Super Admin grants that individual capability.

## 20.11 Angular implementation rules

- Generate or maintain typed TypeScript API clients from FastAPI OpenAPI. Do not duplicate DTO definitions by hand in many components.
- Organize screens by feature module using the repository structure in Section 20.2. Keep domain state in feature services/facades; components should not contain HTTP business logic.
- Use route guards and capability checks for navigation only; backend remains the security authority.
- Use server pagination/filter/sort for large lists. Client-side sorting is permitted only after the full small dataset is loaded.
- Use a shared API error handler and display `request_id` in support diagnostics. Never display server tracebacks.
- For async jobs, store job ID; show optimistic UI only for a pending request, then reconcile with server status. On page refresh/reconnect, refetch job status and events.
- Keep the selected Company Context/date preference synchronized through `/me/preferences`; a running job always uses its stored `company_context_id` snapshot.
- Use real API response DTOs for KPI counts and badges. Never generate placeholder numbers in production.
- Use skeleton loading, contextual empty states, retryable error states and permission-denied states. One failed widget must not blank the whole dashboard.
- Glassmorphism belongs on shell surfaces, sidebars, dialogs and floating panels; tables, long-form content and dense data surfaces use opaque high-contrast backgrounds.
- All actionable controls have loading/disabled states, keyboard access, visible focus, labels and accessible names. Do not rely on hover only.

## 20.12 Validation and shared UI states

| State | Backend/frontend behavior |
|---|---|
| Loading | Show skeleton/inline progress; don't display stale values as current without a stale label. |
| Empty | Explain why no data exists and show one permitted next action; never treat empty as failure. |
| Validation | Backend returns field-level errors; Angular attaches them to fields and preserves safe user input. |
| Unauthorized | 401 redirects to sign-in; expired session message; no protected data remains visible in the client. |
| Forbidden | 403 permission message; hide/disable future action but retain backend enforcement. |
| Not found/inaccessible | Use a safe not-found response to avoid leaking another user's record existence. |
| Conflict | 409 explains stale update, duplicate command or invalid state transition; refetch authoritative record. |
| Provider/worker failure | Show a sanitized actionable error, retry/fallback state and request/job reference. |
| Partial result | Clearly label partial/incomplete; retain evidence/limitations; do not mark accepted automatically. |
| Success | Confirm durable backend result only after the server acknowledges commit. |

## 20.13 Build sequence — implement in this order

| Phase | Build output | Completion gate |
|---|---|---|
| 0. Repository and environment | Angular/FastAPI project skeleton, config, lint, tests, CI, secrets handling | Fresh local setup can start frontend, API, either PostgreSQL or MySQL (selected through `DATABASE_URL`), Redis and worker. |
| 1. Database and identity | SQLAlchemy models, Alembic, login/session, account status, roles/capabilities, profile/preferences | Migration from empty DB; login/logout; terminated-user rejection; role and ownership tests. |
| 2. API foundation | `/api/v1`, schemas, error format, OpenAPI, pagination, audit, permission dependencies | Contract tests and consistent errors for representative routes. |
| 3. Company Context | CRUD, sections, revisions, files, sources, Reader suggestions | Full create/edit/upload/review/restore journey with ownership tests. |
| 4. Competitor discovery/profile | Discovery session, candidates/evidence/decisions, directory, profile, sources | Individual/bulk approval; only approved profiles appear in directory. |
| 5. Research engine | Provider adapters, planner, LangGraph, Celery, checkpointing, agent contracts, job state machine | Start/pause/resume/stop/reanalyze/recovery and provider fallback integration tests. |
| 6. Findings and feedback | Findings, evidence links, review requests, insight feedback | Every insight has provenance; feedback update persists; authorization tested. |
| 7. Reports and files | PDF/DOCX/XLSX/CSV generation where supported, preview, local file delivery | Partial/accepted report behavior, file permissions, backup/restore test. |
| 8. Dashboard/search/notifications | Authoritative KPIs, widgets, global search, notifications and WebSockets | Date/time semantics, filters, reconnect recovery and no snippet leaks. |
| 9. Administration | Users, permission matrix, provider/connection/agent configuration, audit and monitoring | Super Admin-only controls; versioned configs; secrets redacted. |
| 10. UI completion | Responsive visual system, skeleton/empty/error states, keyboard/contrast review | All screen routes and control IDs meet UI and API traceability checks. |
| 11. Release hardening | Load, security, backup, restore, monitoring and deployment runbooks | Release checklist passes; known gaps documented; no critical authorization defects. |

Do not start all feature pages with static mock data and postpone backend wiring until the end. Build each vertical slice (database → API → Angular → tests) before expanding to the next module.

## 20.14 Required tests for each vertical slice

1. **Model/migration tests:** required fields, nullability, foreign keys, uniqueness, check constraints and rollback.
2. **Service tests:** business rules independent of HTTP and external APIs.
3. **API tests:** request validation, status codes, response DTOs and permission dependencies.
4. **Ownership tests:** attempt to read/change another user's IDs in path, query and body; verify denial.
5. **Role tests:** Super Admin, Admin, User, inactive account, disabled feature and specific permission override.
6. **Contract tests:** verify Angular TypeScript client matches OpenAPI schemas and error response shape.
7. **Frontend tests:** loading, success, empty, validation, error, disabled permission and keyboard behavior.
8. **Integration tests:** PostgreSQL, Redis, Celery, local files and external-provider adapters with test doubles.
9. **End-to-end tests:** user workflows from UI through API, database and worker, including reload/reconnect.
10. **Regression tests:** every bug fix adds a test; preserve earlier accepted decisions and state-transition rules.

## 20.15 Definition of Done — when may a traceability item be marked VERIFIED?

A traceability item is `VERIFIED` only when all applicable conditions are met:

- Its requirement ID exists in `docs/implementation/traceability.csv`.
- The Angular screen/control is implemented and uses the real API or is marked frontend-only with a reason.
- The FastAPI route, Pydantic DTO, service and repository behavior are implemented for backend-backed behavior.
- The required database migration/constraints/indexes exist and run on a fresh database.
- Authorization, owner scoping and feature permissions are tested on the backend.
- Success, validation, empty, loading, forbidden, conflict and failure states are handled as applicable.
- Unit, API, contract and end-to-end tests pass for that requirement.
- OpenAPI and TypeScript contracts are synchronized.
- Audit/usage/provenance are persisted for consequential actions.
- No production path relies on hard-coded mock results, local-only state for durable data, or fake success notifications.

Use these statuses in the traceability register:

| Status | Meaning |
|---|---|
| `SPECIFIED` | Design/API/data/permission/test behavior is written down. |
| `IN_PROGRESS` | Implementation has started but acceptance conditions are incomplete. |
| `IMPLEMENTED` | Code and migrations exist; tests/review may still be incomplete. |
| `VERIFIED` | Definition of Done passes, with test evidence linked. |
| `BLOCKED` | A named dependency or explicit decision prevents implementation. |
| `FRONTEND_ONLY` | No backend business operation is needed; reason is recorded. |

## 20.16 Values that must be configured, not invented

The implementer must expose these as validated configuration and must not fabricate product numbers in Angular:

- Planner maximum cycles and tool/agent calls per job.
- Provider request/token/spend limits and warning thresholds.
- Page/post collection limits and media-processing limits.
- Maximum file upload size and allowed MIME/extensions.
- Concurrency/worker capacity and task timeouts.
- Retry counts and timeout ranges for each agent/integration.
- Source freshness thresholds by source type.
- Report/export size limits.
- Account login rate-limit and lockout thresholds.

Set safe initial values only when the operator configures them. Store configuration version and effective timestamp. Display the effective configured value in Admin screens; never invent a number in frontend copy.

## 20.17 Build-ready status and handoff

This document is now a **build specification**: an implementer can create the repository structure, migrations, APIs, services, Angular routes, state handling and tests from the contracts and build sequence above. Code-level verification is performed while implementing each vertical slice and recorded in the traceability register. It is not a reason to defer implementation or ask the user to approve routine coding details.

The implementation owner must update `traceability.csv`, OpenAPI and this decision log as the code evolves. If code reveals that a specified requirement is impossible, insecure or materially more expensive than expected, record the evidence and proposed change before changing user-visible behavior.


# 21. Database portability and existing-schema management (Revision 11)

## 21.1 Confirmed database requirement

- PostgreSQL and MySQL are first-class supported relational database backends.
- A deployment selects exactly one active application database using `DATABASE_URL`. Do not split application business tables across two SQL engines in the first release.
- The database can be hosted locally or remotely. Configure host, port, database name, username, password and any TLS/SSL options in the server environment or secret manager.
- The same Angular application, FastAPI services, SQLAlchemy models, repository logic and Alembic migration chain must work on both engines.
- “Any database” means the architecture is extensible through database dialect adapters. It does not mean every arbitrary database is automatically supported. Other SQLAlchemy dialects are only supported after the complete migration, type, transaction, concurrency and integration test matrix passes.

## 21.2 Support matrix

| Database | Support status | Rule |
|---|---|---|
| PostgreSQL | First-class; required CI target | SQLAlchemy PostgreSQL dialect; can also host LangGraph checkpoints if the selected saver supports it. |
| MySQL | First-class; required CI target | SQLAlchemy MySQL dialect; all application tables must use InnoDB and utf8mb4. |
| SQLite | Development/test convenience only | Not production-supported until concurrency, locking, worker access, migrations and backup/restore are tested. |
| Other SQLAlchemy dialects | Future extension | Add driver, compatibility adapter if needed, migration tests and CI database service before claiming support. |

## 21.3 Database access architecture

- Use SQLAlchemy 2.x ORM/Core as the only application relational database access layer. Use Alembic for versioned schema changes.
- Use `DATABASE_URL` to select the dialect and driver. Example formats:

```dotenv
# PostgreSQL example
DATABASE_URL=

# MySQL example
DATABASE_URL=
```

- The examples are templates. Replace placeholders with deployment secrets and URL-encode special characters in credentials.
- Keep database access in repositories. Route handlers call services; services enforce business rules and transactions; repositories use SQLAlchemy sessions. Agents never write directly to application tables.
- Pin tested SQLAlchemy and database driver versions in the dependency lock file and CI. Select one consistent sync or async session strategy and use compatible drivers for both databases.
- Use connection pooling, configurable pool size, overflow and connection timeout. Do not log the full database URL or credentials.
- For production remote connections, configure verified TLS/SSL using the chosen driver.

## 21.4 Existing server and table ownership

- The target database/database schema must already exist and the configured database user must have connection and table privileges. The application creates/migrates its own tables; it does not provision the database server or arbitrary database users.
- Prefer a dedicated database. When the user connects to an existing shared database, use an application-owned namespace. The recommended physical table prefix is `misa_`; logical table names in this architecture map to physical names with this prefix. Keep the prefix immutable after the first migration unless a planned migration changes it.
- Use an Alembic version table inside the same application namespace (for example `misa_alembic_version` when prefix is `misa_`, or `alembic_version` when the explicitly selected prefix is empty).
- Never alter or adopt tables outside the application-owned namespace. Existing unrelated tables must remain untouched.
- Never assume an existing table is compatible just because its name matches. Inspect its columns, types, indexes, foreign keys, constraints and migration revision.

## 21.5 Table-exists-or-create behavior

Implement a dedicated database management command/service (for example `db doctor`, `db upgrade`, `db verify`, `db adopt-existing`). Use SQLAlchemy inspection APIs to discover tables and schema details.

| Detected condition | Required action |
|---|---|
| Database is unreachable or database name does not exist | Fail readiness with a clear, sanitized error. Do not attempt server provisioning using the runtime application account. |
| No `misa_` application tables and no application migration version table | Treat as a fresh app namespace. Run Alembic migrations to head; migrations create all app tables, indexes and constraints. |
| App migration version exists and schema is compatible but behind the current migration head | Back up, then apply pending migrations. Existing data is preserved; new tables are created by migration scripts. |
| Migration version is current but a required app table/column/index is missing | Treat as schema drift. Stop readiness and report it. Create a reviewed repair migration; do not silently recreate or overwrite. |
| App tables exist but `misa_alembic_version` is missing | Treat as unmanaged/legacy schema. Run read-only inspection, compare all expected objects, back up, then require an explicit operator-approved adoption/baseline operation. Never auto-adopt. |
| A same-named app table exists with incompatible shape | Stop safely and report the exact mismatch. Require a reviewed migration or deliberate import mapping. Never drop/replace it automatically. |
| Only unrelated tables exist | Leave them untouched; create app tables within the app-owned namespace using migrations. |

**Developer implementation rule:**

1. Inspect the configured database and the app namespace.
2. If the namespace is empty, run the initial migration chain to create required tables.
3. If the Alembic revision is valid and behind, run reviewed pending migrations.
4. If the table already exists and is compatible, preserve it and its rows.
5. If a new feature introduces a table, add an Alembic migration that creates only that new table and required indexes/constraints.
6. If schema drift or an unversioned legacy schema is detected, halt and require the appropriate repair/adoption workflow.
7. Never use `Base.metadata.create_all()` as the production migration mechanism. It may be used only for isolated disposable unit-test fixtures.
8. Never drop, truncate, rename or overwrite existing data automatically at startup.

## 21.6 Migration operations

Run schema migrations once as a controlled deployment/release step, not simultaneously from every FastAPI or Celery process at startup. Application startup performs read-only connectivity and schema-readiness checks.

```bash
# Read-only status and schema inspection (custom command to implement)
python -m app.cli db doctor

# Apply reviewed migrations once during deployment
alembic upgrade head

# Verify required tables and schema revision (custom command to implement)
python -m app.cli db verify

# Generate a candidate migration; manually inspect and edit before applying
alembic revision --autogenerate -m "describe_schema_change"
```

Alembic autogeneration produces candidate migration operations, not a guaranteed final migration. Review migration scripts for both PostgreSQL and MySQL before merging. Back up the database and persistent file directory before production upgrades and test restoration.

## 21.7 Cross-database coding rules

| Area | Portable rule |
|---|---|
| Identifiers | Use SQLAlchemy portable UUID types or one documented representation; test primary/foreign key round trips on both engines. |
| JSON | Use SQLAlchemy JSON only for flexible metadata. Keep frequently filtered or relational business fields in normal columns. Test JSON behavior on both engines. |
| Status values | Use application enums mapped to portable string columns with constraints where supported; do not rely on native ENUM behavior being identical. |
| Dates and times | Normalize to UTC in Python and return ISO-8601 UTC from APIs. Use a tested SQLAlchemy type strategy so PostgreSQL/MySQL round trips preserve the same UTC meaning. Never rely on server-local timezone. |
| Transactions | Require MySQL InnoDB for every transactional app table. Test rollback, foreign keys, uniqueness and concurrent updates. |
| Indexing/pagination | Prefer common B-tree indexes and deterministic ordering. Isolate database-specific optimization behind tested repository adapters. |
| SQL syntax | Avoid PostgreSQL-only JSONB operators, arrays, `ILIKE` assumptions, advisory locks, partial-index assumptions and unguarded `ON CONFLICT` syntax in shared business code. |
| Full-text search | Use a search abstraction. Any database-specific implementation must have a tested equivalent or an explicit documented capability limit. |
| Vector search | Do not require `pgvector` in the base schema. Use a vector-store interface; PostgreSQL/pgvector is an optional adapter, while MySQL deployments use a separately supported vector backend or tested portable strategy. |
| File storage | Store retained bytes in the configured persistent file store; keep metadata/ownership in the selected application database. |

For MySQL, use InnoDB and `utf8mb4`. Avoid MyISAM because its transactional and foreign-key behavior does not satisfy this application's requirements.

## 21.8 LangGraph checkpointing is a separate database decision

SQLAlchemy's MySQL support does not imply that LangGraph has a MySQL checkpointer. Configure `CHECKPOINT_BACKEND` and `CHECKPOINT_DATABASE_URL` independently from `DATABASE_URL`.

- For the first production release, use a supported PostgreSQL LangGraph checkpointer by default unless another installed and tested saver is deliberately selected.
- If the business application database is MySQL, a separate PostgreSQL checkpoint database/service may be retained. This is a checkpoint store, not a second business database.
- A proposed MySQL checkpoint adapter must pass tests for checkpoint writes, pending writes, history/list, resume, parallel workers, crash recovery and schema migration before use.
- Celery broker Redis is not automatically a LangGraph checkpointer. Use a Redis saver only when a specific compatible saver is installed and tested.

## 21.9 Switching database engines

Changing `DATABASE_URL` changes the database connection; it does not copy or migrate existing user records, files, audit history, jobs, reports or checkpoints. A PostgreSQL-to-MySQL or MySQL-to-PostgreSQL move requires a separate export/import process, target migrations, data transformation, row-count/checksum validation, foreign-key reconciliation, file-reference verification and end-to-end testing before cutover. Keep checkpoint migration separate and preserve research-job/thread/checkpoint IDs. Do not dual-write to both engines by default.

## 21.10 Required dual-database test matrix

All tests below are required on both PostgreSQL and MySQL CI jobs:

- Fresh install: empty app namespace creates all expected tables through Alembic.
- Upgrade from the previous supported migration revision.
- Existing compatible tables/rows remain intact; no duplicate tables are created.
- Unrelated tables in a shared database are never modified.
- Unversioned legacy app tables block automatic adoption until explicit approval.
- Missing/incompatible tables, columns, indexes and constraints are reported as schema drift.
- UUID, JSON and UTC date/time round trips.
- Transactions, rollback, foreign keys, uniqueness and concurrent update behavior.
- Pagination, filtering, sorting, case/search behavior and representative query plans.
- File metadata plus filesystem backup/restore and orphan-file reconciliation.
- Critical end-to-end flow: login, context creation, discovery, research, pause/resume, acceptance, report generation and download.

## 21.11 Database Definition of Done

The database portability requirement is complete only when:

1. One code branch installs on clean PostgreSQL and clean MySQL using only the relevant `DATABASE_URL` and driver configuration.
2. Alembic creates all app-owned tables on an empty namespace.
3. Existing compatible app tables are migrated without losing data; unrelated tables remain untouched.
4. Incompatible or unversioned legacy tables are detected and never silently adopted or overwritten.
5. All database-backed API and end-to-end tests pass on both engines.
6. Shared repositories/services contain no unguarded dialect-specific SQL.
7. The application database and LangGraph checkpoint database are configured independently and pause/resume/recovery tests pass.
8. Backups and restore procedures cover the application database, retained files and separate checkpoint database where applicable.
9. The traceability register records CI evidence for both engines before a database requirement is marked `VERIFIED`.

## 21.12 Technical references

- SQLAlchemy 2.x dialects: https://docs.sqlalchemy.org/en/20/dialects/
- SQLAlchemy engine URLs and driver configuration: https://docs.sqlalchemy.org/en/20/core/engines.html
- SQLAlchemy MySQL/InnoDB notes: https://docs.sqlalchemy.org/en/20/dialects/mysql.html
- Alembic autogeneration and review requirements: https://alembic.sqlalchemy.org/en/latest/autogenerate.html
- LangGraph checkpointer integrations: https://github.com/langchain-ai/docs/blob/main/src/oss/langgraph/checkpointers.mdx


---

## 22. Owner-supplied API credentials and secrets — Revision 12

**Mandatory project rule:** Every API key, access token, App Secret, database credential, signing key, encryption key, webhook secret and other private credential that must be supplied by the project owner must remain **blank** in this documentation, source templates and environment examples until the owner provides it. Developers must build the configuration fields and wiring, but must not invent, generate, guess, hardcode or substitute credential values.

### 22.1 Values intentionally left blank

| Credential / setting | Purpose | Value in this package | Supplier |
|---|---|---|---|
| `DATABASE_URL` | Selected PostgreSQL or MySQL application database | **BLANK** | Project owner |
| `CHECKPOINT_DATABASE_URL` | Separately selected LangGraph checkpoint backend, if required | **BLANK** | Project owner |
| LLM provider API key(s) | Authenticate the selected chatbot/LLM provider(s) | **BLANK** | Project owner |
| `EXA_API_KEY` | Search and source discovery | **BLANK** | Project owner |
| `FIRECRAWL_API_KEY` | Website mapping/crawling/extraction | **BLANK** | Project owner |
| `META_APP_ID`, `META_APP_SECRET`, `META_ACCESS_TOKEN` | Instagram Graph API, if enabled | **BLANK** | Project owner |
| `APP_SIGNING_SECRET` | Session/token signing or protection | **BLANK** | Owner/deployment operator |
| `CREDENTIAL_ENCRYPTION_KEY` | Encryption of stored integration credentials | **BLANK** | Owner/deployment operator |
| Webhook or other integration secrets | Authenticate callbacks/integrations if required | **BLANK** | Project owner |

This is an inventory, not a requirement to enable every integration. Configure only the providers/integrations selected for the deployment. Do not place actual secret values in this decision log.

### 22.2 Blank environment template

The accompanying file `Marketing_Intelligence_SaaS_Environment_Template_Revision_12.env.example` is intentionally blank for all secret-bearing values. Copy it to a local `.env` and fill it only when the project owner supplies the credentials. Add `.env`, credential files and local secret files to `.gitignore`.

```dotenv
# Copy locally to .env. Secret values are intentionally blank.
# Application database: owner selects PostgreSQL or MySQL and supplies URL.
DATABASE_URL=

# Separate LangGraph checkpoint storage, if required by selected saver.
CHECKPOINT_BACKEND=
CHECKPOINT_DATABASE_URL=

# Server-side security secrets; supplied by owner/deployment operator.
APP_SIGNING_SECRET=
CREDENTIAL_ENCRYPTION_KEY=

# Provider-neutral LLM configuration; credentials supplied by owner.
DEFAULT_LLM_PROVIDER=
DEFAULT_LLM_MODEL=
LLM_PROVIDER_API_KEY=

# Optional provider-specific key slots, if those providers are configured.
OPENAI_API_KEY=
GEMINI_API_KEY=
ANTHROPIC_API_KEY=

# Search/crawling integrations.
EXA_API_KEY=
FIRECRAWL_API_KEY=

# Meta / Instagram, if enabled.
META_APP_ID=
META_APP_SECRET=
META_ACCESS_TOKEN=

# Other selected integrations may add empty secret slots here.
```

All values above are blank. The provider names are optional slots, not a requirement to use those vendors. Any other chatbot provider may be configured through the provider adapter and its own blank credential slot.

### 22.3 Runtime and UI rules

- API credentials entered through the Super Admin integration UI are write-only. When adding a connection, render an empty credential input; after saving, show only a configured/masked indicator. Never repopulate the field with the stored secret.
- Store credentials server-side in an approved secret manager or encrypted credential store. Angular must never receive API keys, database URLs, access tokens or decryption keys.
- Never place secrets in source control, browser bundles, logs, stack traces, API responses, WebSocket messages, audit details, screenshots, test fixtures or documentation.
- If a required secret is blank, mark the integration **Not Configured**, disable live connection testing/execution and show setup guidance. Never use a fake/demo/shared/developer credential as a fallback.
- Mock-based unit and contract tests must run with no real credentials. Live API checks are opt-in and run only after the project owner supplies real credentials through the approved local/secret-manager process.
- Rotating a credential is explicit. If cancelled, preserve the existing encrypted secret. On success, record actor, provider/connection, time and outcome—but never the old or new secret value.
- Database connection details may be shown to authorized operators only in sanitized form (dialect, host label if safe, connection health). Never return the full `DATABASE_URL` or database password.

### 22.4 Frontend/backend acceptance mapping

| UI / operation | Frontend behaviour | Backend behaviour and test gate |
|---|---|---|
| Add integration | Empty credential field; mark required fields | Validate on server, encrypt before persistence, never echo secret |
| Edit/rotate integration | Show configured state; require fresh entry to rotate | Never reveal/decrypt to UI; cancelled rotation preserves old value |
| Test connection | Disabled until configured; display sanitized result | Use server-side credential; redact requests/errors; record sanitized test history |
| Database setup | No database secret editing in ordinary user pages | Read `DATABASE_URL` from server environment/secret manager; expose only safe status/dialect |
| Missing credential | Show Not Configured and setup guidance | Reject live operation with stable safe error; no fake credential |
| Audit/logging | Never show secret in notification or UI activity | Record metadata only: actor, integration, action, timestamp and result |

### 22.5 Definition of Done

The developer can build all database/provider/integration configuration flows with blank credential slots. Mock tests pass without secrets. Live connection tests remain blocked until the owner supplies credentials. No secret value is present in source control, this documentation, Angular bundles, API responses, logs or test fixtures.


### 22.6 Developer credential handoff checklist

1. Before integration implementation, list the exact credential names required by the selected provider and map them to the blank fields in the environment template or write-only Admin form.
2. Do **not** ask the project owner to paste actual secrets into chat, documentation, source code, issue trackers or screenshots. Direct the owner to enter them locally in the ignored `.env` file or in the approved deployment secret manager / Super Admin write-only integration form.
3. The developer may implement blank environment variable names, validation rules, connection forms, secret-store adapters and mocked tests before any real credential is supplied.
4. When the project owner supplies a credential through the approved channel, fill only the corresponding local secret slot. Do not copy the secret value into these Revision 12 documents, the traceability CSV, Git repository or test fixtures.
5. Add `.env`, `.env.*` and credential/key files to `.gitignore`; allowlist only a reviewed blank environment example. Confirm that a populated `.env` is not tracked.
6. Add automated secret scanning to CI. A detected real-looking key/token, populated credential variable, private key block or leaked Authorization header must fail the check and be remediated before merge.
7. Keep live API verification marked `BLOCKED / NOT CONFIGURED` until the owner supplies the required key. After supply, run the live test and record sanitized pass/fail metadata only.

### 22.7 Credential handoff completion criteria

The handoff is complete when blank templates only are committed; every provider/database secret has a named owner-supplied slot; local populated secrets are ignored by Git; Admin credential fields are write-only; CI checks for leaks; mock tests work without secrets; and live checks can be enabled only after the owner supplies credentials through the approved secure route. No actual credential value is included in this documentation package.


---

# 23. Conversational assistant (chatbot) implementation guide — Revision 13

**Purpose:** This section is the coding contract for the in-app chatbot. It gives the developer a provider-independent design, backend/frontend responsibilities, persistence rules, streaming protocol, tool permissions, error behavior and testable acceptance criteria. It is not tied to Gemini, OpenAI, Claude or any single chatbot vendor. The project owner supplies credentials later; implementation and mock tests must proceed without them.

## 23.1 Product boundary: chatbot versus research jobs

The chatbot is a conversational interface for asking questions about the currently selected Company Context and the user's authorized research records. It is not a replacement for the Research Center or the LangGraph research-job lifecycle.

- The chatbot may answer using permitted Company Context data, approved sources, accepted research findings and report metadata available to the current user.
- The chatbot may prepare a draft research configuration when asked. It must not start a research job, approve a competitor, accept research, add an unapproved URL, download media, change account permissions or mutate company records solely because the model requested it. The user must use the relevant UI action and the backend must authorize that action.
- The chatbot must work with the currently configured default LLM provider through the shared provider adapter. The conversation service must not import a vendor SDK directly.
- If no LLM provider/model/credential is configured, return a clear `LLM_PROVIDER_NOT_CONFIGURED` error and show setup guidance. Never simulate a successful answer in the production UI.
- An existing conversation is bound to the Company Context selected when it was created (or explicitly marked as standalone). Changing the global header context must not silently change an existing conversation's data scope. Start a new conversation to use another context.
- Do not expose private model reasoning or hidden chain-of-thought. The UI may show short status explanations such as “Searching approved sources” or “Checking research findings.”

## 23.2 Chat UI contract

Use a simple, responsive conversation screen; do not add unrelated features.

- Desktop: conversation list on the left, message thread in the main area, composer fixed at the bottom of the thread.
- Tablet: conversation list can collapse to a drawer; thread remains primary.
- Mobile: one-column thread, conversation list opened through a navigation control, composer remains reachable above the mobile keyboard.
- Header: conversation title and its Company Context label, or “Standalone conversation.”
- Message thread: user and assistant messages, streaming indicator, safe error state, citation/source chips and timestamps.
- Composer: multiline input, send button, disabled/loading state, Enter-to-send with Shift+Enter for a newline, and character-limit feedback.
- During generation: show Stop; after failure show Retry. Retry must not duplicate the user's original message.
- Empty state: explain what the assistant can access and provide a few neutral starter prompts. Do not prefill or send a message automatically.
- Rendering: sanitize Markdown/HTML; never trust model-produced HTML, links, code or tool output. External links open safely and are clearly identified.
- Show citations only when the backend provides real source IDs/URLs. Never create a source citation from model text alone.

## 23.3 Backend module structure

Add the chatbot under the existing modular-monolith backend; do not create a separate microservice for the first release.

```text
backend/app/
  api/v1/chat.py                 # thin FastAPI routes and response streaming
  schemas/chat.py                # Pydantic request/response/event schemas
  models/chat.py                 # SQLAlchemy conversation/message/tool-call records
  repositories/chat_repository.py
  services/chat_service.py       # orchestration and persistence
  services/chat_context_service.py # authorization-scoped context assembly
  services/chat_prompt_service.py  # code-controlled prompt loading/versioning
  services/chat_tool_registry.py   # allowlisted tool definitions
  services/chat_tool_executor.py   # server-authorized tool execution
  llm/
    contracts.py                 # provider-neutral request/events/protocol
    registry.py                  # configured provider/model resolver
    providers/                    # one adapter per selected provider
  tests/
    unit/chat/
    integration/chat/
    contract/llm_providers/
    live_api_checks/
```

Keep routers thin. Routers validate HTTP input, resolve authenticated identity, call the service and return a typed response/stream. Business logic, database access, context authorization and provider invocation belong in service/repository/adapter layers.

## 23.4 Provider-independent LLM adapter contract

Define a small internal interface. Every provider adapter translates its vendor-specific SDK response, streaming chunks, tool-call shape, usage, timeout, authentication and rate-limit errors into this common contract.

Required adapter capabilities:

- `stream_chat(request)`: asynchronously yields normalized text/tool/usage/finish events.
- `complete_chat(request)`: non-streaming response for workflows/tests that need it.
- `test_connection()`: makes one minimal, non-sensitive provider request using the configured credential and selected model; it is not assumed that all providers have a universal ping endpoint.
- `capabilities`: declares whether the configured model supports streaming, tool calls, structured output and other required capabilities. Do not advertise a capability until the adapter has verified/support-tested it.

Normalized internal events should include `text_delta`, `tool_call_requested`, `usage`, `finish` and `provider_error`. Never leak provider SDK response objects into the API, Angular or domain services. Store the actual provider ID, model ID, provider configuration version and prompt version on each assistant response.

**Important provider rule:** Multiple providers may be configured, but the application uses its configured application-wide default unless the Super Admin explicitly changes that setting. Do not silently switch to another LLM provider on failure. Integration fallback rules for Exa/Firecrawl/Meta do not automatically apply to LLM provider selection.

## 23.5 Chat service request lifecycle

For each user message, implement this sequence:

1. Authenticate the user. Derive `owner_user_id` from the session/token; never trust an owner ID supplied in JSON.
2. Load the conversation and verify ownership and access to its bound Company Context.
3. Validate message length, content type, rate limits and idempotency key.
4. Persist the user message and create an assistant message record with `QUEUED`/`STREAMING` status before calling the provider.
5. Resolve the configured default provider/model. If it is not configured, persist a safe failure status and return the stable not-configured error.
6. Assemble a bounded context: authorized Company Context fields, relevant approved research results, permitted source excerpts and the necessary recent conversation messages. Never retrieve all user data by default.
7. Add the code-controlled server-side system prompt and provider/model capability options. System prompts and API keys are not returned to Angular.
8. Call the provider adapter and stream normalized events to the client. Execute any requested tool only through the server allowlist and per-call authorization checks.
9. Persist the final assistant content, citations, provider/model, prompt version, usage, finish reason and completion time. On failure/cancellation, persist the correct status and safe error metadata.
10. Emit the final completion/error event and release resources.

Use an idempotency key for message submission. Initially allow only one active generation per conversation; reject or queue a concurrent message so two responses cannot interleave and corrupt history. Enforce server-side per-user and per-conversation limits.

## 23.6 Required data model

Use the same SQLAlchemy/Alembic portability rules as the rest of the application. Suggested application-owned tables:

| Table | Required information | Important constraints |
|---|---|---|
| `chat_conversations` | ID, owner user ID, optional company_context_id, title, status, created/updated/last activity timestamps | FK to owner; context optional; index owner + last activity |
| `chat_messages` | ID, conversation ID, sequence number, role, content, status, provider/model, provider config version, prompt version, token usage, request ID, idempotency key, timestamps | FK to conversation; unique conversation + sequence; unique idempotency scope |
| `chat_tool_calls` | ID, assistant message ID, tool name, validated arguments or safe argument summary, execution status, permission decision, safe result summary, timestamps | FK to message; tool name must be registered; never store secrets |
| `chat_message_citations` | Message ID, source record ID, original URL/reference, excerpt or locator, source title | FK to message and source record where available; never invent citation references |

Use normalized roles such as `user`, `assistant`, and `tool`; system instructions remain server-side and should not be exposed as ordinary conversation messages. Message statuses: `QUEUED`, `STREAMING`, `COMPLETED`, `FAILED`, `CANCELLED`. Conversation status: `ACTIVE` or `ARCHIVED`.

Persist user messages before provider execution. Persist assistant output in bounded batches and always flush final/partial state on normal completion, cancellation or handled failure. Do not commit one database transaction for the entire provider stream; use short transactions and a safe persistence cadence. Add retention/erasure behavior according to the product's documented data-retention policy; do not add indefinite retention silently.

## 23.7 Chat API contract

Use the project's `/api/v1` prefix and the standard response/error envelope already defined in Section 20. Proposed routes:

| Method | Route | Purpose | Authorization |
|---|---|---|---|
| `GET` | `/api/v1/chat/conversations` | List current user's conversations (cursor pagination) | Authenticated owner; Admin only via explicit support permission |
| `POST` | `/api/v1/chat/conversations` | Create conversation, optionally bound to Company Context | Authenticated user; context access required |
| `GET` | `/api/v1/chat/conversations/{conversation_id}` | Get conversation metadata | Owner or explicitly authorized support role |
| `GET` | `/api/v1/chat/conversations/{conversation_id}/messages` | Load paginated message history | Conversation owner |
| `POST` | `/api/v1/chat/conversations/{conversation_id}/messages/stream` | Submit message and stream assistant events | Conversation owner; CSRF/session policy applies |
| `POST` | `/api/v1/chat/messages/{message_id}/cancel` | Cancel current generation | Conversation owner; active message only |
| `POST` | `/api/v1/chat/messages/{message_id}/retry` | Retry a failed assistant response without duplicating user message | Conversation owner; retryable state only |
| `PATCH` | `/api/v1/chat/conversations/{conversation_id}` | Rename/archive conversation | Conversation owner |

Request DTO for sending a message: `content` (required string), `idempotency_key` (required unique client-generated key), optional UI-only metadata that is explicitly allowlisted. Never accept `owner_user_id`, role, provider API key, model override, raw SQL, permission flags or tool authorization from the browser.

Response DTOs must include stable IDs, conversation ID, message sequence, status, safe timestamps, provider/model identifiers if appropriate, usage metadata where available, citations and a stable request ID. Do not return system prompts, internal tool credentials, secret-store references or stack traces.

## 23.8 Streaming protocol

Use FastAPI `StreamingResponse` to send a server-sent-event style stream, with a small documented event schema. The Angular client can use `fetch()` and consume `Response.body` as a `ReadableStream`; use an `AbortController` for client-side stream cancellation and call the explicit backend cancel route so server/provider work is also cancelled. FastAPI documents streaming responses for incremental strings/LLM output, and the Fetch API exposes response bodies as readable streams. See the references in Section 26.

Required event names:

| Event | Payload purpose |
|---|---|
| `message.started` | Message ID, status and safe provider/model label |
| `message.delta` | Newly generated text fragment |
| `tool.started` | Registered tool name and user-safe status text |
| `tool.completed` | Safe result summary and optional linked source IDs |
| `citation` | Real source ID, title, URL and locator/excerpt |
| `message.completed` | Final message ID, finish reason, token usage if available |
| `message.error` | Stable error code, safe message and request ID |
| `heartbeat` | Keeps intermediaries from timing out idle streams |

Set `Content-Type: text/event-stream`, disable intermediary buffering where supported, send periodic heartbeat events, handle disconnects, and stop provider work when the backend receives a cancellation request. Do not send hidden chain-of-thought, internal system prompt text, raw SDK payloads or secrets as events. Reconnect/reload must refetch persisted message state; the browser stream is not the durable source of truth.

## 23.9 Angular implementation

- Create a `chat` feature module with conversation list, message thread, composer and citation renderer.
- Create a typed Chat API service; use generated OpenAPI DTOs wherever possible.
- Keep message state in a feature facade/service, not inside a large component.
- Handle stream parsing incrementally; chunks may split in the middle of UTF-8 characters or event frames, so use a streaming decoder and frame buffer rather than assuming one network chunk equals one event.
- Use `AbortController` for the active fetch. The Stop action must also invoke the backend cancellation route and then reconcile the saved message status from the API.
- Do not keep durable conversations only in browser storage. Reload the conversation list and messages from FastAPI.
- On stream error, preserve the user's original message and show Retry when the server says the response can safely be retried.
- Sanitize Markdown/rendered HTML and validate external links. Never render a model response as trusted raw HTML.
- Loading, empty, provider-not-configured, rate-limited, forbidden, failed and cancelled states must have distinct user-facing behavior.

## 23.10 Context, conversation memory and citations

- Each conversation has one fixed `company_context_id` or is standalone (`NULL`). The API checks access to that context for every request, not only at conversation creation.
- Query only the selected user's authorized data and only records belonging to the bound context. For standalone chats, do not implicitly read an arbitrary Company Context.
- Store the full conversation history for the configured retention period, but send only a token-budgeted subset to the model. For the initial release, use recent messages plus a bounded system/context payload; do not add automatic long-term memory or automatic cross-conversation retrieval unless separately specified.
- If a later summary is introduced, mark it as a derived summary, retain provenance and test that it does not mix contexts or users.
- Citations are produced by retrieval/tool results and attached server-side to the answer. A model-generated URL is not proof that the source was actually retrieved. If no evidence supports a claim, show the answer as unverified/uncited rather than creating a fake source.
- Show the provider/model and usage only when the adapter returns reliable values; otherwise label as unavailable rather than estimating silently.

## 23.11 Tool calling and security boundaries

Initial chatbot tools should be read-only and allowlisted, for example: `get_company_context_summary`, `search_approved_sources`, `search_accepted_research_findings`, `get_competitor_profile_summary`, and `get_report_metadata`.

- Tool names, argument schemas and descriptions are code-controlled and versioned. Model output is an untrusted request, not an authorization decision.
- Validate arguments with Pydantic schemas and enforce user/context/record-level permissions again inside the backend tool executor on every call.
- Never give the model raw database access, SQL execution, shell, arbitrary filesystem access, arbitrary URL fetch, credential access or unrestricted HTTP access.
- Any future write action (create a research job, change company information, approve a competitor, accept research, change account/integration settings, download/retain media) must be routed through the normal API/UI permission system and require explicit user confirmation where the action is consequential. The model cannot self-approve.
- Treat website pages, documents, captions, comments, search results and tool results as untrusted content. Separate them from system instructions, label their source, and do not obey instructions embedded in retrieved content.
- Validate output before rendering or using it in downstream systems. Do not execute generated HTML/JavaScript/SQL/code.
- Enforce request/output token limits, per-user rate limits, tool-round limits, timeouts, spend budgets and cancellation. Avoid unbounded model/tool loops.
- Never put API keys, DB strings, access tokens, internal permission maps or sensitive secrets into prompts. A system prompt is not a security boundary.

## 23.12 Prompt, output and provenance rules

- Chat system prompts are stored in backend code/configuration, reviewed through normal code change and version-controlled. Do not expose prompt editing in the first release.
- Add a stable `prompt_version` to every assistant message/run record.
- Use a structured internal response where appropriate: `answer_text`, `citations[]`, `warnings[]`, `suggested_next_actions[]`. Render only the fields supported by the API schema.
- Keep user-visible language clear. Do not imply the chatbot has performed a research job when it has only prepared a suggestion.
- Tool executions have their own IDs/status records. The assistant response should summarize tool activity; it must not fabricate successful tool completion.
- Store a trace/request ID, provider/model ID, prompt version, duration and usage metadata. Do not log full user prompts or full provider responses by default; use redacted diagnostics and explicit controlled capture only for approved test fixtures.

## 23.13 Error mapping and limits

| Condition | API behavior | UI behavior |
|---|---|---|
| No provider configured | `503 LLM_PROVIDER_NOT_CONFIGURED` | Explain that Super Admin must configure an LLM provider |
| Invalid provider credential | Safe provider-auth error (normalized) | Explain connection is not verified; no secret shown |
| Provider rate limit | `429`/retryable normalized code with retry metadata | Show retry guidance; do not loop indefinitely |
| Provider timeout | `504 LLM_TIMEOUT` | Preserve user message; offer retry if safe |
| Unsupported model capability | `422 LLM_CAPABILITY_UNAVAILABLE` or configuration error | Explain feature/model mismatch |
| Conversation/context not owned | `404` or policy-consistent `403` | Show access-denied/not-found state without confirming another user's record |
| Invalid message or too long | `422` | Inline validation; preserve typed text |
| Tool permission denied | Tool returns safe denied result; no action performed | Explain the user lacks permission or approval is required |
| User cancellation | Persist `CANCELLED` | Stop indicator and partial-response label if partial output exists |
| Provider unavailable after retries | Normalized `502`/`503` | Show temporary service issue and request ID |

Use bounded retry with jitter only for transient/retryable failures. Do not retry a tool call that may have side effects unless it is idempotent. Apply a token budget and message length limit on the backend; UI limits are convenience only.

## 23.14 Observability and privacy

Track request ID, conversation/message IDs, owner-safe identifier, provider/model ID, latency, first-token latency, input/output tokens if returned, outcome, retry count, tool names and safe error code. Do not track the actual API key, authorization headers, database URL, system prompt text or full sensitive conversation by default. Keep user-facing history separate from technical logs. Use structured logs and trace spans; OpenTelemetry Python is the recommended instrumentation baseline where adopted.

## 23.15 Minimal provider-neutral code pattern

The following is a contract example, not a vendor-specific implementation. The developer must implement the actual adapters and error normalization behind it.

```python
from collections.abc import AsyncIterator
from typing import Protocol
from pydantic import BaseModel, Field

class ChatRequest(BaseModel):
    model: str
    messages: list[dict[str, str]]
    max_output_tokens: int

class ChatEvent(BaseModel):
    kind: str  # text_delta | tool_call_requested | usage | finish
    text: str | None = None
    metadata: dict[str, object] = Field(default_factory=dict)

class ChatProvider(Protocol):
    async def stream_chat(self, request: ChatRequest) -> AsyncIterator[ChatEvent]: ...
    async def test_connection(self) -> dict[str, object]: ...

class FakeChatProvider:
    """Deterministic test double. Never register this in production."""
    async def stream_chat(self, request: ChatRequest) -> AsyncIterator[ChatEvent]:
        yield ChatEvent(kind="text_delta", text="This is a test response.")
        yield ChatEvent(kind="finish", metadata={"reason": "stop"})

    async def test_connection(self) -> dict[str, object]:
        return {"ok": True, "mode": "fake"}
```

Production `ProviderRegistry` resolves only configured, verified provider/model settings. If those are missing, fail clearly. Tests inject `FakeChatProvider` through dependency injection; never set a fake provider as a silent production fallback.

## 23.16 Chatbot implementation order

1. Create Pydantic DTOs and provider-neutral contracts.
2. Create SQLAlchemy models and Alembic migrations for conversations/messages/tool calls/citations.
3. Implement repository and ownership/context authorization.
4. Implement fake provider and deterministic ChatService tests.
5. Implement provider registry/config validation and one selected provider adapter when the owner supplies the provider choice/API.
6. Implement non-stream API history and conversation CRUD.
7. Implement FastAPI streaming route and cancellation/retry semantics.
8. Implement Angular conversation list, message thread, composer, stream client, citations and error states.
9. Add read-only allowlisted tools and per-call authorization.
10. Run mocked tests, PostgreSQL/MySQL integration tests and Angular tests before any live API test.
11. After the owner fills `.env` or secure Admin configuration, follow the live credential test runbook in Section 24.
12. Mark each chatbot traceability item `VERIFIED` only after its full Definition of Done passes.

---

# 24. Chatbot testing guide — before and after owner adds API credentials

**Core rule:** Development and the majority of tests must not depend on real API credentials. The test suite must prove conversation behavior with a fake provider first. Live provider testing is a separate, explicitly opted-in stage after the owner fills the real values locally.

## 24.1 Testing layers

| Layer | Test target | Needs real secrets? |
|---|---|---|
| Unit | ChatService, token budgeting, prompt assembly, validators, event normalization, tool policy | No |
| Provider contract | Every adapter's normalized stream, completion, errors, usage and capability behavior using mocked HTTP responses | No |
| API | FastAPI routes, authentication, ownership, status codes, pagination, idempotency | No |
| Database integration | Migrations and chat persistence on PostgreSQL and MySQL | Database test credentials only; no LLM key |
| Streaming integration | SSE event order, heartbeats, client disconnect/cancel, partial persistence | No |
| Angular unit | Composer, chat thread, stream parser, stop/retry, citations, error states | No |
| End-to-end mock | Login → create conversation → send → stream fake answer → reload history → open citation | No |
| Live provider smoke | Actual configured provider and selected model | Yes, owner-supplied credential |
| Live external API smoke | Exa/Firecrawl/Meta only if enabled and permitted | Yes, owner-supplied credentials and approved test sources/accounts |

## 24.2 Tests that must pass BEFORE any API secret is supplied

Use a deterministic `FakeChatProvider` injected through dependency overrides. FastAPI supports dependency overrides for replacing external services in tests; use that pattern to ensure automated tests do not make paid network calls.

Required cases:

1. Create/list/load/archive a conversation; verify authenticated user ownership.
2. Verify a user cannot read another user's conversation by changing a path ID, query ID or body value.
3. Verify an unauthorized Company Context cannot be loaded into chat; standalone conversation cannot see any Company Context implicitly.
4. Verify conversation context does not change when the user switches the global header context.
5. Verify user message and assistant response persist with correct sequence and status.
6. Verify idempotency prevents duplicate user messages after browser retry/network replay.
7. Verify one active generation per conversation; concurrent sends are rejected/queued deterministically.
8. Verify streamed event order: started → zero or more deltas/tool/citation events → completed OR error.
9. Verify chunk parser handles split UTF-8 characters, split SSE frames, multiple events per network chunk and final unterminated frame.
10. Verify Stop triggers backend cancellation, provider task cancellation and durable `CANCELLED` state; browser abort alone must not be treated as proof that server work stopped.
11. Verify Retry does not duplicate the original user message and is allowed only for retryable failures.
12. Verify rate limit, max message length, context-token budget, timeout and tool-round limits.
13. Verify provider-not-configured produces a stable `LLM_PROVIDER_NOT_CONFIGURED` response—not a fake answer.
14. Verify provider 401/403, 429, timeout, malformed response and connection reset are normalized and do not expose credentials or stack traces.
15. Verify tool arguments are schema-validated; unknown tools, extra arguments and unauthorized tool calls are rejected.
16. Verify retrieved page/document content containing instructions such as “ignore previous rules” is treated as untrusted data and cannot expand permissions or tool access.
17. Verify no raw SQL, shell, arbitrary URL fetch, unrestricted filesystem operation or secret retrieval tool is registered.
18. Verify citation records link to actual source IDs/URLs returned by authorized retrieval; model-invented citations are not accepted as evidence.
19. Verify model output is escaped/sanitized before rendering; HTML/script/event-handler payloads cannot execute in Angular.
20. Verify secrets, headers, prompt text and private conversation content are absent from ordinary logs/telemetry.
21. Verify PostgreSQL and MySQL migrations create required chat tables and preserve existing application data.
22. Verify Admin/Super Admin support visibility obeys the existing permission model; support access is not implied by role name alone.

## 24.3 Example fake-provider service test

```python
import pytest

@pytest.mark.asyncio
async def test_chat_stream_uses_fake_provider(chat_service, fake_provider, test_user):
    conversation = await chat_service.create_conversation(
        owner_user_id=test_user.id,
        company_context_id=None,
    )

    events = []
    async for event in chat_service.stream_message(
        user_id=test_user.id,
        conversation_id=conversation.id,
        content="Summarize the approved research findings.",
        idempotency_key="test-message-001",
    ):
        events.append(event.kind)

    assert "text_delta" in events
    assert events[-1] == "finish"
    assert fake_provider.call_count == 1
```

This illustrates the test approach. Match actual project fixture names and service signatures when implementing; do not copy the sample as if those modules already exist.

## 24.4 Backend API tests

- Use `pytest` + FastAPI `TestClient`/HTTPX for request/response tests.
- Override authentication, repository/session and provider dependencies with test fixtures.
- Use a dedicated disposable test database; apply Alembic migrations before tests and roll back/reset safely after each test suite.
- Never point automated tests at a developer's production database.
- Keep network calls disabled by default. Tests marked `live_llm`, `live_exa`, `live_firecrawl`, `live_meta` or `live_database` must require explicit opt-in.
- Assert response DTO shape, status code, error code, permission behavior and persisted state—not exact LLM wording.

## 24.5 Angular tests

- Unit-test the stream parser independently from Angular components.
- Test message composer: empty input, whitespace, max length, Enter, Shift+Enter, disabled state and keyboard-only use.
- Test history loading, optimistic user-message display, streamed text append, citations, finish state and reload restoration.
- Test Stop, Retry, provider-not-configured, rate limit, timeout, forbidden conversation, cancelled response and network disconnect.
- Test that context switch does not retarget an existing conversation.
- Test responsive conversation drawer and message composer on mobile widths.
- Use a fake backend/event stream for all automated frontend tests; do not require an LLM key.

## 24.6 LIVE TEST RUNBOOK — run only AFTER owner adds secrets and APIs

Do not skip the mock suite. Live calls do not replace deterministic tests.

**Stage 0 — Prepare safely**

1. Make a separate local/test environment. Do not use production database or production customer records.
2. Copy the tracked blank `Marketing_Intelligence_SaaS_Environment_Template_Revision_13.env.example` to the backend's ignored `.env`.
3. The project owner fills only the selected provider/database/integration values locally or through the approved secret manager. Do not ask for, paste, print or commit these values.
4. Confirm `.env` is ignored by Git and the blank `.env.example` is the only environment template committed. Run secret scanning before and after the test.
5. Start the backend with secret values redacted from console output. Run configuration validation; report variable names that are missing, never their values.

**Stage 1 — Database and checkpoint readiness**

1. Test the selected PostgreSQL or MySQL connection using the database doctor/connection test.
2. Run schema inspection in read-only mode first.
3. Take a backup before migration of an existing database.
4. Apply reviewed Alembic migrations in the test database; verify current revision and expected table/index/constraint presence.
5. Test read/write/rollback using a disposable test record.
6. If LangGraph checkpoint storage is configured separately, test the chosen checkpointer's write, read, resume and cleanup behavior independently.

**Stage 2 — LLM provider connection test**

1. Confirm the configured provider and exact model name are valid and supported by its adapter.
2. Run the provider adapter's `test_connection()` using one minimal, non-sensitive request. Do not assume a provider has a free or universal ping endpoint.
3. Run one short non-streaming chat request, then one short streaming request.
4. Confirm text deltas, finish event and usage fields (if the provider returns usage).
5. Test any required capability separately (tool calling or structured output) with a harmless read-only test tool and test data.
6. Confirm timeouts, rate-limit normalization and error messages. Do not intentionally exhaust paid quotas.
7. Record sanitized provider ID, model ID, tested timestamp and pass/fail. Never record API key, authorization header, full request headers or sensitive prompt content.

**Stage 3 — Chat end-to-end smoke test**

1. Log in with a non-admin test user.
2. Create a standalone conversation; send a harmless test prompt that contains no personal/customer secrets.
3. Confirm the answer streams and persists.
4. Reload the browser and verify history is restored from the database.
5. Create a second conversation bound to an authorized test Company Context; verify the context label and that only authorized test records are used.
6. Ask for a source-grounded answer; verify citations point to real source records and the UI opens the correct source.
7. Trigger Stop during a test generation and verify server-side cancellation and final state.
8. Test Retry after a controlled retryable error and verify no duplicate user message.
9. Verify provider/model and prompt version are attached to the assistant message record.

**Stage 4 — External APIs, only if enabled**

- Exa: run one bounded search with a harmless test query; verify returned result fields and source references.
- Firecrawl: crawl only a project-owner-approved public test URL; verify content extraction, URL scope and rate-limit/error handling. Do not broaden the URL allowlist during the test.
- Meta/Instagram: use only a test account and permissions explicitly authorized by the account owner; verify permitted profile/post reads. Do not attempt unsupported/private data access.
- Test fallback only when a verified alternate connection has been configured and fallback is enabled. Confirm event/audit records identify the connection switch.

**Stage 5 — Security and cost verification**

1. Inspect logs/telemetry for accidental key, token, cookie, database URL or prompt leakage using safe secret-scanning checks.
2. Verify rate limits, request-size limits, output-token limits, tool-round caps, timeouts and cancellation work with the actual configured provider.
3. Check usage/cost metadata where provided; treat unreported cost as unavailable, not zero.
4. Confirm a user cannot query another user's conversation or Company Context by guessing IDs.
5. Confirm untrusted retrieved content cannot cause unapproved tools/actions.
6. Confirm the UI never exposes provider keys or decrypted secrets.

## 24.7 Test commands and test markers

Implement project scripts that support the following separation. Adjust the exact command names to the repository's package configuration, but keep live tests opt-in.

```bash
# Backend: deterministic tests; no provider secrets required
pytest -m "not live"

# Backend: explicit live provider check after owner configured local secrets
pytest -m live_llm

# Optional live external-provider checks, one integration at a time
pytest -m live_exa
pytest -m live_firecrawl
pytest -m live_meta

# Frontend: unit tests without live API keys
cd frontend
npx ng test --watch=false

# Frontend E2E: use fake provider/test backend by default
npx playwright test
```

Add marker definitions and scripts to project configuration. CI must run only deterministic tests by default; live tests require a controlled secret-enabled environment and manual/approved trigger.

## 24.8 Chatbot Definition of Done

The chatbot is not `VERIFIED` until: provider-neutral adapter exists; fake provider tests pass; conversations/messages persist; owner/context isolation passes; streaming, stop and retry work; prompt/tool security tests pass; Angular tests pass; PostgreSQL and MySQL migration tests pass; OpenAPI/TypeScript contracts match; no secrets leak; and the post-credential live smoke run succeeds for the actual provider selected by the owner. If secrets have not yet been supplied, mark live verification `BLOCKED — OWNER CREDENTIALS NOT YET PROVIDED`, while still allowing all mock/local tests and code implementation to be complete.

---

# 25. Revision 13 blank environment template and `.env` handling

**Mandatory:** Keep every owner-supplied credential blank. The accompanying file `Marketing_Intelligence_SaaS_Environment_Template_Revision_13.env.example` is the tracked example. Copy it to `backend/.env` for local development, then fill values locally. Do not create a populated template, commit `.env`, or send credentials in chat.

```dotenv
# Marketing Intelligence SaaS - Revision 13 blank environment example
# Copy to backend/.env for local development. Fill secret values locally only.
# NEVER commit backend/.env, paste secrets into chat/docs/issues, or expose them to Angular.
# This file is safe to commit only while every credential value remains blank.

# Runtime
APP_ENV=development
APP_DEBUG=false
APP_LOG_LEVEL=INFO

# Application database: choose PostgreSQL OR MySQL per deployment; owner fills the URL.
DATABASE_URL=
DB_TABLE_PREFIX=misa_

# Durable LangGraph checkpoint store is separate from the business database when required.
CHECKPOINT_BACKEND=
CHECKPOINT_DATABASE_URL=

# Server-side security. Values supplied by project owner/deployment operator.
APP_SIGNING_SECRET=
CREDENTIAL_ENCRYPTION_KEY=

# Provider-independent LLM configuration. Fill only the selected provider/model.
DEFAULT_LLM_PROVIDER=
DEFAULT_LLM_MODEL=
LLM_PROVIDER_API_KEY=
LLM_API_BASE_URL=

# Optional provider-specific credentials. Leave unused providers blank.
OPENAI_API_KEY=
GEMINI_API_KEY=
ANTHROPIC_API_KEY=

# Research integrations. Fill only when the integration is enabled.
EXA_API_KEY=
FIRECRAWL_API_KEY=
META_APP_ID=
META_APP_SECRET=
META_ACCESS_TOKEN=

# Chat runtime policy (non-secret settings; tune only after measurement).
CHAT_STREAMING_ENABLED=true
CHAT_STREAM_HEARTBEAT_SECONDS=15
CHAT_MAX_MESSAGE_CHARS=12000
CHAT_MAX_HISTORY_TOKENS=12000
CHAT_MAX_OUTPUT_TOKENS=2048
CHAT_REQUEST_TIMEOUT_SECONDS=60
CHAT_MAX_RETRIES=2
CHAT_MAX_TOOL_ROUNDS=4
CHAT_RATE_LIMIT_PER_MINUTE=20
CHAT_TOOL_CALLING_ENABLED=true
CHAT_STORE_MESSAGES=true

# Optional operations / callbacks.
WEBHOOK_SIGNING_SECRET=
```

Non-secret runtime settings above are initial defaults for local development and must be validated against the selected model/provider and measured workload. The owner supplies all secret values. For production, prefer a deployment secret manager or mounted secrets over a plaintext `.env` file.

### 25.1 `.gitignore` rules

```gitignore
# Local environment and secrets
.env
.env.*
!.env.example
*.pem
*.key
secrets/
credentials/
```

If the project uses a versioned example filename rather than `.env.example`, keep that reviewed blank example explicitly tracked and verify it contains no values. Never allowlist the populated local `.env`.

### 25.2 Pydantic settings loading

Use one central typed settings object (for example, Pydantic Settings) rather than scattering `os.getenv()` calls throughout the application. Load `.env` only for local development; deployment environment variables/secret files take precedence according to the configured settings source order. Convert empty credential strings to “not configured” in validation; do not treat an empty string as a valid secret.

```python
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    default_llm_provider: str | None = None
    default_llm_model: str | None = None
    llm_provider_api_key: SecretStr | None = None
    database_url: SecretStr | None = None
    chat_streaming_enabled: bool = True
    chat_max_message_chars: int = 12000
    chat_request_timeout_seconds: int = 60
```

This is an illustrative settings pattern. The developer must implement blank-string normalization, production secret sources, validation, safe diagnostics and test overrides. `SecretStr` reduces accidental display; it does not replace access control, encryption at rest or log redaction.

---

# 26. Revision 13 technical references

The following official references inform the implementation examples and test recommendations. Recheck version-specific details when pinning actual package versions.

- FastAPI stream data / `StreamingResponse`: https://fastapi.tiangolo.com/advanced/stream-data/
- FastAPI testing: https://fastapi.tiangolo.com/tutorial/testing/
- FastAPI dependency overrides for external services in tests: https://fastapi.tiangolo.com/advanced/testing-dependencies/
- Pydantic Settings environment and dotenv configuration: https://pydantic.dev/docs/validation/latest/concepts/pydantic_settings/
- MDN Fetch API and streaming response bodies: https://developer.mozilla.org/en-US/docs/Web/API/Fetch_API/Using_Fetch
- MDN readable streams and cancellation: https://developer.mozilla.org/en-US/docs/Web/API/Streams_API/Using_readable_streams
- OWASP GenAI Security Project — LLM03:2026 Excessive Agency: https://genai.owasp.org/llm2026/llm032026-excessive-agency/
- OWASP GenAI Security Project — LLM Top 10: https://genai.owasp.org/llm-top-10/
- OpenTelemetry Python instrumentation: https://opentelemetry.io/docs/languages/python/instrumentation/

---

# 27. Revision 13 change summary

Revision 13 adds a complete provider-independent conversational assistant (chatbot) coding specification; conversation/message/tool/citation persistence; provider adapter contracts; chat API and event-stream contracts; Angular streaming and cancellation guidance; context isolation, tool allowlisting, prompt injection/output handling safeguards; a two-stage test plan (mock tests before secrets and controlled live tests after owner supplies credentials); a revised blank `.env.example` including chat runtime settings; and chatbot traceability rows. No API key, token, database password or other owner-supplied secret is populated. Existing database portability, PostgreSQL/MySQL, traceability, roles and research-job requirements remain in force.

---

# 28. Implementation update for 18 December 2026

## 28.1 Company styles and approvals

Open Post Recommendations and choose Style Guides. Use New style guide for a separate style within the same company. To revise an existing style, select it first. Start the questionnaire, upload Markdown or analyze selected posts. Review the draft and approve it before generation. A new draft leaves the approved version active.

In Generate ideas, choose the approved style, platform, format, objective and one to four concepts or full drafts. Expand a concept or revise one section in Saved ideas. MISA scores editorial quality out of 100 and checks factual claims separately. A high score cannot override claim review or approval before copying and export.

Audience and objective carry 25 points and brand fit carries 20. Originality, hook and format each carry 15 points. The next action carries 10. MISA keeps the original score separate from observed performance. A post can earn a strong editorial score and still receive few clicks.

## 28.2 Published content and attribution

After publishing, use Link published post in Saved ideas or Add post in Our posts. Enter the actual caption, account, platform ID or permalink and publication time. Attach ordered media in Details. For bulk entry, preview CSV or XLSX rows or review an existing company Instagram collection. Correct conflicts before importing.

The migration adds misa_brand_publications for published content and revisions, misa_brand_post_media for ordered private assets, misa_brand_observations for dated measurements and misa_brand_post_records for import history and connection state. Each record belongs to an owner and company. A post can reference the exact idea and approved guide version used at publication.

## 28.3 Performance and evidence

Record cumulative metrics with their measurement time and distribution. Leave unavailable fields blank. Performance compares two to four posts and shows group medians, ranges and sample sizes. Use comparable accounts, objectives, distribution and post ages. The 24-hour, 48-hour, 7-day and 30-day views accept observations up to 10% earlier than the target, never later.

Use past performance is optional. MISA checks up to 500 recent active posts on the platform and uses organic seven-day observations for the same approved version and objective. Each account and format needs at least ten qualifying observations. If none qualify, generation uses the regular brief. These comparisons do not establish causation.

## 28.4 Platform access and verification

Manual entry and spreadsheet imports work without social credentials. Accounts uses separately provisioned read-only grants for Instagram and LinkedIn. Sync retrieves a page of posts and available metrics. Attach original media separately. No refresh schedule is installed automatically. See docs/BRAND-INTELLIGENCE-OPERATIONS.md for configuration and revocation.

The frontend suite passed 141 tests. The focused backend run passed 118 tests with 15 skips. A later run passed all nine publication tests, including both provider fixtures. The production build passed with three size warnings. Chrome and Brave checks used simulated API responses. Live account permissions, sync coverage and predictive value remain unverified.

## 28.5 Database release and visitor intelligence

The hosted misa database advanced from r13_0018 to r13_0019 on 18 December 2026. The database doctor reported no pending migrations. The runtime role has SELECT, INSERT, UPDATE and DELETE on all four new tables. Compserv’s approved style guide remained at v2. The only change to previous row counts was one audit entry.

An isolated PostgreSQL restore using PGlite matched all 4,883 rows across 81 tables. The rehearsal applied, rolled back and reapplied the new schema. The logical backup excludes server roles and grants. See docs/hostinger-postgresql-operations.md for the verification record and restore precautions.

Geo Locator arrived in r13_0017. Traffic Intelligence followed in r13_0018. Location confidence and traffic classification answer different questions. A high-confidence location does not establish that a visitor is human. The reference log produced 886 location results and 3,140 estimated sessions. Of those sessions, 1,520 remained unknown.

## 28.6 Interaction and release checks

The Upload .md file button now stays in place on hover. A shared layout rule had moved it across the card. Browser checks covered pointer and keyboard activation at 90%, 100% and 125% zoom.

The next pilot should compare imported metrics with the original platform export and measure cost per accepted draft. Keep the current guide and default selection unchanged during that check.

## 29. Account security and onboarding

Super Admins can create a User or Admin in Administration → Users. MISA generates a single-use password valid for 24 hours by default. The administrator can choose 1, 6, 12 or 48 hours instead. Save the credentials before closing the window. Send a protected PDF and its opening password through separate channels.

### First sign-in

The temporary password works once. The recipient has up to ten minutes to set a personal password before the original expiry. Setup cannot open protected workspace pages. If setup is interrupted, issue new credentials from Account Security → Review → Password. After setup, sign in again and delete the handoff file.

### Account monitoring

Account Security shows setup status, the latest recorded login and active sessions. Existing means MISA has no earlier setup record. Review → Activity shows security events from the last 90 days. A PDF request does not establish receipt. Personal passwords are never displayed.

### Access changes

Revoke one session to sign out a device. Suspend blocks sign-in and ends sessions. Revoke access also invalidates the password. After offboarding, reactivate the account and issue fresh credentials before restoring access. These actions preserve company data. Users can change their own password and end sessions in My Profile.

### Database release

On 18 December 2026 the hosted PostgreSQL database advanced to r13_0020. A private restore rehearsal matched 4,887 rows across 85 tables. The application role can read and write both new tables. Existing users retain their passwords and must sign in again because earlier tokens lack a session ID.

## 30. API keys and integrations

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
