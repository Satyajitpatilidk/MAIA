---
schema_version: 1
brand_name: "<primary brand name used in posts>"
brand_aliases: []            # other names/handles seen in the material (e.g. parent company, product brand)
industry: "<industry / category>"
platforms_analyzed: []       # e.g. [instagram, linkedin]
sources:                     # one entry per input reviewed
  - type: "<pdf | image | video | text>"
    platform: "<instagram | linkedin | other>"
    description: "<what it contained>"
    items_reviewed: 0
analysis_date: "<YYYY-MM-DD>"
confidence: "<low | medium | high>"   # overall; explain in section 11
status: "draft"              # draft -> approved (only a human may set approved)
---

# Brand Profile: <brand_name>

> Reference file for generating on-brand post ideas. Every claim must be traceable to the reviewed material.
> Mark anything inferred as `[inferred]`, anything unreadable as `[unclear]`, anything not present as `[not found]`.
> Never invent facts, numbers, slogans, colors or engagement figures.

## 1. Identity and positioning
- What the brand sells, to whom, and the promise it makes (one paragraph, in plain words).
- Taglines / recurring slogans (verbatim, with where seen).
- Brand names, product names and handles in use, and any inconsistency between them.

## 2. Audience
| Platform | Who the content seems aimed at | Evidence |
|---|---|---|

## 3. Voice and tone
- Tone dimensions (rate 1-5 each, with one example line): formal-casual, serious-playful, technical-simple, bold-modest.
- Vocabulary the brand uses often; words/phrases it never uses.
- Language(s) used, and any mixing of languages.
- Point of view (we / you / third person) and how it addresses the reader.

## 4. Visual identity
### 4.1 Color palette
| Role | Name | Hex (approx.) | Where seen | Confidence |
|---|---|---|---|---|
| Primary | | | | |
| Secondary | | | | |
| Accent | | | | |
| Background(s) | | | | |
| Text | | | | |
Note: colors read from screenshots or screen recordings are estimates. Say so, and do not sample colors from platform UI (app chrome, buttons, dark mode panels).

### 4.2 Typography
- Heading style (family guess, weight, case, color); body style; any outlier fonts.
### 4.3 Logo
- Where it sits, size, variants, clear-space habits.
### 4.4 Imagery and illustration style
- Photo vs illustration vs AI-generated vs real people; lighting; subject matter; what is consistently absent.
### 4.5 Layout and text-on-image patterns
- Grid, alignment, text pills/overlays, numbering, tags, borders, accent shapes.
### 4.6 Motion (video/reels only)
- Pace, cut length, transitions, text timing, music/audio style if audible.

## 5. Content pillars and recurring formats
| Pillar | What it covers | Typical format | Example posts |
|---|---|---|---|

## 6. Platform playbooks (observed)
### 6.1 LinkedIn
- Post length, structure, first-line pattern, formats (text, document carousel, image, video, poll), CTA patterns, hashtag count and style, posting cadence if visible.
### 6.2 Instagram
- Formats (reel, carousel, static, story), caption structure, hook style, emoji use, hashtag count and style, CTA patterns, cadence if visible.

## 7. Performance observations
| Post | Platform | Format | Visible engagement | Date seen |
|---|---|---|---|---|
- State only what was visible. Compare formats only if there are enough posts, and label small samples as weak evidence.
- Patterns worth testing (clearly labeled `[inferred]`).

## 8. Guardrails
### 8.1 Always
### 8.2 Never
### 8.3 Humor boundary
- How playful the brand may be on each platform (scale 0 = none, 5 = fully comedic) and the hard limits: topics, people, competitors, claims, sensitive events that are off-limits.
### 8.4 Claims and compliance
- Product claims, numbers or comparisons that need a human to confirm before posting.

## 9. Idea-generation seeds
- Product / feature / service glossary (exact names as the brand writes them).
- Customer pain points the brand already speaks to.
- Proof points the brand can use (only those present in the material).
- CTA bank (verbatim patterns seen) and hashtag banks: core, niche, local (verbatim seen).
- Recurring occasions or themes (festivals, events, milestones) visible in the material.

## 10. Inconsistencies and quality issues found
- Conflicting names, colors, fonts, tones or hashtags across posts.
- Production errors (for example leaked formatting symbols in captions, broken text, low-resolution assets).

## 11. Gaps and confidence
- What was not provided (platforms, time range, engagement data, assets).
- Section-by-section confidence and what additional input would raise it.

## 12. Machine-readable summary
```json
{
  "brand_name": "",
  "palette": [{"role": "", "hex": "", "confidence": ""}],
  "typography": {"heading": "", "body": ""},
  "tone_scores": {"formal_casual": 0, "serious_playful": 0, "technical_simple": 0, "bold_modest": 0},
  "pillars": [],
  "humor_boundary": {"linkedin": 0, "instagram": 0, "hard_limits": []},
  "hashtags": {"core": [], "niche": [], "local": []},
  "cta_bank": [],
  "never_do": []
}
```
