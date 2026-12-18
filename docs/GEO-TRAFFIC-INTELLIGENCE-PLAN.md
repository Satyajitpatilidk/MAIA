# Geo Locator traffic intelligence

Implemented in six phases. See the [validation record](PROGRESS.md) and [user guide](GEO-LOCATOR.md). Scope covers uploaded access logs in MISA. Existing single-IP and IP-list lookups stay available. No new tracking script, paid service, cookie, referrer, interaction event or JavaScript signal is required.

## 1. Establish the baseline and separate measurements

Keep the nine-column CSV and current mapping in files.py. In clean.py calculate traffic indicators independently of page eligibility. Every input row contributes once to the request total and once to the primary processing outcome. An indicator can overlap any outcome. Preserve the current status, method, asset, response-size and IP checks for the original results view. Never deduplicate requests using an IP address alone.

Use the supplied file locally for acceptance testing. Keep it out of source control. Build synthetic fixtures for continuous integration.

| Baseline measurement | Expected |
|---|---:|
| Requests / distinct input IP strings | 10,000 / 2,064 |
| Current keyword matches | 4,955 |
| Matches by primary outcome | 1,201 bot + 3,646 HTTP status + 108 asset |
| HTTP 429 requests / matching keywords | 3,001 / 2,998 |
| Accepted page requests / result IPs | 2,168 / 886 |
| Existing reconstructed visits / single-page visits | 1,085 / 832 |

These are regression checks for the original rules. They supply no ground truth about who is human. Keep the original keyword measure separate from new classifications.

## 2. Identify clients and check crawler claims

Parse specific User-Agent product tokens before generic patterns. Distinguish conventional search crawlers, AI training crawlers, AI search crawlers, assistant fetches and automated services. Assign one primary class per request. Preserve ambiguous claims as evidence without double-counting. A preview client, rate limit or automation library alone cannot establish harmful intent.

Maintain a small provider registry with trusted source URLs, supported client names, prefix families, retrieval time, version and expiry. Refresh outside the upload path with timeouts, size limits and validation. Match IPv4 and IPv6 locally. No per-visitor third-party lookup is needed. Use only trustworthy source IP fields, and flag proxy uncertainty.

Keep declared identity separate from verification. Show a provider match only at the specificity documented by that provider. Use dated snapshots when available. Label a present-day match against an older log as current-range evidence. Missing, stale or conflicting data must leave identity unverified. Do not infer impersonation from a mismatch alone.

- [OpenAI crawler identities and published lists](https://developers.openai.com/api/docs/bots) distinguish GPTBot, OAI-SearchBot and ChatGPT-User.
- [Google crawler verification](https://developers.google.com/search/docs/crawling-indexing/verifying-googlebot) defines crawler-specific ranges and forward-confirmed reverse DNS.
- [Anthropic crawler documentation](https://support.claude.com/en/articles/8896518-does-anthropic-crawl-data-from-the-web-and-how-can-site-owners-block-the-crawler) provides provider-level source information.
- [Bing verification](https://www.bing.com/webmasters/help/Verify-Bingbot-2195837f) documents identity checks. Enable automated matching only with a validated official source. Do not submit visitor IPs to the manual tool automatically.

## 3. Estimate sessions and explain classifications

Group within a run by normalized host, IP and User-Agent, in timestamp order with a new session after more than 30 minutes of inactivity. The supplied file contains two hosts. Keep the legacy visit count for comparison and measure any change from separating hosts. Resolve same-second ties by input order without inferring subsecond timing. Keep requests missing a reliable grouping key in request totals and report their count separately. Never group on a masked network prefix.

Assess page sequences, repetition, request bursts, client claims and corroborating provider evidence. Evaluate assets separately from navigation. DurationMs measures server response time. Do not infer time reading a page. Keep verified automated requests out of likely-human journeys. Flag mixtures at the IP level without labeling every visit from that IP alike.

Use Likely human, Search crawler, AI crawler, Assistant fetch, Automated service, Suspected automation and Unknown. Show verification separately. Default to Unknown for insufficient or contradictory evidence. Require multiple consistent signals for Likely human. A single hit, VPN, cloud network, missing field or 429 alone cannot decide the class. Defer high-risk labels and numeric probabilities until independent evaluation supports them. Store evidence codes, rule version and a concise reason with each decision.

## 4. Store derived results and expose them in FastAPI

Add a forward and rollback migration for run-scoped traffic summaries and estimated sessions. Keep these independent of geo result IDs because many requests have no accepted location row. Use opaque run-local IDs to connect related records where available. Store aggregate counts by host, time, class, verification, client, outcome and sanitized page where needed. Define and test the supported filter combinations before choosing aggregation keys. Avoid raw cookies, URL queries, raw agents and new raw IP storage. Reuse current masking, safe paths and ownership controls.

Extend jobs.py with checkpointed processing, cancellation and atomic completion. Delete derived data with the run. In geo.py and reports.py expose summary, paginated sessions, evidence, filter counts and CSV/XLSX exports. Scope every read and export to the owner and selected run. Bound page sizes and allowlist sort keys. Use the same filtered query for totals, pages and exports. Keep the current Geo results and Audience defaults. Add an opt-in Likely human view for eligible located sessions with coverage shown.

Old runs retain their original reports. Show “Re-upload original access log for traffic analysis” when the evidence is unavailable. Never reconstruct missing requests from aggregates.

## 5. Build the Angular experience

Add Traffic Intelligence to Geo Locator. Start with Requests and Estimated sessions as explicit views. Label every denominator. Display analyzed rows, ungrouped requests, unknown share, crawler activity, status breakdown, trends and sanitized top pages. Identify the time zone and observed date range. Distinguish rate-limited requests from successful fetches. Provide a details panel showing classification, declared client, verification source and date, evidence and limitations. Keep location confidence separate.

Reuse counted filters, pagination, keyboard navigation, focus restoration and light/dark theme tokens. Include host, traffic type and verification filters. Recalculate counts across all matching pages, reset pagination on filter changes and preserve the other filters. Use text and icons with color. Include loading, unavailable, empty and legacy states. Make filtered exports use the selected unit.

## 6. Validate and roll out

- Test known crawler identities, claimed identities from unrelated networks, stale lists, overlapping claims, mixed IPs, IPv6, two hosts, missing values, redirects, assets, timestamps, ties and the inactivity boundary.
- Reconcile outcomes and traffic totals independently. Ensure every request has exactly one primary class including Unknown. Compare original results against phase 1 before enabling the new views.
- Verify PostgreSQL migration and rollback on a disposable database, tenant isolation, cancellation, deletion, retries, sanitized exports and formula safety. Benchmark 10,000 and 50,000 rows with provider feeds offline.
- Exercise keyboard and touch, narrow screens, both themes, screen-reader labels, zero counts, filter combinations, pagination and export parity.
- Use controlled human browsing, known automation and reviewed ambiguous examples for evaluation. Report false human classifications, false automation classifications and unknown coverage separately. Keep calibration and evaluation samples separate. Publish no accuracy percentage from unlabelled traffic.
- Release behind a feature flag for new uploads. Compare against the original report, review discrepancies and enable more broadly only after reconciliation. Disabling the flag restores the original experience.
