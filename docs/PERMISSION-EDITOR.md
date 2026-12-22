# Super Admin permission editor

Open **Administration > Permissions** as a Super Admin. The [route inventory and action catalogue](ROLE-ROUTE-INVENTORY.md) covers 304 OpenAPI operations and lists each setting with its eligible scope, required parent and impact. Regenerate it from backend with `python -m tests.test_role_inventory` after changing routes or permissions.

## What the controls do

1. Choose **Admin** or **User**. Leave **Role defaults** selected to change the role, or select an account to set individual exceptions.
2. Open Company Context and find Offering. Set Offering Edit to Allow and Offering Delete to Deny. Offering List controls the list endpoint. Revision access and data used by other modules have their own controls. Restore can replace related records, so review that permission when restricting deletion.
3. Review the target, affected accounts and resulting additions or removals. The preview evaluates active accounts for role changes and the selected account for personal changes. It includes inherited action changes. Existing personal exceptions can reduce the affected count.
4. Supply a reason and confirm. The API can require recent authentication. A conflict on any submitted value cancels the batch. Refresh before retrying.

Allow and Deny set explicit overrides. Inherit clears them. Individual settings take precedence over role settings where eligible. Role defaults use the currently configured rollout stage. Allow except critical skips critical actions and can explicitly deny a blocked critical child to avoid activating it through a new parent grant. Always review effective grants, particularly when accounts have personal exceptions. Bulk controls exclude individually delegated administration and are hidden during filtering.

**Compare roles** shows differences in effective role settings before personal exceptions. **Risk monitor** shows active accounts, exceptions, high and critical grants, and combinations that warrant review. **History** groups new editor changes and supports restoration. **Temporary access** retains the separate approval workflow for scoped, time-limited reads.

## Scope and risk

| Scope | Configurable settings |
|---|---:|
| User role and individual User | 204 |
| Admin role | 207 |
| Individual Admin including ten delegation-only settings | 217 |

There are 217 distinct actions. The impact ratings cover 6 low, 86 medium, 112 high and 13 critical actions. These are manually assigned estimates of consequences, not probabilities. The editor flags combinations involving external publishing, credentials, suspensions, data export, revision restoration and paid processing. A warning alone does not prevent a grant.

The risk monitor shows recent successful authorization checks for the 137 additional workflow gates. These observations are held in memory on each API process, limited to the most recent 25,000 account/action pairs and cleared on restart. The check can precede a failed operation. Missing observations do not prove inactivity. The persistent audit history of permission changes is separate.

## Inheritance and enforcement

The original 15 Company Context write settings retain their Manage fallback. A personal setting for the exact action takes priority. A personal Manage denial blocks inherited detailed writes. A personal Manage allowance respects an explicit role denial for the specific action. Otherwise the detailed role setting applies, falling back to Manage.

The additional actions in `backend/app/modules/identity/operations.py` require their parent and inherit it until explicitly restricted. A granted child remains blocked when its prerequisite is denied. Ownership, account status, provider availability, applicable cross-module checks and approval requirements still apply. Read permission on a list controls that operation. It does not redact historical snapshots, reports or previously exported data. Review related permissions together.

The workspace refreshes capabilities on login and window focus. Open workspaces can retain already loaded content. The API checks new requests independently. The editor preserves the existing rollout configuration. Deploy the updated API and workers together before serving the new UI. No new database tables are required.

## Audit and restoration

The Super Admin preview API is `POST /api/v1/admin/policy/preview`. The existing `PUT /api/v1/admin/policy` accepts one edit or a changes array for one target. Each edit includes its expected previous override. New changes write per-action events and a batch summary in the same transaction. The editor reads `GET /api/v1/admin/policy/history` and submits inverse edits through the normal policy workflow. Restoration creates a new audit entry. Older events lacking a verified target role are read-only. Restoring permission settings cannot undo actions performed while access was granted.

## Verification

Run the backend test suite and the Angular tests. The route inventory test verifies mapping coverage. The editor tests check parent dependencies, stale batches, individual exceptions, direct API denials, preview and restoration. The production browser fixture in `frontend/role-acceptance.cjs` uses disposable accounts, isolated SQLite storage and intercepted HTTP requests. It covers a Company Context subgroup change and reversal, risk monitoring, keyboard and mobile behavior, revocation and role changes.

