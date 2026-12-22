# Permission management browser walkthrough

21 December 2026, approximately 11:49–11:51 IST · Local MISA workspace

**Result** — The observed role boundaries matched the protected rollout. The isolated save and restoration test passed. The current User defaults warrant review before wider rollout.

## Live checks in the three signed-in Brave tabs

I navigated the running Angular application at `http://localhost:4200` through the browser's Windows accessibility controls. These checks used the existing signed-in sessions. I did not save any live permission, change an account, launch a job or create a company. I returned the tabs to Permissions, Reports and Research respectively, with the Super Admin tab selected.

| Check | Observed result | Outcome |
|---|---|---|
| Super Admin editor | Permissions, Compare roles, Risk monitor, History and Temporary access opened. | Passed |
| User defaults | 202 of 204 actions allowed. All 46 Company Context actions allowed. Opportunities had 28 of 30. | Review scope |
| Company Context expansion | Offering List, Add, Edit and Delete displayed as allowed with scores 4, 5, 6 and 8 out of 10. List displayed its Read prerequisite. | Passed |
| Compare roles | 103 actions allowed for User and denied for Admin. Admin alone had Users Read, Monitoring Read and Audit Read. | Matches protected rollout |
| Risk monitor | Two active accounts, both with critical grants and flagged combinations. Neither had personal overrides. | Passed |
| History | No recorded permission changes were displayed. | Empty state verified |
| Temporary access | Protected stage, support grants paused, no active grants. | Matches configuration |
| Admin | Administration offered Users, Monitoring and Audit. No Permissions or API Keys option. Company Contexts, Competitor Discovery, Competitor Directory, Opportunity Intelligence and Post Recommendations were absent from the sidebar. | Passed |
| User | Profile confirmed USER. No Administration link. Company Contexts opened and Add company was enabled. | Passed |

## Access decisions to review

| Effective permission rated critical | Admin | User |
|---|---|---|
| Delete a brand guide | Allowed | Allowed |
| Reverse a post import | Allowed | Allowed |
| Connect a social account under Brand Profiles | Allowed | Allowed |
| Restore a Company Context revision | Denied | Allowed |
| Delete a competitor profile | Denied | Allowed |
| Delete a campaign | Denied | Allowed |
| **Critical count** | **3** | **6** |
| **High count** | **57** | **105** |

The counts describe configured access. Ownership and workflow checks still apply. No critical action was executed. The protected stage limits Admin business access independently of User defaults. The 103 differences do not establish an authorization bypass.

1. Confirm whether ordinary Users need the six critical capabilities above. Restrict unnecessary actions individually. Review Company Context Restore alongside deletion rights because restoring a revision can replace related records.
2. Check whether Admins need business access before changing the rollout stage. Review the rollout preview first.
3. The User editor also flagged combined export and download access, editing plus restoring company information, and starting, retrying and resuming research. Verify these against job responsibilities and provider budgets.

## Isolated browser test with disposable accounts

I used headless Chrome with the local production frontend build and the project's in-memory FastAPI browser fixture. The fixture grants business access under its test rollout. These results cover the edit workflow independently of the live protected stage.

| Step | Observed result |
|---|---|
| Select a single User and search for Offering Delete | Matching action appeared and bulk controls were hidden. |
| Click Deny, inspect the preview and cancel | Preview showed one affected account out of one. Confirm was disabled without a reason. Cancel retained Allowed. |
| Add a disposable product as the User | Product was saved and Remove was enabled. |
| Save an individual denial as Super Admin | Row changed to Denied. After a focus event, Remove was disabled in the open User workspace. |
| Check independent actions | Add remained enabled. Editing and saving a new product name succeeded. Remove remained disabled. |
| Open History and restore the previous value | The reason appeared in History, restoration preview showed one affected account, and Remove was enabled again after focus. |

No product was deleted. This walkthrough did not test live writes, destructive actions, provider calls, or direct API enforcement for every permission. The observations apply to the local instance and disposable fixture only.
