# MISA project audit and issue register
14 December 2026     /     Stage 1     /     Development workspace

## Release decision
Keep the current build in supervised use. LinkedIn screenshot analysis uses temporary backend-local storage while Hostinger remains at revision r13_0012. Results and screenshots expire after seven days; durable PostgreSQL storage still requires a verified backup and restore, migration r13_0013, and transfer verification. Website research and post drafting can operate independently of that table. Keep human review before using generated claims.

## What changed
Four targeted fixes address missing screenshot bytes, an unavailable history table, delayed monitor recovery and database connection errors. A temporary SQLite and private-file storage path now allows LinkedIn analysis without changing Hostinger. It keeps seven days of results and screenshots on this backend only. The project still depends on the local API, SSH tunnel and local evidence files.

## Verification results
* The preceding audit run passed 226 backend tests and skipped 18. The frontend run passed 69 tests and the production build passed with the existing app.scss warning, 628 bytes over budget. These counts predate the temporary LinkedIn storage change; a full verification run after that change is not recorded here.
* Hostinger returned database misa, PostgreSQL 14.25 and revision r13_0012 in a read-only transaction. The LinkedIn table was the only mapped table missing. Table presence does not confirm column or index compatibility. No migration was applied.
* Brave checks covered navigation and visible states. No external generation, new crawl, live screenshot analysis, production export or publishing was performed in this audit.

## Reading the register
Verified means the stated check passed. Partial means a dependency or live path remains unverified. Blocked means the current environment prevents the operation. P0 items gate the affected release. P1 items affect reliability or research quality. P2 items improve usability and coverage.

## Module review, areas 1 to 9
## 01   Company Contexts / Verified in tests
Four backend tests cover profile changes, ownership, documents, approved web sources and restoration. The separate Reader still depends on explicitly labeled text. See MISA-008.

## 02   Growth Profile / Partial
Twenty-eight growth tests passed. Post inputs can include brand voice, audiences and permitted proof. A customer statement may also arrive through an ordinary excerpt. See MISA-006.

## 03   AI Chat / Partial
Brave opened conversations. Eight backend tests covered streaming, replay, cancellation and privacy. The provider resolver selected Gemini despite the development default. No live message was sent.

## 04   Research Center / Verified in tests
The jobs page opened. Four findings tests and 19 orchestration tests cover the research workflow jointly with agents. No live job was started.

## 05   Research Agents / Partial
Reader, Crawler and Discover appeared in Brave. The Reader uses labeled extraction. The Crawler has a separate fetch path from Explorer. See MISA-008.

## 06   Reports and Analysis / Partial
The report list opened. One integration scenario covers creation, export, preview, download and ownership. Retest representative documents on the deployment host before release.

## 07   Files and Downloads / Partial
The file list opened. Tests exercise private access and delivery. Files reside on local storage, so a database-only restore cannot recover every artifact. See MISA-007.

## 08   Competitor Discovery / Partial
The sessions page opened and five discovery tests passed. Exa is configured. Current quota, external response quality and live classification remain unverified.

## 09   Competitor Directory / Verified in scope
The directory opened and four directory tests passed. Check future discovery results for page titles incorrectly used as company names. See MISA-012.

## Module review, areas 10 to 18
## 10   Website Intelligence / Partial
Fourteen Explorer tests passed, including recursive approval, monitoring and post recommendations. Retry timing was corrected. Monitoring still needs a running API. See MISA-003.

## 11   Instagram / Partial
Twenty-eight integration tests passed, including scoped collection and comparison rules. Credentials and current account eligibility were not validated against Meta in this run.

## 12   LinkedIn / Temporary storage active, migration pending
The prior audit verified the unavailable-table message and screenshot order. Temporary SQLite and private-file storage now supports analysis on this backend, with seven-day retention. A live screenshot-to-result run has not been verified. Permanent Hostinger storage still requires migration r13_0013. See MISA-001 and MISA-002.

## 13   Post Recommendations / Partial
Tests cover selection, invalid references, growth permissions, copy formatting and stale drafts. Prior live tests used a single public source. Mixed-source editorial quality remains unverified.

## 14   Administration / Verified in scope
The user management page opened. Shared admin tests cover permissions, audits and configuration. No role, account or credential was changed.

## 15   Notifications / Verified in tests
Backend tests cover private listing, filters and read state. Frontend tests cover notification display. No live notification was marked as read.

## 16   Authentication and permissions / Verified in tests
Seven identity tests passed, including session expiration, termination and role checks. This review does not certify access controls beyond tested scenarios.

## 17   Database, storage and workers / Partial
After SSH reconnection, two API checks and a fresh read-only PostgreSQL query passed. See MISA-004. PostgreSQL holds application records, SQLite holds Explorer history and files remain local. Research uses background tasks in this development configuration.

## 18   External providers / Partial
Twenty-one adapter tests passed. Gemini, Firecrawl and Exa settings were present. Configuration checks do not establish external service availability or billing capacity.

