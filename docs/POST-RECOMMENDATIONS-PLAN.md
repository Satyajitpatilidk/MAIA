# Post Recommendations refinement

Implemented in Brand Studio. See [usage](BRAND-INTELLIGENCE.md) and [operations](BRAND-INTELLIGENCE-OPERATIONS.md). The default is one short concept in the selected format. A direct full draft remains available for someone who already knows what to produce. No user rating or mandatory approval of a concept. Existing approval before copy or export stays in place.

## Findings from three reviews

1. **Workflow.** The default page mounts Brand Studio. Its form sends platform, topic, count and supporting sources. The UI starts at three and allows one through four. The API has no format or output-stage selector. Instagram validation currently requires every format in a batch to differ. The old saved-idea template assumes every item includes full draft fields.
2. **Evaluation.** Brand Studio saves a validation flag. The secondary source-based draft tool awards 20 points for each of five checks. Its score does not measure a concept's value to an audience. Reuse the underlying checks, keep the two score types distinct, and retain independent claim review.
3. **Cost.** The generation adapter uses a fixed 16,000 output-token ceiling and discards usage metadata. Invalid output can trigger two retries by default. A separate Gemini call already checks sentences for the batch. A preview followed by expansion can cost more than a direct draft when the user wants only one finished post.

## Six implementation phases

### 1. Establish a baseline and compatible contracts

- Instrument both Gemini paths for model, stage, attempts, available input, output, thinking, cached and total tokens, response time and failure reason. Never count missing usage as zero or add subcounts to the reported total. Keep private prompt content out of telemetry.
- Compare the current mixed batch, one direct draft, and three previews followed by one expansion on the same briefs. Measure total tokens per usable finished draft, including review, retries, abandoned concepts and corrections. Track preview-only use separately.
- Extend Generate with optional format, stage and objective. Preserve existing API defaults for callers that omit them. Keep the approved guide, company, owner, evidence permissions and request fingerprint. Persist the selected brief, stage, parent idea and revision. Reuse quality_checks_json for versioned scoring. Add a migration for indexed revision links and usage records if required.

### 2. Choose format and depth before generation

- In Generate ideas show platform, format, objective, optional topic, count, output depth and supporting evidence. Default to one idea. Use single-select format cards with keyboard navigation and an explicit Mixed option. Show the exact action, for example “Generate 2 carousel concepts”. Restore compatible values on Use brief again. Clear incompatible selections on platform changes.
- Instagram supports Photo (static), Carousel, Reel and Story today. LinkedIn supports Text, Document carousel, Poll and Case snippet. Implement new LinkedIn Photo and Video strategies before enabling those choices. Treat Reel as short-form video and label separate video options by their intended use. These produce creative briefs or scripts, not media files.
- Validate the same platform and format combinations in FastAPI and Angular. Allow repeated formats in explicit-format batches while keeping angles distinct. Preserve variety in Mixed mode. Reject impossible requests before calling Gemini.

### 3. Generate only the requested content

- A concept contains title, intended audience, angle, hook, brief execution outline, intended action and evidence needs. No full caption, hashtag pack, slide text or scene script. Split concept validation from draft-only fields and hashtag requirements. Check novelty against concept and hook without relying on absent captions.
- Full drafts use a format-specific response schema and token budget. A photo needs one visual brief. A carousel needs ordered slides. A reel or video needs a timed sequence. Send only relevant approved guide sections, selected proof and a short list of related prior angles. Keep mandatory brand constraints intact.
- Expand only the selected concept. Match the approved guide version and recheck source access. If a guide has changed, offer to use the updated guide explicitly. Do not reject the parent concept as a duplicate of itself. Preserve duplicate detection against unrelated ideas.

### 4. Score automatically and explain the result

Proposed rubric for trials. Each dimension gets an anchored 0–4 rating, where 0 means absent or contradictory, 2 means relevant but generic and 4 means specific and supported by the brief. The server computes the rounded sum of weight × rating / 4. Store the ratings, cited text, reasons, rubric version and review status. User feedback never changes a score.

