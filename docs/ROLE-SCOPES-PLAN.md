# Role scopes and access control

Local implementation and rollout checklist, 19 December 2026. Baseline revision r13_0021.

## Implementation handoff

The local working tree is on `ver-2` at base commit `a2445061` with uncommitted changes. The expected schema is `r13_0021`. No new migration is needed for role scopes. Live verification used the existing Super Admin, Admin and User sessions on localhost and read-only PostgreSQL queries. No hosted writes, new sign-ins or deployment were performed by the verifier. The live release revision remains pending.

### Acceptance evidence

| Phase | Local result | Remaining release check |
|---|---|---|
| 1. Inventory | The [route inventory](ROLE-ROUTE-INVENTORY.md) covers 302 OpenAPI operations, the hidden OAuth callback, framework documentation, Angular navigation and worker boundaries. SA can review per-account changes under Administration > Permissions. | Live inventory and stage comparison verified. Recheck if policy changes before rollout. |
| 2. Enforcement | Tests cover unauthorized API calls, invalid overrides, protected actions, login, recovery and role changes. | Recheck SA access in the deployed environment. |
| 3. Ownership | Four disposable accounts saw their own companies. Cross-owner IDs were denied. Separate checks cover document and guide downloads, competitor search, report exports, queued work and revocation during chat. | Check the deployed API and workers use the same stage. |
| 4. Delegation | Tests cover stale policies, record scope, expiry, overlapping grants, simultaneous approval and revocation, credentials, PDF delivery and role changes. Simultaneous writes used separate connections to a disposable SQLite file. | Confirm PostgreSQL locking behavior in a disposable database. |
| 5. Navigation | Chromium signed in through the Angular form as a fixture SA, Admin test2, User test1 and a second User. Checks covered direct links, refresh, focus after Escape, 390-pixel layout, permission removal, role change from another session and expired-session cleanup. | Verified all three live roles in separate Brave tabs on localhost. Repeat after deployment. |
| 6. Audit and support | Operational audit is filtered on the server. Account creation, initial issuance, reset and PDF delivery have distinct permissions. Personal usage is owner-filtered. Instagram availability uses cached health and exposes no diagnostics. | Check current service health in the deployed environment. |
| 7. Release | Rollout gates and rollback were exercised locally. | Hosted deployment, live smoke testing and release revision are pending. |

The 19 December 2026 baseline passed 485 backend tests and 147 Angular tests with 18 backend skips. A separate MySQL 8.0.46 run passed all eight selected cases, including seven previously skipped integration checks and one previously passing URL guard. Eleven backend checks remain pending, three for PostgreSQL and eight for SQL Server. The focused role and route suite passed all 11 tests locally. The production build succeeded with size warnings for the initial bundle, app stylesheet and research stylesheet. Chromium passed four isolated logins, ownership and navigation checks, create-only onboarding, keyboard focus, narrow layout, permission revocation, role change and session expiry. The isolated browser test used no listening ports. The later live pass used the already running frontend and API.

### Live Super Admin verification

On 19 December 2026 the existing Brave session on localhost showed the Super Admin directory, permissions, rollout preview, monitoring, audit and API keys screens. The directory showed active test1 (User) and test2 (Admin) accounts with established passwords and zero active sessions at inspection. Monitoring reported database availability and zero executing workers. Instagram service health was unknown, and the key screen showed an unverified Instagram connection. No provider tests or key operations were submitted.

The restricted runtime connection confirmed PostgreSQL revision r13_0021 in a read-only repeatable-read transaction. There were no role overrides, individual overrides or support grants. The protected-stage preview showed 21 prospective Admin additions across company contexts, competitors, opportunities and research writing. No removals and no changes for User or Super Admin were shown. This was a preview only. No policy was activated.

### Navigation recovery, 20 December 2026

In Brave a temporary database error left Administration hidden even though the profile showed Super Admin. Workspace navigation, company list and preference reads now retry once after 750 ms on HTTP 503. A login change discards old results and cancels retries. No writes are replayed. The live Super Admin directory loaded on recheck. PostgreSQL reported revision r13_0021 and only Super Admin sessions. The underlying cause of the intermittent database error remains unconfirmed.

All 149 Angular tests passed. The production build succeeded with three size warnings. Four disposable browser accounts passed the role suite again, including session expiry, role changes, ownership, navigation and create-only onboarding. The later live session checks are recorded below.

