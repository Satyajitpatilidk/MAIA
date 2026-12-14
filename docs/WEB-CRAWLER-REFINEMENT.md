# Website Intelligence Explorer

Implementation plan, 13 December 2026

## Start with one page

Open Web Crawler in Company Contexts or the Competitor Directory. Review the saved website and approve a landing page. A product URL can be the starting page or the user can choose its homepage. Preserve the original URL.

## Explore in rounds

Read headings and links across the page, including navigation and footer links. Show same-site candidates in a tree and a filterable table. Selecting a link does not fetch it. Approve up to ten URLs per batch, then repeat through depth four. Limit collection to 100 distinct pages per website workspace.

## Keep evidence and history

Keep page versions, titles, source URLs, timestamps, content hashes, parent links and batch outcomes in local SQLite. Deduplicate links, retain successful results after partial failures and allow explicit refresh or retry. Reopen the workspace to resume.

## Control access

Use Hostinger PostgreSQL for identity, permissions, competitor context and URL approvals. Check ownership and approval before fetching. Reject private addresses, unrelated hosts and unsupported targets. The local store belongs to one backend installation. No automatic expiry has been chosen.

## Review findings

Gemini can rank links using the research goal and analyze selected pages. Keep quoted evidence separate from interpretation. Review suggested profile values before saving. Preserve manual entries. Collection must work without Gemini.

## Verify and extend

Test approval, relative links, duplicates, redirects, access isolation, partial failures, restart recovery and evidence. Check directory navigation, selection and build output. See the implementation notes below for monitoring and PDF limits.

## Review findings in the competitor profile

Analyze selected excerpts with Gemini. Review a quote before saving it. MISA checks that it appears in the stored excerpt, preserves existing profile fields and rejects duplicate offerings. Products and services appear alongside pricing in Products & Services. Audience, customer proof and marketing quotes appear in Marketing Insights. Social references appear in Social Media. Check the original page for context before treating a quote as a company fact.

## Monitor individual pages

Open a collected page and choose daily, weekly or every 30 days. Save the schedule to opt in. Choose Off to stop. The API checks for due work every minute while running and checks permissions before fetching. Overdue work runs on a later check. Provider charges may apply. Review the version history for up to ten added and ten removed lines. A content hash change may reflect formatting or navigation.

## Read PDF brochures

Select an approved same-site PDF link ending in .pdf. The direct HTTP reader accepts PDFs up to 5 MB and extracts text from the first 50 pages, up to 200,000 characters. Scanned pages without a text layer require OCR outside this workflow. The extracted text is available for the same analysis and evidence review as web pages.

## Verification on 13 December 2026

The backend suite passed 215 tests with 18 skipped. All 63 frontend tests passed. The production build passed with an existing stylesheet warning. Live checks used two previously approved URLs. Epicor yielded 212 same-site links and 25 headings. Winsoft yielded 14 links and 12 headings. Counts can change. Tests used simulated child pages, scheduled refreshes and profile writes. No live monitoring was enabled during testing.

In Brave, a signed-in Epicor run saved one approved page with 25 headings, left 206 links uncollected and showed zero failures. Monitoring stayed off.

## Company and competitor analysis

14 December 2026. In Company Contexts, open Web Crawler to review your own public website. In the Competitor Directory, open the competitor crawler. Each record has separate approvals, page versions, monitoring and findings, even when the domain is the same.

## Choose pages and analyze

Rank links with Gemini (P1), then approve the pages you need. In Collected data, select pages and set a goal. Gemini extracts facts (P2) together with either internal business analysis (P3) or independent competitor analysis (P4). Private profile descriptions stay out of the request. Reusing saved excerpts requires no new crawl.

## Review the evidence

AI insights shows quotes, source URLs and interpretations. Accept as evidence keeps a quote for comparisons without editing the profile. Reject excludes it. Save writes supported quotes to empty fields or creates a named offering. Other own-company evidence remains local. The Reader remains available separately.

## Find gaps and compare

Research gaps counts 13 fields with accepted evidence from current content. A missing field means more evidence is needed. P5 suggests links from up to 100 uncollected pages. In your company workspace, Compare (P6) uses up to 20 accepted quotes per company for up to five competitors. Check both sources before acting on a recommendation.

## Check updates

Monitoring refreshes approved pages. In Collected data, select changed pages and choose Interpret changes (P7). This sends sampled line differences to Gemini on demand. Older quotes stop counting toward coverage when the page content changes.

## Verification and limits

218 backend tests passed and 18 were skipped. All 65 frontend tests passed. The production build completed with the existing stylesheet warning. Automated tests used simulated pages. Analysis history and reviews remain in local SQLite. No database migration was applied.

Brave showed seven previously approved Compserv URLs, the comparison list and the existing Epicor history. Live Gemini tests used fictional company data for both analysis modes.

## Post Recommendations

Open a Company Context and select Post Recommendations. Choose LinkedIn or Instagram and write a goal. For example, ask for a useful explanation of a recurring problem your customers face.

## Review the material

Expand the source groups to check what Gemini will receive. Choose up to 80 excerpts and include at least one about your own company. Company details, offerings, audience records, raw page excerpts and social analyses start unchecked. Review them before including them.

## Available evidence

The brief can include company website checks, collected pages, accepted website quotes, linked competitor evidence, current comparisons, accepted research including Instagram, and completed LinkedIn analyses where storage is available. Temporary LinkedIn results are held on the backend for seven days and may be unavailable after expiry or on a different backend installation. Unrelated competitors and simulated research findings are excluded.

## How the selection works

Excerpts are limited to 1,200 characters. The selector includes up to ten recent Explorer pages per company, 30 recent LinkedIn results and 60 recent accepted research findings. A missing group means no eligible material was available. The tool does not crawl a new page or upload screenshots.

## Draft and review

Generate requests up to three ideas from Gemini using prompt P8. Each draft includes an audience, hook, caption, call to action, visual direction, rationale, metric and source references. Open the references and check the claims. A matching reference alone cannot prove that a claim is accurate.

## Use a draft

Copy post copies the hook, caption and call to action. Nothing is posted automatically. The latest 20 draft sets remain in local SQLite for this owner, company and website. A source that changes or disappears is marked unavailable. Regenerate drafts against the latest material before reuse.
