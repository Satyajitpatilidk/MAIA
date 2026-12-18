# Multiple Style Guides and Our Posts

Planning only · 18 December 2026 · Angular, FastAPI and PostgreSQL

## Product decisions

Keep Post Recommendations as the entry point. Use Generate ideas, Style Guides, Our posts, Performance and Saved ideas. Place Analysis history inside Style Guides and preserve links to existing jobs and saved content. Keep Additional content tools accessible. Do not publish anything to social networks.

One company can own several independent style guides. For example, Compserv can use Professional B2B and Festival Campaign concurrently. Each has its own drafts, approved version, rules, evidence selections and history. A new version revises one style. A new style creates a separate selectable guide under the same company. Keep BrandProfile and existing API names internally. Use Style Guides, New style guide, Select style guide and Research style consistently across screens, tooltips, filters, exports and accessible names. Preserve Compserv’s existing approved v2 as one guide.

A guide describes the intended style. A published post records what actually went live. Metric observations describe what happened afterwards. Preserve all three independently. A strong editorial score does not establish audience response.

## Existing foundations

- frontend/src/app/features/competitors/brand-studio.component.html and .ts show a picker only after multiple profiles exist. The current first-save path names the first profile after the company. Give subsequent guides an explicit creation path.
- backend/app/api/v1/brands.py already lists, creates and sets default profiles, imports and approves versions, manages sources and analyses, and generates ideas. Extend these routes. Keep the current approval and copy/export gates.
- backend/app/db/revision13/brand_v16.py provides a default constraint, lock version and approved version pointer. Use the ownership and feature checks from backend/app/modules/brand_intelligence/service.py on each request and background job.
- backend/app/modules/brand_intelligence/profiles.py validates the 12-section guide and summary. Keep one generation contract. backend/app/modules/research/social_posts.py supports Instagram samples, company and competitor modes and engagement summaries. Reuse its normalisation and evidence conventions. Public samples cannot establish private reach or conversions.

## Phase 1 · Guide manager and generation selector

### First fix · Keep the upload action stationary

In Screen Recording 2026-12-18 102226.mp4, the Upload .md file button jumps from the left edge to the right at about 4 seconds, returns by 5 seconds, and the file picker opens by 6 seconds. Reproduce this on the current approved-guide screen before changing the layout. The visible failure is pointer targeting.

BrandStudioComponent loads explorer.component.scss alongside brand-studio.component.scss. The explorer selector .primary:hover sets margin-left to auto and can outrank the studio button.primary reset on hover. Confirm the computed margin and winning rule in the running page. Scope explorer alignment to its intended toolbar and give the upload action a dedicated stable start alignment. Keep geometry unchanged on hover, focus-visible, active, disabled and busy states. Avoid global overrides. Check every shared primary action, especially save, approve and generate. Retain the explorer toolbar’s intended alignment.

**Regression gate** In a real browser measure the button and card bounds before, during and after repeated pointer entry from both edges, focus, press and release. Require no horizontal jump or hover oscillation. One click, touch, Enter or Space must each open exactly one picker. Cancel without losing edits or changing version, restore focus, then reopen and select the same file. Exercise valid, oversized and invalid Markdown. Test Brave and Chrome at 90%, 100% and 125% zoom, narrow and wide layouts, both themes, and keyboard-only use. Repeat after adding the questionnaire card in phase 2.

### Manage multiple styles

Keep New style guide visible with zero, one or many guides. Offer questionnaire, Markdown and selected past posts for both creation and revision. Make the destination explicit before import or research. New style guide asks for a display name. Revise selected style guide shows its name and version and creates a draft in that guide. Never silently import into the default. Cancel leaves no empty profile. Duplicate copies editable rules into an independent draft without copying approval or historical performance.

Show a labelled picker even for one guide, plus New guide and Manage. Show the display name, scope, approval status, default flag, version and updated date. Allow platform and campaign labels without changing the company or brand name in the document. Use a distinct display name per owner and company after trimming and case folding. Resolve legacy duplicates before enforcing uniqueness.

