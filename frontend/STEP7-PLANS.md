# Step 7 screen plans for approval

> **Status (30 December 2026): Implemented (historical plan).**
> All three Step 7 screens below have been implemented — Administration (`1674557f`), Research Center (`8ae103a6`, plus refresh/retry fixes `7f0d15f3`, `25b4999c`, `7e82cddf`, `ae81a2dc`) and Opportunity Intelligence (`7656735a`). The proposal-only wording below is retained as history. For current status and open items, see [docs/PROGRESS.md](../docs/PROGRESS.md).

Design proposals only. Implement one approved screen at a time in the order below. Keep URLs and deep links, permission checks, validation, request payloads, retry rules, sidebar order and task order unchanged. Reuse existing tokens, cards, request states and misaDialog. No additional libraries.

## 1. Administration

In features/admin/admin-center.component, show the current role beside the title and keep status feedback adjacent to the active section. Present the permitted subset of Users, Account Security, Security Activity, Permissions, Monitoring, Audit, API Keys, Providers, Integrations and Agents in its existing order. Use a wrapping desktop navigation and the existing labelled picker at narrow widths. Switch between them before labels clip.

For Users, keep the toolbar above the existing table. Align identity, role and status for comparison. On phone cards put identity first, then labelled values and the full current action set in order. In Permissions, keep the target account visible above the existing groups and actions. Use text and icon cues alongside colour. Keep personal security visually distinct from workspace settings. Preserve existing credential reveal and acknowledgement boundaries in security, keys and policy components.

- Benefit - admins can verify which account and scope an action affects before committing it.
- Cost - wrapping tabs and labelled cards take more vertical space.
- Risks - duplicated controls can expose restricted actions or lose pending changes. Render from the same allowed data and handlers, with one active navigation control in the tab order. Test limited personal access, permission changes, denied routes, cancelled section selection, failed reauthentication and the issued-credentials Back/Forward path. Never put secrets in previews.
- Approval preview - compare Users and Permissions at 320 and 1440 px with a long account name and a restricted role.

## 2. Research Center

In features/research/research.component, keep the existing brief and job views and their order. Give the objective and scope clear group labels. Keep template selection and the existing launch controls with the brief. Use a compact filter row and aligned job status, date and action columns. Stack labelled job cards and controls on phones. Preserve the selected job and filter context when resizing.

For /research/:id keep workflow, timeline, summary and structured findings in reading order. Give long evidence links safe wrapping. On wide screens position finding detail beside its list where space allows. On phones place it after the list with a visible selected item and focus return. Use existing loading and error states. Never replay a launch as a read retry.

- Benefit - separates editing a brief from monitoring a run and tracing a finding to evidence.
- Cost - more scrolling on mobile and less width for long titles when detail is open.
- Risks - polling can move focus or overwrite the brief. Keep stable row identities, announce only meaningful status transitions and test delayed responses, empty findings, pagination, direct job links, failed reads and Cancel on company or scope changes.
- Approval preview - compare an unsaved brief, a running job and a completed job with a long finding.

## 3. Opportunity Intelligence

In features/opportunity-intelligence/opportunities.component, keep Discover, Manage, Engage and Measure and each group's allowed items in current order. Make the active group and view explicit. Keep platform, source and time filters near their results. Show selection count beside existing bulk controls. Keep Explore Leads, Source Watchlist, Query Studio, Lead Inbox, Saved Leads, Automation, Outreach, Market Intelligence and Analytics available under the same conditions.

For the inbox use a two-column list and review area on desktop. Show lead identity and score before notes and replies. At smaller widths stack the same controls, wrap handles and links, and keep review actions adjacent to their editor. Distinguish saving notes from approving or sending outreach with precise labels and spacing. Keep campaign, queue and history actions intact.

- Benefit - reviewers can retain lead and selection context while editing.
- Cost - the split view reduces row width and the stacked view increases travel between list and detail.
- Risks - a stale selection could apply an edit to another lead. Keep one live editor per record. Test same-lead sorting, changed filters, multiple dirty editors, restored dropdowns, failed saves and double clicks. Stub all outreach and automation requests.
- Approval preview - compare a filtered inbox with a long lead, two unsaved editors and an empty queue.

## Review gate for each screen

Check Super Admin, Admin and User with isolated fixtures at 320, 390, 768 and 1440 px in all six styles and System with both OS preferences. Verify contrast, keyboard order, visible focus, zoom, labelled cards, long values, permission denial, loading, empty results, offline retry and no unintended horizontal page scroll. Compare every existing action and payload against the pre-change screen. Exercise sidebar, command palette, browser history, sign out, expiry and refresh warnings. Capture before/after screenshots and run the full tests.

Keep screen CSS local and reuse shared rules. Measure a normal Linux production build after each screen. Investigate the 650 kB warning and stop before crossing the 700 kB limit. The Windows workaround validates compilation only. No design implementation until the corresponding plan is approved.
