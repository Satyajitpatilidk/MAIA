# MISA QA progress tracker

25 December 2026. Release verification remains open. We rechecked 161 scenarios, including 80 buttons, and retained 69 earlier results. This covers the 230 outstanding cases from the 1,288-case inventory.

## What the 161 browser checks established

| Evidence | Cases | What the test covered |
| --- | ---: | --- |
| UI state | 54 | Checked selected values, filters, validation or results. |
| External link | 33 | Checked the URL and return path with network access blocked. |
| Saved state | 24 | Read the result through the local API or after a reload. |
| Failure handling | 15 | Verified the error path. Success remains open. |
| Panel toggle | 13 | Checked opening, closing and reopening a section. |
| Internal route | 8 | Checked the destination screen and route. |
| Queued request | 8 | Verified submission. Worker completion remains open. |
| Mock response | 6 | Checked the result with a simulated dependency. |

Across all 131 button cases, the browser clicked 127. X Paused and Search Google were disabled. Both authorized views used shared pagination in place of two standalone buttons.

## Chat regression fixed

Before the fix, a double-click sent two requests and created two conversations. The handler now ignores repeat submissions while a request is pending. Start a chat, New conversation and + New each created one conversation on retest.

The empty chat screen recovered after a network failure. Refreshing before the request reached the server left the conversation count unchanged.

[Code changes](outputs/misa-qa-20261221/round5/changes.diff) / [Failing test](outputs/misa-qa-20261221/round5/red.log) / [Before fix](outputs/misa-qa-20261221/round5/edge.jsonl) / [After fix](outputs/misa-qa-20261221/round5/chatisolated.jsonl)

## Coverage and remaining work

Use ManualTests for all 1,288 controls. Record your result, evidence and bug ID in columns I–K. Retest lists 29 priorities from the 161 checks below. Chromium used isolated data and some preset screen states.

| Feature group | Cases | Controls checked |
| --- | ---: | --- |
| Research | 46 | Agents, research jobs, Instagram, Reddit and post analysis |
| Post recommendations | 39 | Style guides, the post library and drafts |
| Competitors | 32 | Directory, profiles, discovery, LinkedIn and website analysis |
| Opportunity Intelligence | 28 | Lead search, watchlists, campaigns and outreach |
| Geo Locator | 9 | Location and traffic analysis |
| Other screens | 7 | Chat, reports and list filters |

## Permissions and session expiry

Super Admin revoked and restored chat access. A User received 403 while blocked and created one chat after restoration. An Admin policy change returned 403. A stale update returned 409.

Forcing one session to expire in the test database returned that browser to login. Three other sessions stayed signed in. Natural expiry over time was not tested.

## Regression results and limits

656 distinct automated tests passed. The frontend passed 156 and the backend passed 490 in the base run. MySQL added seven unique passes and PostgreSQL added three.

Not tested. Windows Application Control blocked the SQL Server driver for eight cases. Success remains open for 15 failure checks and completion for eight queued actions. Six checks used simulations. Live OAuth, paid APIs and publishing were excluded. Evidence links require the local QA folder.

[Workbook](outputs/misa-qa-20261221/MISA-QA-Continuation.xlsx) / [230 case records](outputs/misa-qa-20261221/round6/230.csv) / [Commands](outputs/misa-qa-20261221/round6/commands.txt) / [Screenshots](outputs/misa-qa-20261221/round6/index.html) / [Evidence ZIP](outputs/misa-qa-20261221/MISA-QA-Round6.zip)

[Frontend log](outputs/misa-qa-20261221/round6/frontend.log) / [Backend log](outputs/misa-qa-20261221/round6/backend.log) / [MySQL log](outputs/misa-qa-20261221/round6/mysql.log) / [Evidence checks](outputs/misa-qa-20261221/round6/verify.log)