Create, inspect, rename, duplicate as draft, compare versions, edit, restore as a new draft, set default, archive and restore. Delete only an unused draft after showing affected records and explicit confirmation. Preserve referenced or approved guides through archiving. Prevent archival while a job is active. Switch default atomically or clear it when no active guide remains. Never silently replace an explicitly chosen guide.

Generate ideas shows the selected guide and approved version, with a preview. Only eligible approved versions can generate. If the default is ineligible, ask for a selection. On switching, prompt to save or discard dirty edits, clear incompatible evidence, ignore stale responses and reset retry identifiers. Include the guide version in the request fingerprint. A new approval during generation requires review before retry. Historical ideas show the original version even after archival.

**Exit test** Create a second guide beside an existing approved guide, approve it in a test workspace, switch between them and verify the stored version and history. Race two default changes, reject stale edits and verify another owner cannot read either guide. Preserve Compserv v2 without rewriting its contents.

## Phase 2 · Style research form

Offer Start questionnaire, Upload Markdown and Learn from posts. A labelled Research style icon beside the picker opens the same panel with the current guide preselected. Key autosave and analysis jobs by company and guide, isolate unsaved new guides with a draft ID, and verify switching styles cannot apply late results to another guide. Show a short explanation of what the AI would analyse before sending anything. Desktop uses a drawer, mobile a full screen form. Support keyboard entry, tab order, Escape, focus return, visible labels, error summaries and announced autosave status.

1. Identity, product spelling and approved positioning
2. Audience, roles, industries, pain points and language
3. Voice, example hooks, preferred words and forbidden phrases
4. Colours, typography, logo, imagery, layouts and motion
5. Pillars, campaign goals, CTAs and hashtags
6. LinkedIn and Instagram rules, formats and humour boundaries
7. Claim restrictions, evidence, exclusions and contradictions
8. Review examples, missing fields, sources and changes before approval

Allow incomplete autosaved work separately from validated versions. Use the existing tone scale with zero for unknown and the humour scale with zero for no humour. Pair sliders with number fields. Validate hex colours, trim and deduplicate tags, and show format-specific hashtag requirements before draft generation. Never invent missing colours, proof or performance. Track observed, user-defined, AI-suggested and unknown values with source links and dates. Require explicit acceptance of AI suggestions. Preserve user overrides on reanalysis.

Store versioned form data and render the existing Markdown and JSON together. Parse imports without dropping free text. Preserve unmapped sections and show a diff before switching editors. If mapping is ambiguous, retain the original and ask the user to resolve conflicts. Reuse parse and approvable on the server.

**Exit test** Round-trip an existing guide, a partially filled questionnaire and a Markdown import. Verify no silent loss of text or sources, no automatic approval, and no paid call on field changes.

## Phase 3 · Our Posts library

Create an owner- and company-scoped first-party library. Start with a paginated table and visual grid, then a calendar. Support search, numbered pages, counts, sort, selectable columns and filters by account, platform, date, format, campaign, objective, pillar, guide, organic/paid status and missing data. A detail view shows ordered media, caption, timeline, sources and linked recommendation. Support edit history and archive/restore.

| Proposed record | Essential fields and rules |
|---|---|
| Social account | Owner, company, platform, stable platform account ID where known, handle and reporting timezone. Manual accounts work without OAuth. |
| Published post and revisions | Account, external ID, canonical URL, original timestamp with offset, UTC time, source timezone and precision, format, caption, hook, CTA, hashtags, objective, campaign, pillar, distribution and provenance. Preserve the original and later edits. |
| Post media | Ordered file asset references, kind, checksum, dimensions, duration, thumbnail, alt text and optional transcript. Reuse private storage and authorised downloads. |
| Recommendation link | Published revision, optional exact idea and guide version, attribution source and edit notes. Allow an independent post, and multiple publications from one idea. Never assume the current default wrote an old post. |
| Metric observation | Post, metric definition/version, value, unit, scope, measurement window, observed time, import time, source and correction lineage. Keep account-only figures separate. |
| Import and analysis records | File fingerprint, row identifier, mapping, errors, status, source selection, model/prompt version and usage. Avoid retaining raw exports beyond the configured retention period. |

