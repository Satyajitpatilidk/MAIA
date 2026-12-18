# Time filters for Reddit discussions in MAIA

**Status** — Implemented 15 December 2026. See [range support](OPPORTUNITY-OPERATIONS.md) for the current behavior.

The live widget ignored the tested sort attribute. Explicit after/before query terms produced different recent and historic results, and no matches for a future window. Google requested verification during extra boundary checks. Treat the dates as estimates. Exa supports explicit 6-hour and 12-hour bounds, tested with mocked responses only.

## Evidence and goal

Explore Leads has six time options. A check using “ERP software recommendations” produced six different external Google and Reddit filter settings but only one embedded URL. In opportunities.component.ts, showGoogle() copies the query and engine ID, dropping the time filter. The wrapper in frontend/public/reddit-google.html starts Google without any date restriction.

Users should be able to tell which period each search action uses before they click. A bounded search must never silently show all dates. Google estimates page dates. A thread's date does not establish the time of its latest reply or whether a buyer is still looking.

## 1. Verify the widget before enabling filters

- Use the existing engine in a local test page and a fixed query. Compare All time with a recent seven-day window, a non-overlapping historic window with a known indexed thread, and a future window expected to be empty. Future dates are for testing only.
- Test the Search Element's sort option with the candidate expression `date:r:YYYYMMDD:YYYYMMDD`. Confirm which attribute the installed widget accepts and set it before loading the script. Test ordering separately. Passing the google.com time parameter to the wrapper alone cannot establish support.
- Google's [structured search guide](https://developers.google.com/custom-search/docs/structured_search) documents range syntax and examples using publisher attributes. The [page dates guide](https://developers.google.com/custom-search/docs/structured_data) describes estimated dates. Neither guarantees this exact configuration works for Reddit. Check against the [Search Element reference](https://developers.google.com/custom-search/docs/element).
- Inspect visible dates, links and the second results page manually. Check a sample against original Reddit post dates. Record the query, dates, discrepancies and pass/fail without copying discussion text. Changed URLs or result counts alone do not prove filtering.
- If the element ignores the range, leave inline search available only under All time. For other selections, explain the limitation and offer matching external actions. Do not silently widen the period, parse Google's rendered results, or call Exa automatically.

## 2. Define the search controls

| Selection | Google in MAIA | Other actions |
| --- | --- | --- |
| All time | Omit date restriction | Keep unbounded search |
| Past hour, 6 hours, 12 hours, 24 hours | Disable unless exact hour filtering is verified | Keep supported native ranges. Enable 6 or 12 hours only where independently verified |
| Past 7 days | Offer a clearly labelled 7-calendar-day window including today if verified | Keep existing external week preset |
| Past month or year | Show explicit start and end dates for verified calendar windows | Keep native month and year presets |
| This month | First day of local month through today if verified | Offer only verified equivalents |
| Custom dates | Inclusive start and end dates if verified | Disable unavailable actions with a reason |

Keep the existing seven-day default when supported. If inline search supports only All time, offer an explicit “Switch to All time” action. Do not change the current selection automatically. Use the browser's time zone, label it, and show the resolved dates. Keep rolling hours distinct from calendar days. For rolling month and year windows, subtract one calendar unit with end-of-month clamping and exclude the starting date. Reject missing, reversed or future dates. Allow a single day.

## 3. Implement after the feasibility check

1. **Angular logic** — In frontend/src/app/features/opportunity-intelligence/opportunities.component.ts, create a shared range resolver with an injectable current time for tests. Keep provider-specific support and URL construction separate. Recompute on search, including after midnight. Keep the existing campaign timeWindow() independent.
2. **Wrapper** — Pass only validated date bounds to the fixed local wrapper. Validate real calendar dates and order again before starting Google. Build the verified restriction internally. Refuse malformed or partial bounds. Keep the sandbox and direct browser fallback.
3. **Interface** — Update opportunities.component.html and .scss. Show the active period and “Google-estimated page dates” above the results. Clear old results when filters, company, query, platform or subreddit change. Keep the original query and watchlist when switching ranges. Show disabled-action reasons, a clear empty state and an explicit choice to broaden the search.
4. **Ordering and coverage** — Offer Newest only when Google actually orders by date. Otherwise label Google's ranking. Keep Top limited to Reddit. Explain that Google may combine posts and replies. Preserve existing Reddit and Google links for supported ranges. Do not send unsupported periods to the Exa endpoint.
5. **Privacy and operations** — Keep X paused, preserve manual link-only bookmarks and avoid collecting snippets, tracking clicks or writing searches to the database. No migration or new credentials expected. Update OPPORTUNITY-OPERATIONS.md with the verified support table.

## 4. Acceptance checks

- Unit tests in opportunities.component.spec.ts cover every preset, missing inputs, leap years, month boundaries, midnight, India time and a daylight-saving transition. For a test clock of 15 December 2026 in India, seven calendar days must resolve to 9–15 December inclusive.
- Component tests verify supported bounds reach the wrapper, All time clears them, unsupported actions cannot run, and a previous result set disappears when filters change. Confirm Google and Reddit links retain the intended scope and time parameters.
- Live tests cover a broad ERP query, one subreddit, a non-ERP query, an empty range, switching back to All time and pagination. Report undated results separately. If filtering cannot be demonstrated, release only the explicit fallback.
- Run Angular tests and the development build. Check mobile and desktop layouts, keyboard access and the existing save-link flow. Confirm no paid requests, outreach or scheduled jobs start from filter changes.

**Completion criterion** — Every enabled action either applies a tested time constraint with clearly labelled precision or explicitly uses All time. No promise of exact Reddit posting times from Google.
