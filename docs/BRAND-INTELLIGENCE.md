# Post Recommendations

Open **Post Recommendations** in the workspace sidebar below Opportunity Intelligence. Select a company from the dropdown. The shortcut in Company Contexts opens this page with that company selected. Each company has its own style guide, source selections and history.

Use **Additional content tools** to reopen the earlier source-based workflow and its saved drafts.

## Create and approve a Company Style Guide

1. Open **Company Style Guide**. MISA uses the selected company’s name when you first save a draft or upload material. If the company already has multiple guides, choose one under **Saved style guides**.
2. Choose **Upload .md file** to review a completed [Markdown template](../backend/app/modules/brand_intelligence/prompts/brand_profile_template.md), or **Analyze existing posts** to upload screenshots, images, PDFs, recordings or pasted text. Markdown uploaded through the analysis form is source material.
3. Before uploading artwork, set its post area using normalized left, top, right and bottom coordinates. For an image with a 20% panel on each side, use 0.2,0,0.8,1. Use 0,0,1,1 only for interface-free images. Leave it blank when uncertain. This skips palette sampling while preserving full-frame analysis. Each upload batch shares a crop. Split different layouts into separate batches.
4. Check selected sources and start analysis. Gemini receives selected text, visuals and approximate palette candidates. Review Analysis history for failures, coverage and source references. Audio is excluded.
5. Check the draft against the originals. Include explicit LinkedIn and Instagram scores in section 8.3, for example "LinkedIn: 1" and "Instagram: 2". Mirror hard limits, prohibited actions, pillars, palette and hashtag banks in section 12. Zero means no humor. A zero tone score means unknown. Missing visual evidence permits an empty palette.
6. Save the draft and approve the reviewed version. Approval creates an immutable approved snapshot. Later edits create new drafts. The latest approved snapshot remains active until superseded.

## Generate and review

In **Generate ideas**, choose a platform, a format, a marketing objective and one to four ideas. Photo, carousel and video options describe the creative direction. They do not produce images or video files. Mixed asks for a variety of formats. A specific format allows different angles in the same medium.

- **Idea only** starts with one short concept, including audience, hook, angle, execution outline and next action. Choose **Expand into full post** on a saved concept to develop it.
- **Complete content** goes directly to the draft. Use it when you already know the direction. A full draft requires a pillar and at least three approved hashtags for LinkedIn or five for Instagram.
- **Improve** keeps the angle. **Generate another** requests a new one. Open **Regenerate a section or change format** to edit part of a post or adapt it. Editing a Reel hook also updates its linked opening text. Original versions remain available. Compare and restore a previous version as a separate unapproved draft.
- **Use brief again** restores the objective, platform, format, output depth, count, topic and available sources. Check the evidence before generating again. A guide change requires a fresh brief with the current approved version.

## Automatic quality review

The independent batch reviewer rates six criteria from 0 to 4. The backend applies weights of 25 for audience and objective, 20 for brand fit, 15 each for originality, hook and format execution, and 10 for the next action. It rounds the weighted sum to the nearest whole point. **How this scored** shows the rationale and extracts the cited text from the saved idea. Feedback is optional and never changes the score. Scores estimate creative fit and do not predict engagement.

Concept and draft scores use different expectations. Score changes are shown for revisions with the same stage and rubric. If an assessment is incomplete, the score remains unavailable. Retry the review without rewriting the idea. Saved drafts from before this update may be checked on demand with their current approved guide. A review can consume Gemini tokens.

Generation records the approved version and file hash. Profile review does not grant permission to reuse customer outcomes. Include approved proof from Growth Profile when needed. An independent claim review checks captions, hooks, calls to action and spoken or displayed script lines. Unsupported claims block saving. Internal art direction and creative rationale still require human review.

Review Saved ideas, including profile citations, scripts, risks and claim checks. Approving and copying rechecks evidence. Expand concepts before approval. Approve each complete draft before exporting a set as Markdown or JSON. Valid items remain available if other items fail validation. Nothing is published automatically.

## Limits

Section references establish what the model cited. They cannot prove a creative judgment. Review humor, hook timing, inferred design choices and source accuracy manually. Missing or contradictory information may require an edit before approval or generation. See [operations](BRAND-INTELLIGENCE-OPERATIONS.md).
