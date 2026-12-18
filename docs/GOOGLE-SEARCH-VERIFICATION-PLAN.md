# Reducing repeated Google searches in MAIA

**Status** — Proposed on 15 December 2026. Documentation only.

## Goal

One deliberate search should open one Google results panel. Users should be able to return to the same results, complete Google verification, or continue through a direct link without MAIA making extra requests.

Google controls verification. The proposed 15-second interval is a configurable starting point for preventing accidental repeats. It cannot guarantee fewer challenges. See [Google's unusual traffic guidance](https://support.google.com/websearch/answer/86640?hl=en).

## What happens today

In Explore Leads, `showGoogle()` clears previews and assigns a fresh iframe URL on every click. Edits to search text, community, dates, content type and sorting call `clearPreviews()`, which destroys the frame. The local wrapper loads Google's script when initialized. The app already waits for a click and has direct search links. Keep those behaviors. The existing run polling timer belongs to a different workflow.

## Phase 1 — Prevent unnecessary requests

1. Extract a pure helper for the effective Google search. Use the company ID, engine ID, trimmed phrase, normalized subreddit and resolved calendar bounds. Preserve phrase case, quoted text and operators. Ignore Reddit-only sort and post/comment settings that do not change Google's request. Recompute dates at submission so midnight changes the effective range.
2. Track one active Google search in memory per Explore Leads component. Separate editable controls, the submitted search and Exa previews. Never store result HTML, snippets, queries, verification details or user identifiers for deduplication outside this component.
3. Check authorization, engine ID, input and range validity before starting a cooldown. If the submitted search matches a mounted frame, focus or scroll to that frame and announce “Showing existing results.” Do not reassign its URL. This also preserves pagination or a verification challenge.
4. Set the launch guard synchronously before mounting a new frame. Block double-clicks, keyboard repeats and additional starts from the same component. Use a single configurable 15-second deadline per tab for MAIA-initiated Google searches. Share it across company switches. Store only the expiry timestamp in session storage, with an in-memory fallback when unavailable. Do not use the campaign poll timer.
5. Compute seconds remaining from the deadline on each tick and on tab focus. Stop the timer on expiry or component destruction. Re-enable controls without submitting a search. Do not retry on timeout, page reload, tab focus, filter change or network recovery. A deliberate Refresh results action can repeat the same search after the deadline.
6. Keep the scope explicit. This guard applies to MAIA launching an embedded search. It cannot control Google pagination, traffic from other devices or independent browser tabs. No deployment-wide rate limit is implied.

## Phase 2 — Preserve the frame without displaying stale results

| User action | Expected behavior |
| --- | --- |
| Edits a phrase, community or date range | Hide the old frame and remove it from keyboard navigation. Show “Search again to apply changes.” Do not make a request. |
| Restores the previous effective search | Reveal the existing frame with its original dates and position. |
| Changes only Reddit-specific controls | Keep Google results visible. Make clear that Google ranks its own results. |
| Submits a different valid search after cooldown | Replace the old frame once. Show the submitted query and resolved dates above the new frame. |
| Chooses an invalid or unsupported time range | Hide incompatible results, explain the limitation and offer only supported actions. Never silently use All time. |
| Clears results, changes company, leaves Explore Leads, signs out or loses permission | Destroy the frame and erase submitted search state. Preserve an unexpired cooldown without keeping company or search data. |
| Opens a discussion or saves a link | Leave the Google frame untouched. Preserve link-only saving. |
| Explicitly starts Exa | Retire the Google panel. Keep Exa separate and never call it as an automatic fallback. |

Use a stable iframe binding and hide the enclosing section while the draft differs. Avoid toggling a structural condition that destroys the frame on every keystroke. Avoid multiple hidden frames. Existing [date validation](REDDIT-TIME-FILTER-PLAN.md), wrapper sandbox and referrer protection stay in place.

## Phase 3 — Help with verification

Place a collapsible **Having trouble with Google verification?** control beside the results. It should be available even if the widget fails to render. Suggested copy follows.

> If Google asks you to verify, complete the check in the results panel. Leave this page open while you do. If verification keeps returning, pause searches or use one of the links below.

- Offer **Open Google** and **Open Reddit** only for valid destinations. Preserve the submitted phrase, scope and supported dates. If a provider cannot honor the selected range, explain why. Opening another tab must be an explicit user action.
- Do not claim to detect a CAPTCHA. The embedded content is isolated. An iframe load event or script load does not establish that results or verification succeeded. Keep genuine wrapper errors distinct from help text.
- Do not inspect Google results, interact with challenges, auto-refresh, change network settings or loosen iframe permissions. Ask the user to complete any required verification themselves.
- Keep the result panel usable during cooldown. Only prevent new embedded launches. Show a countdown near the button with accessible text. Announce the start and end once, not every second. Ensure keyboard access and a readable mobile layout.

## Implementation files

- `frontend/src/app/features/opportunity-intelligence/opportunities.component.ts` — search identity, lifecycle, timer and guards.
- `opportunities.component.html` and `opportunities.component.scss` in the same directory — stable frame, current search summary, countdown, manual refresh and help.
- `opportunities.component.spec.ts` — tests using fake timers, a controlled clock and iframe identity assertions.
- `frontend/public/reddit-google.html` — retain current validation and isolation. Improve local failure instructions only if necessary.
- `docs/OPPORTUNITY-OPERATIONS.md` — record actual behavior, configuration and support steps once implemented.

No database, credential, provider, X integration or campaign changes are planned.

## Verification and release

1. With mocked frames, verify one frame mount for rapid repeated submissions. Confirm the same DOM node and URL survive duplicate clicks, draft edits followed by undo, and bookmark saves.
2. Test before, at and after the deadline, including background tabs, page reload, denied session storage and teardown. Invalid searches must not consume the cooldown. Expiry must produce zero requests.
3. Cover custom dates, unsupported hours, midnight rollover, changed companies, lost permissions and clearing results. Verify no old company content survives, and no duplicate iframe remains.
4. Test wrapper load errors, keyboard navigation, narrow screens, link destinations and a simulated challenge. Verify that no automatic Google, Reddit or Exa request occurs.
5. Run frontend tests and the development build. Perform one ordinary live search, then verify that reselecting it preserves the frame. Avoid repeated live searches to provoke verification. Stop live testing if Google requests a human check.
6. Release when repeat actions do not create duplicate Google loads, changed searches never show stale results, and users can always reach verification guidance. Report actual observations separately from expected CAPTCHA reduction.