### Temporary password verification, 20 December 2026

Brave showed the User profile with personal usage and sessions and no Administration menu. The Admin directory showed only test1 and offered Users, Monitoring and Audit. Super Admin could review both accounts. The live audit confirmed that test1 and test2 completed setup and signed in. The old directory continued to show Reset required and zero sessions until manually refreshed. No live passwords were changed by the verifier.

The directory now refreshes on focus or returning to a visible tab. While the current page includes pending credentials, it also checks every 30 seconds while visible. Creation, confirmation and credential delivery forms are excluded from background refresh. Pending means a temporary password has been issued and awaits first use. Setup started means the password has been consumed. Established means the personal password has been saved. Reset required indicates the account needs another issuance. If the issuer needs to reconfirm identity during PDF delivery, only the download is retried within its original delivery window.

Verification passed 25 backend identity and role tests, 150 Angular tests, and the production build with three size warnings. The isolated Chromium suite reproduced the stale status before the fix and passed afterward. It covered generation, PDF download, initial sign-in, personal password setup, status refresh, reset, invalidation of the prior session and replacement sign-in.

### Database follow-up

The MySQL tests ran on a fresh loopback instance with temporary data. The fixtures now persist account rows before company records, use an independent SA to issue support grants and check rejection at an exactly representable UTC expiry. The invalid-role test verifies MySQL error 3819 and the named constraint. MySQL is an integration test target only *(superseded 30 December 2026: MySQL is not supported; PostgreSQL is primary and SQL Server is legacy)*.

The simultaneous grant test now uses the migrated PostgreSQL runtime fixture when both PostgreSQL test URLs are configured. The existing PostgreSQL CI job supplies these URLs and runs the backend suite. Locally, Windows Device Guard blocked the PostgreSQL executable. No policy settings were changed. The available SQL Server login is a sysadmin and the dedicated test database already exists. The suite requires a restricted test login and disposable targets. No SQL Server data was changed.

### Operator checklist

1. Start all API and worker processes with `ROLE_ROLLOUT=protected` and an empty `ROLE_DELEGATED_ACTIONS`. This is the default. Existing explicit business overrides remain in effect. Platform restrictions, audit filtering and ownership checks apply at every stage.
2. As SA open Administration > Permissions > Rollout preview. The protected `GET /api/v1/admin/access-grants` response includes the current capability snapshot and differences between protected and fully enabled policy for active accounts. Review existing saved grants and individual overrides. SA platform administration is summarized separately. The preview compares policy stages using current tables. It does not reconstruct historical sessions.
3. After approval, set `ROLE_ROLLOUT=business` and restart API and workers. Admins inherit User company, competitor, opportunity and research-write defaults. Verify two independent User workspaces, profile access and SA recovery before continuing.
4. Set `ROLE_ROLLOUT=delegation` and enable one capability at a time in the comma-separated `ROLE_DELEGATED_ACTIONS`. Each support action still requires an individual allow. Start with a reviewed capability such as `admin.users:create`. The separate actions are `admin.users:issue`, `admin.users:reset`, `admin.users:pdf`, `admin.users:suspend`, `admin.users:reactivate`, `admin.users:revoke_sessions`, `admin.security:read`, `admin.security:activity` and `admin.monitoring:stop`. The test fixture enables all gates. Use explicit names in deployment.
5. Enable `owner:read` only after reviewing legacy grants. An independent active SA must issue a grant to a different recipient. Select one owner, read scope, reason and expiry. A record UUID limits access to that record. Leaving it blank covers the owner's category. The API stores the canonical UUID after an @ in the existing JSON scope. Record grants do not permit browsing a whole category. The default lifetime is one hour and the maximum is 24 hours. Indefinite and self-approved grants are ignored.
6. Stop on any unexpected permission, exposed record or lockout. Return to `protected`, clear the action list and restart all processes. Revoke affected grants and remove unintended overrides in Administration before re-enabling. Stage changes preserve audit evidence and stored overrides. They do not undo deliberate account changes.

### Reproducing the checks

Run `python -m pytest -q -rs tests` and `python -m tests.test_role_inventory` from backend using the project environment. Inspect any changes to the generated route inventory. Run `npm test -- --watch=false` and `npm run build` from frontend. Run `node frontend/role-acceptance.cjs` from the repository root with playwright-core available, `CHROMIUM` pointing to the browser executable and `PYTHON` pointing to the backend interpreter. The bridge uses FastAPI TestClient, an in-memory database and intercepted browser requests. It opens no listening port.