| Dimension | Weight | What earns full credit |
|---|---:|---|
| Audience and objective | 25 | Addresses a specific audience need and the intended outcome |
| Brand fit | 20 | Matches the approved voice and offering |
| Originality | 15 | A distinct angle compared with relevant saved ideas |
| Hook | 15 | A clear, specific reason to keep reading or watching |
| Format execution | 15 | A visual, sequence or story suited to this format |
| Next action | 10 | A natural, achievable next step for this audience |

- Use local checks for rules, structure and similarity. Request short structured assessments in the existing independent batch review where possible. The generator cannot set the final score. Verify reviewer IDs, ranges and evidence references. If quality review fails, show “Score unavailable” and retry only that review. Preserve valid claim results.
- Treat prohibited content, unsupported facts, invalid formats and revoked evidence as blocking conditions regardless of score. Preserve current claim enforcement. Never present a blocked draft as ready. Mark missing context explicitly. No fabricated percentages.
- Show “Idea quality 82/100” with two strengths, the most useful improvement and an expandable breakdown. Score the actual full draft separately. Compare revisions only within the same stage and rubric. No engagement predictions, automatic retries for low scores or unvalidated grade bands.

### 5. Refine and save

- Offer Expand, Improve, Generate another and Change format. Improve retains the angle. Generate another excludes it. Change format preserves the core message. Support targeted regeneration of the hook, CTA, caption, visual brief, one slide or scene, or hashtags only where present.
- Return a constrained patch for the selected section. Preserve unrelated fields, validate the assembled draft, recheck affected claims and consistency, and clear the new revision's approval. Preserve originals and offer compare and restore. A restored version must still pass current permission checks.
- Persist request IDs across recovery from timeouts. Avoid duplicate charges on double-click. Cap attempts and output by action. Do not regenerate an entire valid batch because one item failed. Respect feature permissions and keep concepts out of final-copy exports.

### 6. Validate and release

- Test every supported format, counts 1–4, invalid combinations, same-format variety, missing proof, conflicting reviewer output, duplicate requests, stale guide versions, interrupted generation, cross-account access, legacy saved ideas and export restrictions.
- Test keyboard, screen readers, mobile layouts, color-independent score labels, retries and revision restoration. Confirm that expanding one concept leaves all siblings unchanged.
- Compare scoring against independently reviewed examples covering strong, weak, misleading and repetitive content. Repeat identical samples to measure score drift. Validate with held-out briefs. Check that polished unsupported claims never pass and that longer formats receive no automatic advantage.
- Release behind a flag. Require no regression in evidence enforcement or approval controls. Compare token usage and quality against phase 1 before making previews the default for every user. Keep direct generation when it performs better.

## Implementation references

- Angular: frontend/src/app/features/competitors/brand-studio.component.ts and .html, post-recommendations.component.ts and .html.
- FastAPI: backend/app/api/v1/brands.py, backend/app/modules/brand_intelligence/ideas.py and providers.py, backend/app/modules/companies/claim_review.py and post_recommendations.py.
- Gemini: [token usage](https://ai.google.dev/gemini-api/docs/tokens) and [structured outputs](https://ai.google.dev/gemini-api/docs/structured-output).

## Validation record

The final build passed with size warnings for the initial bundle and two existing stylesheets. All 139 frontend tests and 73 focused backend tests passed. Chrome checks used simulated API responses for selection, expansion, comparison, a slide edit, responsive layout and automated accessibility checks.

Separate live Gemini tests used a fictional planning brand. A specific concept received 89 and a deliberately generic example received 31. A final LinkedIn photo draft passed claim review and scored 71. A three-concept experiment used 3,856 reported tokens and expanding one used another 4,753. A direct draft in a different run used 3,079. The formats and outputs differ. The legacy batch failed validation in the comparison, and one provider request timed out with no usage reported. This sample cannot establish average savings, engagement performance or agreement with independent human editors. Use labelled production examples for that follow-up.