## Stabilization register
## MISA-001   LinkedIn storage / P0 / Temporary mode active, migration pending
Hostinger lacks misa_competitor_linkedin_analyses. The backend now uses local SQLite for analysis records and private local files for screenshots, expiring both after seven days. PostgreSQL continues to verify the signed-in owner and approved competitor. Local records belong to one backend installation and are not transferred automatically.
Before switching to permanent storage, verify backup and restoration, rehearse r13_0013 on an isolated database, transfer and verify still-needed records and image references, then change LINKEDIN_STORAGE to database. The current shell lacks pg_dump and pg_restore on PATH and has no restore-test URL. No migration ran.

## MISA-002   Screenshot bytes / P0 / Fixed in tests
The form split a blob preview URL as though it were a data URL. A two-file test reproduced two undefined payloads. The form now reads the original files, preserves order and handles read errors. The regression test verified both encoded values.

## MISA-003   Monitor recovery / P1 / Fixed in tests
A temporary error advanced a weekly schedule by seven days. The monitor now calculates the next check after collection. Temporary failures get up to three delayed retries after 15 minutes, one hour and four hours. The normal interval resumes after success or exhaustion.
The simulated weekly check recovered after its first retry. Revocation still stopped collection. Retries may consume provider credits for previously enabled schedules. No live schedule was activated.

## MISA-004   Database errors / P1 / Mitigated
Unhandled SQLAlchemy operational and pool timeout errors now return a readable HTTP 503. An isolated test confirmed that the frontend origin can read the error and query details stay out of the response. New connections and pool waits default to eight seconds. Explicit connection overrides take priority. With the tunnel down, the local health check returned 503 in 8.2 seconds. In-flight queries can still take longer.
Next, interrupt and restore an isolated connection during draft generation. Confirm the brief survives and duplicate submissions cannot trigger a second paid call.

## MISA-005   Database test coverage / P1 / Open
Three PostgreSQL tests and 15 migration cases were skipped. Supply disposable test targets for supported database engines. Record migration, rollback and restore outcomes independently of the live database.

## Remaining work in priority order
## MISA-006   Claims and proof / P0 / Open
Require claim-level passages and current customer permission. Reject a discount used as a productivity result. Revoke a proof record in a second session and verify the draft cannot be copied on stale approval.

## MISA-007   Recovery and continuity / P1 / Open
Inventory PostgreSQL, SQLite and private files together. Restore them on an isolated host, reconcile counts and hashes, and check owner separation. Preserve history across URL edits without transferring approvals.

## MISA-008   Shared evidence / P1 / Open
Unify source references across Reader, Explorer and agents. Reuse current approved evidence where permitted. Verify the same version is available to all authorized consumers without an extra fetch.

## MISA-009   Source selection / P1 / Open
Post inputs clip excerpts to 1,200 characters and sample ten recent pages per company. Rank relevant passages against the brief. Test a key detail on an older page beyond character 1,200. Private material must stay unchecked until explicitly selected.

## MISA-010   Draft continuity / P1 / Open
Test recovery from a saved response after an interrupted screen update. Include previous topics in similarity checks. Prove a reworded draft is flagged and a deliberate series remains possible.

## MISA-011   Quality measurement / P2 / Open
Separate the 13-field coverage measure from freshness and depth. Track editorial acceptance and observed outcomes. A single quote must not imply complete product coverage.

## MISA-012   Directory naming and layout / P2 / Open
The live directory includes long page titles as names. Review the organization name and retain the original title as evidence. Verify row actions remain accessible on narrow screens. Address the stylesheet budget separately.

## Next milestone
Begin with MISA-006 and the recovery rehearsal. Then build shared retrieval and test a combined brief against a single-source baseline. Compare claim accuracy, topic variety, duplicate rate and editing effort.

## Evidence and related work

- [session.py](../backend/app/db/session.py)
- [test_database_config.py](../backend/tests/test_database_config.py)
- [WEBSITE-AND-POST-QUALITY-BACKLOG.md](WEBSITE-AND-POST-QUALITY-BACKLOG.md)
- [hostinger-postgresql-operations.md](hostinger-postgresql-operations.md)
- [WEB-CRAWLER-REFINEMENT.md](WEB-CRAWLER-REFINEMENT.md)
- [linkedin.py](../backend/app/api/v1/linkedin.py)
- [linkedin-analysis.component.ts](../frontend/src/app/features/competitors/linkedin-analysis.component.ts)
- [explorer.py](../backend/app/modules/competitors/explorer.py)
- [explorer.py](../backend/app/api/v1/explorer.py)
- [main.py](../backend/app/main.py)
- [test_cors.py](../backend/tests/test_cors.py)
- [test_website_explorer.py](../backend/tests/test_website_explorer.py)
- [test_linkedin_analysis.py](../backend/tests/test_linkedin_analysis.py)
- [linkedin-analysis.component.spec.ts](../frontend/src/app/features/competitors/linkedin-analysis.component.spec.ts)
