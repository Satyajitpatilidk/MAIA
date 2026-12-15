# MISA research and post quality backlog

Reviewed 14 December 2026. This is a scoped review of Company Contexts, Website Intelligence, research agents, Post Recommendations and local operations. Items below are open unless marked otherwise.

## Baseline

The Compserv screen showed 32 selectable inputs. The live generation test used one public website check. The two figures measure different things. The test verified generation and saved drafts, not the quality of a combined company and competitor brief.

## Stage 2 progress on 14 December 2026

The tables below retain the original findings. This section records the current implementation and its limits.

- **Evidence and claims.** [Shared evidence](../backend/app/modules/companies/evidence.py) reads the current company profile, growth, offerings, approved website evidence, competitor material, comparisons, available LinkedIn analyses and accepted research including Instagram. It reads from existing stores. The PostgreSQL and local Explorer stores still require separate backups.
- **Approved page reuse.** The Research Agent crawler can reuse an Explorer version after the current owner, company or competitor and URL approval checks. The copy must be collected after approval, at most 24 hours old and match its stored hash. Version and collection time accompany reused evidence. Use Explorer refresh to collect a newer version. Monitoring still depends on a running API. An error in one workspace no longer stops the rest of the schedule scan.
- **Passage selection.** The catalog considers up to 50 current approved Explorer pages per company and the first 24,000 characters of each page. Each deeper group is capped at 160 excerpts. Deeper passages are opt-in. Suggest sources ranks up to eight distinct excerpts by goal words and leaves selections unchanged.
- **Draft checks, P8 v5.** New drafts use a separate Gemini review of the hook, caption and call to action. Every sentence gets one verdict. A sentence with multiple claims takes its weakest verdict. The review uses only the draft's cited company sources. Rival and audience material cannot substantiate claims. The API checks the cited passage and enforces the exact approved proof rules for detected customer and outcome statements. Verified means supported by supplied material. It does not establish external truth.
- **Corrections.** Partial and unsupported sentences can receive one replacement. The API runs the local rules again and asks Gemini to review the revised draft in full. A missing or duplicate verdict blocks the batch. Unresolved drafts are discarded. A normal run uses two Gemini requests, or three if corrections reach revalidation. A provider error never bypasses review.
- **Human review.** Approve and copy records owner approval and rechecks current sources. Nothing is published. Older drafts retain the original copy controls and are labeled as lacking Gemini review. Generate new drafts to use verification. Internal titles, visual directions and rationales are outside the checked copy.
- **Verification example.** A live Gemini check on a synthetic draft rejected a fabricated 93% productivity increase. A replacement workflow question passed a second review. The API rejected copying before approval and accepted copying after approval. No real customer data was used.
- **Originality and feedback.** The API filters similar captions and hooks against the latest 20 stored runs for the same platform within that history. Similarity is lexical. The checklist gives 20 points each for a current company source, evidence checks, distinctness, hook length and a focused call to action. Useful, revise and dismiss record editorial feedback. The score does not measure expected engagement or train Gemini.
- **Recovery.** Generation reserves a request ID before contacting Gemini. The same browser tab stores the ID and checks for the saved run after reload. Recovery never submits another generation on its own. A failed or interrupted run may still require a new brief. Copy and feedback operate on the saved draft and its owner.
- **Directory.** Discovery retains original titles in evidence and prefers brand segments matching the website. Table and card display names can shorten old page titles without overwriting records.
- **Verification.** 237 backend and 71 frontend tests passed. 18 database integration cases were skipped in the final suite. The production build passed with the existing 628-byte stylesheet warning. One Gemini request with synthetic company data returned two drafts. Copy verification and feedback succeeded in isolated storage. In Brave, refreshing Compserv Consultancy increased the available excerpts from 32 to 54. The existing website check stayed selected. Both deeper company excerpts and all 20 deeper competitor excerpts stayed unchecked. Three saved drafts displayed checklists and feedback controls. No live account content was submitted for generation or rated.
- **Database limits.** The native Hostinger dump passed an archive listing check. No isolated restore was performed. The live database remains at r13_0012, with [temporary LinkedIn history](hostinger-postgresql-operations.md#temporary-linkedin-storage-14-december-2026) active locally for seven days. MySQL and SQL Server work is paused. Earlier disposable MySQL checks exposed migration issues and the compatibility edits have no final passing live result.

## First release

| Priority | Finding and impact | Proposed fix | Acceptance test |
|---|---|---|---|
| P0 | Source IDs establish that a source was selected. A citation does not establish that it supports the claim. A matching percentage can refer to another metric. | Tie factual statements to exact source passages, subject, units and dates. Flag unsupported claims for revision. | A quote about a 20% discount cannot support a claim of 20% productivity improvement. A competitor's result cannot become our result. |
| P0 | Growth proof permissions are checked when listing proof, but a testimonial may also occur in a website or research excerpt. The copy control uses the last loaded list. | Require a current permitted proof record for named customer claims. Recheck before copying and fail gracefully when offline. Keep crawl approval separate from reuse and publication permissions. | Revoke permission in a second session. The old draft is flagged before copying, even if the website still quotes the testimonial. |
| P0 | The local API lost database access when the SSH tunnel stopped. Older requests surfaced raw HTTP errors. | Show database availability, preserve the brief, check saved runs after reconnecting and deduplicate generation requests by request ID. | Interrupt the connection before and after saving a draft. Recovery preserves selection and makes at most one chargeable generation for a single submitted request. |
| P1 | Selection defaults and recency can leave relevant content out. Excerpts are clipped to the first 1,200 characters. | Add an objective and audience based suggested brief. Rank passages, remove duplicates, explain inclusions and leave private inputs unchecked until selected. | Place relevant product details after character 1,200 and on an older page. The supporting passage is discoverable without a new crawl. Private text stays out of the provider request until selected. |
| P1 | Draft generation does not compare new ideas with saved runs. | Compare themes, audience, formats and hooks with previous drafts. Allow deliberate reuse for a series. | Rewording an existing draft raises a similarity warning. A new buyer problem passes. |
| P1 | A busy screen persisted during one development hot reload even though the API saved the result. Cause unconfirmed. | Reproduce on a clean production build, show pending and saved states and offer recovery without a second generation. | Navigate away and back during generation. A completed run appears once without resubmission. |

## Platform follow-up

| Priority | Finding and impact | Proposed fix | Acceptance test |
|---|---|---|---|
| P1 | Website checks, Explorer and the Research Agent crawler have separate paths. The Company Reader still uses labeled-field extraction. | Share a source and page-version index. Show which analysis method ran. Reuse authorized, fresh copies and allow explicit refresh. | The same approved URL across workflows resolves to the same current evidence when permissions allow. No duplicate provider call for reuse. |
| P1 | Explorer sessions and post history depend on local storage and a key containing the website URL. LinkedIn results require an unavailable table in the tested environment. | Test backup and restore for both stores. Verify migration prerequisites for LinkedIn separately. Plan a reversible transfer keyed by owner, record ID and website version. | Restore on a clean instance, reconcile counts and hashes, and verify owner isolation. Website edits preserve access to prior history without transferring approvals. |
| P1 | The monitor still runs inside the API process. [Stage 1](MISA-STAGE-1-AUDIT.md) fixed premature schedule advancement and added bounded retries. | Verify recovery across API restarts with simulated pages. | A weekly job resumes after a transient failure and stops on revoked approval. |
| P2 | Coverage counts fields with accepted current quotes equally. One quote can cover an entire product category. | Show field coverage separately from freshness, buyer coverage and review quality. | One reviewed product quote counts as one supported field, with no implication that the product catalog is complete. |
| P2 | Draft history lacks editorial decisions and observed post results. | Add edit, approve, reject and published states plus optional outcome tracking. | Measure approval rate, edit rate and actual results by platform and goal. Never present predicted engagement as observed performance. |

## Evidence locations

- [Recommendation inputs and validation](../backend/app/modules/companies/post_recommendations.py)
- [API, schedules and saved runs](../backend/app/api/v1/explorer.py)
- [Coverage and review rules](../backend/app/modules/companies/intelligence.py)
- [Recommendation UI](../frontend/src/app/features/competitors/post-recommendations.component.ts)
- [Research agents](../backend/app/modules/research/agents.py)
- [Hostinger operations](hostinger-postgresql-operations.md)
