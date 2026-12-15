"""Prepare an owner-scoped brief for original, unpublished social post drafts."""
from difflib import SequenceMatcher
import re
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from app.modules.companies.intelligence import RULES

PROMPT = RULES + """
Act as the selected company's social editor. Propose three distinct original posts for the selected
platform and goal, in priority order. Draw on the selected sources across channels. Use company
evidence for our claims. Competitor examples, comparisons and social analyses are inspiration only.
Never copy captions, name rivals in a draft, imply partnerships, disclose internal planning details,
invent results, promise performance or turn a theory into a fact. Where proof is thin, teach a useful
practice or ask a question. Make each hook concrete and avoid generic promotional language.
Give each post a different buyer problem, topic and format. Try a step-by-step checklist, a
specific decision scenario and a diagnostic question. Never repeat the hook or CTA in the caption.
Do not invent first-hand experience, research, percentages, links, demos or offers. Use exactly one
CTA, such as a specific question or invitation to save the post. Never refer to a bio or profile link.
Use brand voice and words to avoid as style constraints only. Only cite customer stories or outcomes
from a source explicitly labeled Approved proof. For any customer reference, outcome, statistic,
testimonial or numerical claim, reproduce one complete sentence from the approved proof detail
verbatim, preserving the subject, dates, units and qualifications. Never use a proof title alone.
For company facts use an exact sentence from company evidence. Otherwise use practical instructions
and open questions without assertions. Avoid numbered lists, use bullets instead. Do not put source IDs in any reader-facing text.
For LinkedIn use a professional perspective and a useful discussion prompt. For Instagram give a
clear visual sequence for a carousel, Reel or still. The caption should be ready for human review.
Each item must have string fields title, format, audience, hook, caption, visual, cta, rationale,
metric and an array source_ids containing exact source keys. Cite at least one own source per post.
Explain in rationale which observation supports the idea. Keep internal reasoning out of public copy.
Return only JSON with an items array. Do not publish anything."""
VERSION = "P8 v5"
FIELDS = ("title", "format", "audience", "hook", "caption", "visual", "cta", "rationale", "metric")


def response_schema(sources):
    properties = {k: {"type": "STRING"} for k in FIELDS}
    properties["source_ids"] = {"type": "ARRAY", "minItems": 1,
                                "items": {"type": "STRING", "enum": list(sources)}}
    return {"type": "OBJECT", "required": ["items"], "properties": {
        "items": {"type": "ARRAY", "maxItems": 3, "items": {
            "type": "OBJECT", "required": list(properties), "properties": properties}}}}



class Brief(BaseModel):
    model_config = ConfigDict(extra="forbid")
    platform: Literal["LinkedIn", "Instagram"]
    goal: str = Field(min_length=1, max_length=600, pattern=r"\S")
    source_ids: list[str] = Field(min_length=1, max_length=80)
    request_id: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9-]{12,64}$")


class CopyDecision(BaseModel):
    approve: bool = Field(default=False, strict=True)


class Feedback(BaseModel):
    verdict: Literal["useful", "revise", "dismiss"]


def similarity(left, right):
    def tokens(value):
        return re.findall(r"\w+", value.casefold())[:160]
    def score(field):
        a, b = tokens(left[field]), tokens(right[field])
        if a == b:
            return 1.0
        overlap = len(set(a) & set(b)) / max(1, len(set(a) | set(b)))
        return max(overlap, SequenceMatcher(None, a, b).ratio())
    return max(score("caption"), score("hook") * .85)


def grade(idea, sources, previous):
    matches = matched_passages(idea, sources)
    checks = {
        "Current company source": any(sources.get(i, {}).get("own") for i in idea["source_ids"]),
        "Evidence checks passed": not check_draft(idea, sources),
        "Distinct from earlier drafts": all(similarity(idea, old) < .78 for old in previous),
        "Concise hook": len(idea["hook"]) <= 110,
        "Focused call to action": len(idea["cta"]) <= 160 and idea["cta"].count("?") <= 1,
    }
    idea["quality"] = {"score": sum(checks.values()) * 20, "review": [k for k,v in checks.items() if not v]}
    if matches:
        idea["matches"] = matches
    else:
        idea.pop("matches", None)



_UNSUPPORTED = re.compile(
    r"\blink\s+in\s+(?:(?:our|the|my|your)\s+)?bio\b|"
    r"\bwe(?:['\u2019]ve| have)?\s+(?:often\s+)?(?:found|seen|noticed|observed|see)\b|"
    r"\b(?:our (?:research|data|study) shows|in our experience)\b|https?://|\[S\d+\]", re.I)


def copy_warning(row, cited):
    copy = " ".join(row[k] for k in ("hook", "caption", "cta"))
    if _UNSUPPORTED.search(copy):
        return "Check the call to action, links and first-hand claims before using this draft."
    for field in ("hook", "caption", "cta"):
        for sentence in sentences(row[field]):
            if not requires_evidence(sentence):
                continue
            if not passage(sentence, cited):
                return ("Customer references, numbers and results need an exact sentence from approved proof."
                        if needs_proof(sentence) else "A company claim needs a matching company passage.")
    return ""