Recorded token counts include only measured usage. Unreported counts are unavailable. Instagram health can be unknown when the last check is absent or stale. The acceptance run did not call live providers.

## Policy decisions

Super Admin (SA) owns platform settings and account policy. Admin (A) supervises operations and can receive individual support duties. User (U) works in an authorized workspace. All three can use business features on their own records. A platform role alone never grants access to another person's private content.

The read-only deployment inventory on 19 December found zero role overrides, individual overrides or cross-account grants. Repeat the inventory immediately before release. Existing accounts, sessions, company ownership and API key selections must survive rollout. Do not seed grants or change existing account roles.

### Default access and delegation

“Delegated” means off until SA grants that specific action. “Scoped” requires a separate, current grant for the owner, resource and action. “Own” includes resources the account legitimately owns, subject to feature permissions.

| Capability | SA | A | U |
|---|---|---|---|
| Profile, password, personal sessions, login activity, usage and notifications | Own | Own | Own |
| Companies, competitors, crawling, opportunities and campaigns | Own | Own | Own |
| Chat, research, evidence, files, reports and exports | Own | Own | Own |
| Style guides, approvals, published posts and recommendation generation | Own | Own | Own |
| Geo Locator, traffic logs, verified locations, exports and history | Own | Own | Own |
| Account directory and password setup status | Read | Basic User records only | No |
| Create a User, issue temporary credentials, download new PDF | Yes | Delegated separately | No |
| Suspend, reactivate or revoke sessions for a User | Yes | Delegated separately | No |
| Manage Admin accounts and credentials | Yes | No | No |
| Change User and Admin roles, policies and grants | Yes | No | No |
| Create or promote to SA through ordinary administration | No | No | No |
| View another account's security history and session details | Yes | Delegated for Users only | No |
| Aggregate service health, queue, storage and usage | Yes | Read | Own usage and service availability only |
| Operational audit | Read | Redacted read | No |
| Credential, permission and privileged security audits | Read | No | No |
| Inspect another owner's private data on supported routes | Scoped | Scoped for Users only | No |
| Stop another owner's stuck job without reading content | Yes, audited | Delegated for Users only | No |
| Keys, credential source, provider tests, renewal, monitoring and rollback | Yes | No | No |
| Global models, prompts, scores, agents, quotas and Geo rules | Yes | No | No |
| Database schema and migration status | Read | Availability only | No |
| Recover stored plaintext passwords or keys, execute SQL or erase audit logs | No | No | No |

This matrix governs access to features. Missing product features such as budget editors require separate implementation. No permission should advertise an operation that does not exist.

### Policy rules

1. Authenticate and check the live session, account status and password setup state. Keep personal password setup and logout reachable.
2. Reject unknown feature/action pairs. Enforce protected capabilities, permitted target roles, self-management restrictions and last-active-SA safety before considering overrides. Deny U access to all Administration APIs even with a malformed saved allow.
3. For ordinary feature actions retain individual override, role override, then default precedence. An explicit individual denial wins over a role allow. Distinguish inherit from deny. Require an individual allow for delegated account actions. Reject unsupported writes at both role and account permission endpoints.
4. Check ownership separately. A grant cannot enable a disabled feature, override a protected role boundary, or imply download, edit or export rights. Default cross-owner support to read-only. Keep unsupported routes owner-only.
5. Reconfirm identity using the current ten-minute session mechanism before sensitive changes. Recheck authority at commit and when queued jobs start or publish results. Return 401 for ended sessions, 403 for forbidden actions, 404 for inaccessible private objects and 409 for stale edits.
6. Record changes with actor, target, action, old and new policy values, reason, time and outcome. Never log secret values, raw uploaded content, bearer tokens or private message text.

## Seven implementation phases

### 1. Establish the route and data inventory

Map FastAPI routes, Angular navigation, file links, workers and export paths to feature, action, owner, target role and sensitivity. Include aliases such as password reset and credential regeneration. Compare defaults in `backend/app/api/v1/deps.py` against the live permission tables and a snapshot of effective permissions.

**Exit check** — Every route has a documented policy or a narrowly explained public purpose. Generate an access-change preview per role, especially A gaining company, competitor, opportunity and research-write actions.

