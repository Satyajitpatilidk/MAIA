# Reddit discussion previews in Explore Leads

## Goal and workflow

A company user can compare multiple discussions before opening Reddit. Keep X paused and retain the existing direct browser search as a separate action. Search previews are temporary. Saved Leads holds only the chosen discussion links.

1. Select a company, then choose an offering-based query, an enabled Query Studio phrase or custom text. Optionally narrow to an enabled watchlist subreddit or a typed community.
2. Choose posts or comments, a time range and ordering. A community alone can be explored. With no phrase or community, disable search. Explain that Exa uses credits and covers indexed discussions only. Reddit vote ranking stays available through the browser.
3. Search in MAIA sends one explicit request. Do not call a provider on page load, edits, pagination or bookmark actions. Show progress, result count and a clear no-match or failure state with direct Reddit access.
4. Show up to ten distinct discussion cards with a title, short plain-text excerpt when available, community, type, publication date if known, Open on Reddit and Save link. Render text without HTML. Keep the list visible when a user opens a discussion in a new tab or saves a link.
5. Discard previews on search changes, company changes or leaving Explore Leads. Never put previews in local storage, database records, activity logs or analytics.

## Server and provider contract

- Use the existing company ownership and discovery permission checks. Validate query length, subreddit and allowed filters. Keep the Exa key server-side and follow existing discovery provider selection. Send only the user-selected search terms and filters to Exa.
- Limit each request to one bounded search of reddit.com over HTTPS. Use provider highlights and dates. No Reddit API, crawling, background collection or automatic outreach. No change to paused campaigns, schema or stored credentials.
- Validate candidate links with the same rules as bookmarks. Reject non-discussions, wrong communities, wrong result types, duplicates and invalid dates. Filter bounded ranges by provider publication dates, exclude undated results for those ranges and sort newest locally when requested. Provider relevance is distinct from Reddit ranking. Indexed comments can be sparse.
- Use a private no-store response. Handle missing configuration, quota, timeout and provider failures without returning upstream secrets or raw error bodies. Deployment owners should verify commercial data usage rights and Exa billing before enabling live use.
- Persist only canonical URLs through the existing review-authorized, revision-checked bookmark endpoint. Do not send a title or description when saving.

## Verification

Run isolated backend tests with a fake HTTP response for multi-result filtering, dates, deduplication, malformed results, permission checks, safe failures and storage. Run Angular tests for query controls, multiple cards, opening and saving a link, stale result clearing and error recovery. Build the development frontend. No paid provider requests or production database writes during verification.