_PROOF = re.compile(
    r"\d|[%$\u20ac\u00a3]|[\u201c\u201d\"]|\b(?:percent|doubled?|tripled?|half|customers?|clients?|"
    r"testimonials?|case stud(?:y|ies)|trusted by|partners? with|endorsed|says?|said|"
    r"saved|grew|increased|improved|boosted|achieved|gained|cut|reduced|decreased|"
    r"received|discounts?|adopted|chose|uses|switched|relies on|implemented|helped|delivered|earned|"
    r"won|certified|award(?:ed)?|guarantee[ds]?)\b", re.I)
_COMPANY = re.compile(r"\b(?:we|our|ours|provides?|offers?|supports?|speciali[sz]es?)\b", re.I)


def sentences(text):
    return [" ".join(part.split()) for part in re.split(r"(?<=[.!?])\s+|[\r\n]+", text) if part.strip()]


def needs_proof(sentence):
    # Ordinary customer-focused questions and instructions need no testimonial.
    if re.match(r"^(?:ask|help|tell|show|teach|invite|what|how|which|when|where|why)\b", sentence, re.I):
        sentence = re.sub(r"\b(?:your|potential|prospective) (?:customers?|clients?)\b", "", sentence, flags=re.I)
    return bool(_PROOF.search(sentence))


def requires_evidence(sentence):
    return needs_proof(sentence) or bool(_COMPANY.search(sentence))


FACT_GROUPS = {"Company profile", "Offerings", "Reviewed website", "Website checks",
               "Collected pages", "Deeper company passages"}


def passage(sentence, cited):
    for source in cited:
        if not source["own"]:
            continue
        group = source.get("group")
        text = source["text"]
        if group == "Approved proof":
            text = text.removeprefix(source["label"] + " ")
            if text == source["label"]:
                continue
        elif needs_proof(sentence) or group not in FACT_GROUPS:
            continue
        if sentence in sentences(text):
            return source
    return None


def matched_passages(idea, sources):
    matches = []
    ids = [key for key in idea["source_ids"] if key in sources]
    cited = [sources[key] for key in ids]
    for field in ("hook", "caption", "cta"):
        for sentence in sentences(idea[field]):
            if requires_evidence(sentence):
                source = passage(sentence, cited)
                if source:
                    matches.append(dict(field=field, text=sentence, source_id=ids[cited.index(source)]))
    return matches


def check_draft(idea, sources):
    if any(key not in sources for key in idea["source_ids"]):
        return "A source changed or permission was withdrawn. Generate a new draft with current evidence."
    if "claims" in idea:
        lines = [(field, text) for field in ("hook", "caption", "cta") for text in sentences(idea[field])]
        if lines != [(c["field"], c["text"]) for c in idea["claims"]]:
            return "The draft has changed since verification. Generate a new draft."
        for claim in idea["claims"]:
            if claim["status"] == "OPINION" and not requires_evidence(claim["text"]):
                continue
            ref = claim.get("source_id")
            if (claim["status"] != "VERIFIED" or ref not in idea["source_ids"]
                    or not passage(" ".join(claim.get("quote", "").split()), [sources[ref]])):
                return "Claim verification is no longer valid. Generate a new draft."
    return copy_warning(idea, [sources[key] for key in idea["source_ids"]])


def validate_posts(rows, sources, *, for_review=False):
    avoid = [term.strip() for s in sources.values()
             if s.get("group") == "Growth profile" and s["label"] == "words to avoid"
             for term in s["text"].split(";") if term.strip()]
    posts = []
    issues = set()
    seen = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        if any(not isinstance(row.get(k), str) or not row[k].strip() or len(row[k]) > 4000 for k in FIELDS):
            continue
        ids = row.get("source_ids")
        if not isinstance(ids, list) or not ids or len(ids) > 80 or any(
                not isinstance(i, str) or i not in sources for i in ids):
            continue
        if not any(sources[i]["own"] for i in ids):
            continue
        cited = [sources[i] for i in ids]
        warning = copy_warning(row, cited)
        if warning and not for_review:
            issues.add(warning)
            continue
        copy = " ".join(row[k] for k in ("hook", "caption", "cta"))
        if any(re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", copy, re.I) for term in avoid):
            issues.add("A draft used terms on your exclusion list.")
            continue
        identity = " ".join(row["caption"].casefold().split())
        if identity in seen:
            continue
        posts.append(dict(**{k: row[k].strip() for k in FIELDS}, source_ids=list(dict.fromkeys(ids))))
        seen.add(identity)
        if len(posts) == 3:
            break
    if not posts:
        message = " ".join(sorted(issues)) or "Gemini returned no complete draft with valid company references."
        raise HTTPException(422, f"No new drafts saved. {message} Try a more specific goal or additional evidence.")
    return posts