### 2. Centralize enforcement

Build a server-owned permission catalog and evaluator around `deps.py` and `modules/identity/access.py`. Preserve the explicit SA checks in `api/v1/keys.py`. Apply the same hard boundaries to legacy provider, integration, database, agent and permission endpoints. Keep OAuth callback state single-use, tied to an active initiating SA session. Expose the signed-in account's effective capabilities without other users' policies.

**Exit check** — Direct requests and crafted overrides cannot expose SA functions to A or U. Unknown actions fail closed. Existing personal security and login flows still work.

### 3. Align business access and ownership

Extract shared business defaults, then add A's operational reads. Audit nested resources, counts, search, reports, file downloads and background jobs. Filter by authorized owners before pagination or aggregation. Validate parent and child ownership together. Treat global Instagram authorization as shared input while keeping research outputs private.

**Exit check** — Two Users, one Admin and one SA can each complete their own workflows. Switching IDs, company context or export format exposes no other owner's content. A revoked grant prevents further reads and queued output delivery.

### 4. Introduce safe delegation

Reuse role permissions, account overrides and access grants. Add SA screens for effective access, inherited values, change previews and revocation. Require an owner, bounded scopes, reason and UTC expiry for support grants. Proposed default is one hour with a 24-hour maximum. Reject indefinite new grants. Review any legacy indefinite grants before enforcement. Require independent approval for SA access to private content, or keep it unavailable where no second authorized approver exists.

Use an additive migration only for missing persistence such as grant reasons, resource identifiers or concurrency control. Verify backup and isolated restore before hosted changes. Lock sensitive account transitions, reject self-promotion and preserve at least one active SA. Invalidate affected sessions after role or status changes. Re-evaluate ordinary permission changes on the next request.

**Exit check** — Concurrent approvals, expiry, cancellation, stale edits and revocations are tested. A cannot delegate further or target A or SA. Credential regeneration and PDF issuance remain SA-only until separate delegation tests pass.

### 5. Deliver role-specific navigation

Update `frontend/src/app/app.routes.ts`, the application shell, Administration and personal security screens. SA sees all supported management tabs. A sees the basic directory, monitoring, operational audit and individually granted controls. U receives My Account without Administration. Guard deep links, clear stale account data after revocation and recheck permissions on navigation.

Show who will be affected before saving. Use labeled controls, visible keyboard focus, Escape to cancel, focus restoration, accessible status text and mobile layouts. Never send privileged data to a client merely to hide it.

**Exit check** — Test desktop and narrow layouts, keyboard-only operation, refresh, bookmarked routes, expired sessions and role changes in a second tab.

### 6. Separate audits and support actions

In `api/v1/admin.py`, classify events before filtering, counting, pagination, detail lookup or export. Allowlist operational fields for A. Keep unclassified and privileged events SA-only. Apply target restrictions to `accounts.py` and `account_security.py`. Show basic setup status separately from device history. Limit delegated downloads to a newly issued credential, its authorized issuer and the existing delivery window.

For an expired Instagram token, SA receives diagnostics and recovery controls, A sees service availability, and U sees a feature-level message. Preserve all unrelated workflows.

**Exit check** — A cannot recover protected details via audit IDs, filters, notifications, error bodies or alternate endpoints. A granted only session revocation cannot reset passwords or download a PDF.

### 7. Verify and release

Run parameterized API tests for role, target, ownership, grant state and session freshness. Extend identity, account security, admin, key management, Instagram and business regression suites. Run Angular tests and production build. Use disposable fixtures for destructive scenarios. With authorized accounts, verify SA, Admin `test2` and User `test1` in separate browser sessions, plus a second isolated User for ownership checks.

Release protected endpoint and audit fixes first. Compare the new policy against existing outcomes before broadening A business access. Enable delegated actions last, one action at a time. Stop on any unauthorized read, unexpected privilege gain or account lockout. Disable new delegation, revoke affected grants and restore prior business defaults while retaining protected endpoint checks and audit evidence.

**Exit check** — No unexplained access differences, no cross-owner disclosure and no regression in SA key management, login, personal security or onboarding. Record actual test counts, exceptions and deployment revision in the handoff.

## Reference

The [OWASP Authorization Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html) supports least privilege, denial by default and authorization on each request. Delegation limits and approval choices above are proposed MISA policy.
