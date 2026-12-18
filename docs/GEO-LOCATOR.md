# Geo Locator

Open **Geo Locator** from the sidebar or Research Agents. Use a standalone lookup or select an owned Company Context. Changing the company filters History and sets the company for new runs. Corrections apply across the owner's companies. A matching network takes precedence over both databases. The longest prefix wins. Saved results keep their original evidence.

## Using the workspace

- Enter submits a single address. In Multiple IPs, Enter adds a line and Ctrl+Enter or Cmd+Enter submits. Arrow keys, Home and End switch input tabs when a tab has focus.
- Browse files and drag-and-drop both send the selected file for validation. Choose a worksheet if prompted. Review the mapped fields and masked sample before starting. The included templates use a documentation address. Replace it with authorized data.
- Use UTF-8 TXT or CSV or a values-only XLSX workbook. Headers are case insensitive. Select plain list mode if the first line is an address. For visitor logs, provide HTTP status, request path, user agent, size in bytes, UTC timestamp and two-letter country code when available. Missing fields limit filtering and analytics.
- Each row has a processing outcome. A duplicate is a separate flag. One public IP is looked up once per run. Different addresses may have the same displayed prefix. An IP does not represent a unique person.
- Open the IP button for details and use Escape to close. The estimated radius appears in kilometres when available. **Open in Google Maps** opens the approximate city centre in a new tab only when a city and coordinates are available. The link contains coordinates only.
- Review counts, issues and source disagreements before targeting a location. Audience uses located visits when timestamped visits exist and otherwise uses located IPs. Page counts use one contribution per page per visit. Time charts omit unavailable timestamps or timezones. The daily trend uses UTC. Geographic rankings show up to 25 entries. Choose All results, Filtered results or Current page before downloading CSV or Excel. All results is the default. The current page uses the same filters and ordering as the table.
- Cancel stops queued or running work at a checkpoint. To retry a failed or interrupted run, submit the original input again. Delete removes the saved run, visit data, results and dependent prediction records. Remove account corrections separately.

## Traffic Intelligence

Upload a website access log and open **Explore traffic**. Old runs retain their original reports. Upload the original file again to analyze previously discarded requests. No cookies, referrer, click tracking or JavaScript events are required.

- **Requests** includes each log row once, even if it was excluded from the location results. A bot keyword match can overlap a 429 response. The cards cover the full log. Charts, records and exports follow the selected unit and filters.
- **Estimated sessions** groups timed requests with the same website, public address and User-Agent. A gap longer than the configured inactivity window starts a new session. Ungrouped rows remain in Requests. Session counts include crawlers and unsuccessful responses. The original Lookup visits cover accepted pages only.
- Expand a record number to see the evidence. Likely human requires a browser signature, at least three distinct accepted paths and varied navigation pauses. These are conservative heuristics. Automated browsers can mimic people and single-page visits often stay Unknown. Suspected automation can reflect periodic or burst activity. A client name or keyword alone does not establish malicious behavior.
- A provider match means a claimed client used a matching source range during the snapshot window. Current range only cannot verify historical ownership. Verify the log's client IP field if a proxy sits in front of the website. Snapshot links and fetch dates appear under **How classifications work**.
- **Audience → Likely human sessions only** includes located sessions matching the geographic confidence selection. Counts represent estimates and do not identify individual people.
- Filter by traffic type, website and verification. Use the record number to expand evidence. CSV and Excel export the full filtered selection, including records on other pages.

Set `GEO_TRAFFIC_ENABLED=false` to disable the new analysis and views. Set `GEO_CRAWLER_FEEDS=false` to run offline. Feed refresh runs on startup and daily, with hourly retries after failures and a 48-hour freshness limit. No uploaded IP is sent to the crawler list providers. Session grouping uses the original address and User-Agent only in memory. The traffic table stores masked prefixes, sanitized paths, website, timestamps and derived evidence. Deleting a run removes its traffic records.

## Navigating long runs

Confidence and Status show counts across every page. Each menu applies the current search and the other menu's selection. For example, choosing Located updates the count beside Medium to show how many located results have medium confidence. A hollow dot means zero matches. A dash means the count is unavailable or still loading.