Scope every relationship by owner and company. Index account plus external ID, account plus canonical URL where appropriate, publication time plus ID, and post plus metric plus observed time. Do not merge on caption or media hash alone. Use the file service for private previews, validated media types, file limits and reference-aware cleanup.

**Exit test** Save a photo, ordered carousel, video and text post. Verify timezone display, identical captions on distinct posts, media permissions, pagination with tied timestamps and cross-company rejection.

## Phase 4 · Ingestion and performance history

Deliver manual entry and CSV/XLSX first. Provide templates, account selection, column mapping, locale/timezone selection, dry run, duplicate preview, explicit conflict resolution, row errors and retry of failed rows. Block formula execution and escape spreadsheet exports. Commit only confirmed rows. Record import provenance and allow reversal of that batch without removing later independent edits. Add optional screenshot extraction with a review screen for uncertain numbers and dates. Offer explicit import of selected company research posts as attributed samples, excluding competitor content and unverified private metrics.

Match by account and native ID, then canonical permalink. Queue uncertain matches for review. Reimports with identical observations are idempotent. New observation times append snapshots. Conflicting values for the same measurement require a correction trail. Preserve zero, unknown, unavailable and inapplicable separately. Validate units, nonnegative cumulative totals, signed changes where the source permits them, currency, future timestamps and impossible observation windows.

Capture reach, impressions, reactions, comments, saves, shares, clicks, views, watch time, completion, follows, profile visits, leads, conversions and spend only where supported and attributable. Store organic, paid, mixed and unknown separately. Track cumulative and interval metrics distinctly. Offer 24h, 48h, 7d and 30d checkpoints. A late import cannot reconstruct earlier snapshots. Display actual observation age and missing checkpoints.

**Exit test** Replay an export twice, then add a later snapshot. Verify one post, two observations per supplied metric, correct blank/zero semantics, no double counting and safe rollback of a partial batch. Test malformed files, ambiguous dates and timezone changes.

## Phase 5 · Comparison and analytics

Group performance by the style guide and version actually used at publication. Allow an explicit all-versions rollup per style, with version counts visible. Keep unlinked posts separate. In phases 6 and 7, default style research and examples to the selected style. Allow deliberate cross-style comparisons with clear source labels. Never mix another style’s instructions into the selected guide.

Compare two to four selected posts side by side, including media, hook, guide, publication time, metrics and objective. Support guide and format cohorts. Default to the same account, platform, distribution, objective and post age. Hold format constant when comparing guides and guide constant when comparing formats where possible. Show filter differences and suppress winner labels for incompatible comparisons.

- Use one eligible cumulative snapshot per post per checkpoint. Start with the latest at or before the target within a displayed 10% age tolerance. Otherwise mark missing. Compare interval data only over matching windows. Never sum cumulative snapshots or label summed reach as unique people.
- Define a common interaction rate as 100 × (reactions + comments + shares) / impressions only when all components exist and impressions are positive. Label a reach-based rate separately. Keep platform-provided rates under their native definitions. Show the formula, sample count, missing count, median and range. Compute pooled rates from sums and label them separately.
- Choose a primary outcome by goal, such as reach for awareness, saves per reach for educational content or attributed leads per click for acquisition. Require matching attribution windows. Do not infer leads from likes. Keep raw metrics available even with small samples.
- Proposed pilot guardrail: descriptive results only below ten comparable posts per group. Above that, still show uncertainty and avoid causal claims. Calibrate thresholds on actual variability. Do not launch a universal performance score or a second overlapping brand score. Surface the existing brand-fit dimension alongside editorial quality and observed outcomes.

**Exit test** Hand-check formulas on a fixture covering zeros, missing saves, boosted posts, different ages, incomplete windows, repeated snapshots and one viral outlier. Confirm mismatched denominators never share a ranking.

