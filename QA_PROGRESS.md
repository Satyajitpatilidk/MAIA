# MISA QA progress tracker

22 December 2026. Release verification remains open. All 230 outstanding scenarios from the 1,288-case inventory have evidence. For 161 scenarios, including 80 buttons, the record establishes only that someone interacted with the control.

## What the browser tests established

| Evidence | Cases | What the test covered |
| --- | ---: | --- |
| Interaction only | 161 | The action was recorded. Its full effect still needs verification. |
| Scoped assertion | 42 | The test verified a specific state or request. |
| Admin check | 12 | Local admin actions and expected errors. |
| Simulated admin | 5 | Provider behaviour with external access blocked. |
| Disabled or read-only | 5 | Two buttons and three fields prevented changes. |
| Mock assertion | 2 | One reply reached a mock endpoint. Copied text matched the sample. |
| Fixed and retested | 1 | UI-0414 created one chat per double-click after the fix. |
| Not applicable | 2 | UI-0343 and UI-0344 use shared pagination for both authorized roles. |

Of 131 button cases, the browser clicked 127. X Paused and Search Google were disabled. The two standalone pagination buttons were absent.

## Chat regression fixed

Before the fix, a double-click sent two requests and created two conversations. The handler now ignores repeat submissions while a request is pending. Start a chat, New conversation and + New each created one conversation on retest.

The empty chat screen recovered after a network failure. Refreshing before the request reached the server left the conversation count unchanged.

[Code changes](outputs/misa-qa-20261221/round5/changes.diff) / [Failing test](outputs/misa-qa-20261221/round5/red.log) / [Before fix](outputs/misa-qa-20261221/round5/edge.jsonl) / [After fix](outputs/misa-qa-20261221/round5/chatisolated.jsonl)

## Remaining verification

Start with the InteractionOnly worksheet. For each case, compare the observed result with the expected outcome and attach the trace or screenshot before closing it.

| Feature group | Cases | Buttons and other controls to verify |
| --- | ---: | --- |
| Research | 46 | Agents, research jobs, Instagram, Reddit and post analysis |
| Post recommendations | 39 | Style guides, the post library and drafts |
| Competitors | 32 | Directory, profiles, discovery, LinkedIn and website analysis |
| Opportunity Intelligence | 28 | Lead search, watchlists, campaigns and outreach |
| Geo Locator | 9 | Location and traffic analysis |
| Other screens | 7 | Chat, reports and list filters |

## How to close a case

Use dummy records. For each change, check the saved value after reload, confirm that cancellation leaves it unchanged and verify access as Super Admin, Admin and User. Repeat high-risk actions after revoking permission.

Check blank and invalid inputs, double-clicks, network loss, timeouts, concurrent edits and refresh during submission. An invalid session returned to login. Natural session expiry remains untested.

## Regression results and limits

653 automated tests passed. The frontend passed 156. The backend retry passed 490 after a Windows crash. Seven additional MySQL cases passed in isolation. The 29 migration passes include 22 repeats. The temporary server shut down and cleanup finished after a log file lock.

Not tested. Eight SQL Server and three PostgreSQL cases require disposable databases. Live OAuth, paid providers and publishing were excluded. Use isolated test credentials for any future provider checks.

[Workbook](outputs/misa-qa-20261221/MISA-QA-Continuation.xlsx) / [230 case records](outputs/misa-qa-20261221/round5/230.csv) / [Commands](outputs/misa-qa-20261221/round5/commands.txt) / [Screenshots](outputs/misa-qa-20261221/round5/index.html) / [Evidence ZIP](outputs/misa-qa-20261221/MISA-QA-Continuation.zip)

[Frontend log](outputs/misa-qa-20261221/round5/green.log) / [Backend log](outputs/misa-qa-20261221/round5/backend2.log) / [MySQL log](outputs/misa-qa-20261221/round5/mysql.log) / [Evidence checks](outputs/misa-qa-20261221/round5/verify.log)