Use the arrow keys, Home, End or the first letters of a label to highlight an option. Enter or Space selects it. Escape closes the menu without changing the filter. Tab moves on without selecting the highlighted option.

The controls above the table show the displayed range, matching count, page number and page size. Use the numbered controls below the table, or enter a page number and press Enter. When a navigation button has focus, Left and Right move one page and Home and End move to the first and last pages. Bottom navigation returns focus to the section heading.

Choose 10, 25, 50, 100 or 200 rows. The browser remembers the size for each section independently. Changing size keeps the first visible row on the new page. Search, sorting and filter changes return to the first results page. Flagged rows, history and verified locations have separate controls. A new run starts on page 1.

## Local and deployment setup

Install the locked dependencies from backend with `python -m pip install -r requirements.lock`. The active migration is `r13_0018` after `r13_0017`. Follow the [operator guide](hostinger-postgresql-operations.md) for backup and restore verification, explicit operator approval, migration and runtime grants. API startup never migrates the database. Keep remote PostgreSQL behind TLS and a firewall allow-list.

Place current licensed GeoLite2 City and DB-IP Lite City MMDB files outside the repository. Set absolute paths in the root .env or process environment using `GEO_GEOLITE_PATH` and `GEO_DBIP_PATH`. Replace files atomically during provider updates. Each run opens fresh readers. Refresh GeoLite2 twice weekly and DB-IP monthly. Build dates and stale warnings are saved with the run. Continue to display attribution for both providers.

With one city database missing, matches from the other receive low confidence. A lookup without available city evidence reports the provider failure separately from an ordinary no-match. Team-confirmed prefixes can still supply locations. The default small and moderate radius thresholds are 50 and 150 km. High confidence requires city and country agreement, a matching supplied country and a small radius. Conflicting regions, countries or weak evidence reduce confidence. Confidence measures agreement and does not guarantee accuracy.

IPinfo Lite is disabled by default. Set `GEO_IPINFO_ENABLED=true` and provide `GEO_IPINFO_TOKEN` only after approving transmission of public addresses to that provider. Enrichment adds network context and never changes the city estimate. Keep provider credentials out of version control.

Geo Locator has no embedded map or map SDK. No Google Cloud project, API key or billing setup is required.

## Privacy and operations

The API is under `/api/v1/geo`. Access requires authentication and the applicable geo read, manage or export feature permission. The account supplies the effective owner. Cross-owner access to a known record requires an active scoped grant for the relevant action such as `geo.read`. Listings are owner-only.

The application discards raw inputs after processing. Temporary upload handles close after parsing. Supply only authorized logs and remove sensitive URL path content before upload. Query strings and fragments are removed and selected identifier-like path segments are masked. Path filtering cannot detect every possible identifier. Keep notes free of personal data.

Defaults are 10 MiB per file, 50,000 rows, 5,000 pasted IPs and a 30-minute inactivity window. Further settings are in `backend/app/modules/geo_locator/config.py`. Use the matching GEO_ environment variables. Enforce request-body limits at the reverse proxy too.

Raw address retention defaults off. If enabled with `GEO_KEEP_RAW=true`, set `GEO_RETENTION_DAYS` to a positive value, seven by default. Expired raw values are hidden immediately on read and cleared by a five-minute maintenance loop while the API is running. From backend, `python -m app.modules.geo_locator.jobs` runs one maintenance pass against the configured database. Schedule that command independently if the API can be offline. Apply matching controls to backups and downloaded exports.

FastAPI runs uploads, optional network enrichment and larger batches in background tasks. Each process accepts six concurrent or queued analyses and executes at most two at a time. Requests exceeding this limit return HTTP 429. Processing is in-process and requires resubmission after a restart. Maintenance marks jobs without a checkpoint for 30 minutes as interrupted. Monitor memory and latency with representative workloads before raising limits.

## Verification

From backend run `python -m pytest tests/test_geo_locator.py tests/test_geo_api.py tests/test_geo_traffic.py -q` for focused local checks. From frontend run `npm.cmd test -- --watch=false` and `npm.cmd run build`. Use synthetic data for test runs. Confirm actual provider responses, external links, permissions and production load separately in an authorized deployment. Browser consent collection and active ML prediction are outside this release.