## Phase 6 · Learn from owned content

Let users select eligible posts in Our posts and choose Research style. Preview exactly which assets and text will be sent, show sample coverage by platform and format, and allow exclusions. Keep performance observations separate from style evidence. A popular post cannot override prohibited claims or approved language. Link suggestions to post IDs, excerpts and media positions. Present a field-level diff and create a new draft only on acceptance.

Cache permitted analyses by owner, company, asset checksum, text revision, extraction settings, model and prompt version. Reuse unchanged work. Metric updates invalidate relevant aggregates only. Remove ineligible references from future retrieval and invalidate affected caches after withdrawal. Keep analysis asynchronous, cancellable and retryable.

**Exit test** Change one caption and verify only affected analysis reruns. Updating reach makes no AI call. Rejected suggestions and excluded materials never enter the approved guide.

## Phase 7 · Recommendation feedback and validation

Add an optional Use past performance control with a sample summary. Retrieve only relevant aggregates and a few authorised examples. Show why a format was suggested and allow the user to override it. Preserve generation of a single chosen format. Keep the normal workflow when data is insufficient. Store the comparison population, cutoff, rubric, selected version, model, usage and rationale with the idea. Do not treat historical captions as verified evidence for new claims.

Use chronological evaluation with earlier posts as context and later posts held out. Keep derivatives of the same creative together. Compare against the current generator on identical briefs. Review editorial fit, unsupported claims, repetition, cost per accepted draft, latency and actual outcomes by objective. Track unpublished ideas and edits to avoid attributing all performance to generation. Enable by default only after review of a pilot. Never auto-approve or auto-publish.

**Exit test** Verify no future data or competitor metrics enter recommendations. Demonstrate fallback with no history and inspect traceable reasoning with sufficient history. Confirm historical scores remain unchanged.

## Phase 8 · Optional official sync

Before building each connector, verify account eligibility, approved permissions, available metrics, granularity, retention and current API versions against real authorised test accounts. Start read-only. Use minimal scopes, encrypted credential storage, revocation, cursor checkpoints, rate-limit handling, bounded retries, audit logs, reconnect and disconnect. Reconcile backfills with manual imports. Show last successful sync and gaps. Keep manual imports usable when access is unavailable.

Meta documents empty data for unavailable insights and a retention limit for user metrics in [Instagram Platform Insights](https://developers.facebook.com/documentation/instagram-platform/insights). LinkedIn describes organic-only reporting for [Organization Share Statistics](https://learn.microsoft.com/en-us/linkedin/marketing/community-management/organizations/share-statistics?view=li-lms-2026-09). Verify sponsored data separately. Do not promise complete historical retrieval.

**Exit test** Replay duplicate pages, handle expiration and throttling, disconnect during sync and confirm no future retrieval. Verify a failed connector never overwrites existing observations with zeros.

## Release sequence and safeguards

1. Ship phases 1 and 2 together. Work on phase 3 can start after guide identifiers and access rules are stable. Ship phases 3 and 4 together so collection can begin immediately.
2. Ship comparison after validating the metric dictionary with representative exports. Phase 6 needs the library and questionnaire. Phase 7 needs phases 5 and 6. Connector access checks can begin early without delaying manual entry.
3. Use additive Alembic migrations from the verified current head. Test upgrades on a restored copy and a clean PostgreSQL database. Check supported dialects, legacy approved profiles, owner isolation and rollback by disabling feature flags. Preserve stored history. No production migration during planning.
4. For each release run backend permission and integration tests, Angular tests and build, keyboard and screen-reader checks, mobile and desktop layouts, light and dark themes, and a browser run against a seeded test company. Test errors, empty states, interrupted imports and stale sessions. Log costs and job outcomes without raw captions or credentials.
5. Pilot with an authorised Compserv sample after staging passes. Validate real column mappings, compare imported totals with the original export and review the first generated recommendation against its saved guide and source posts. Do not change the live default guide as part of the pilot.
