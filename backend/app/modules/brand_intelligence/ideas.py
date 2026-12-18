"""Strict Appendix D validation and platform strategies."""

import json, re, emoji
from typing import Annotated, Literal
from pydantic import Field
from .profiles import Strict, require, prompt, context
from .providers import validated
from app.modules.companies import post_recommendations as posts

Text = Annotated[str, Field(min_length=1, max_length=4000)]


class Beat(Strict):
    n: int
    on_screen_text: str
    visual: Text
    voice_or_action: str


class Visual(Strict):
    palette_roles: list[Text]
    layout: Text
    imagery: Text
    text_overlay: str
    motion: str | None


class Fit(Strict):
    profile_sections_used: list[Text] = Field(min_length=1)
    checks_passed: list[str]
    risks: list[str]


class Idea(Strict):
    id: Text
    platform: Literal["linkedin", "instagram"]
    format: Text
    pillar: Text = Field(max_length=250)
    title: Text = Field(max_length=500)
    hook: Text
    concept: Text
    script_or_slides: list[Beat] = Field(max_length=30)
    caption: Text
    hashtags: list[Text]
    cta: Text
    visual_direction: Visual
    humor_level: int | None
    comedic_device: Text | None
    evidence_needed: list[Text]
    brand_fit: Fit
    why_it_works: Text


class LinkedIn:
    template = "linkedin_ideas_v1"
    formats = ("text", "document_carousel", "poll", "case_snippet", "static", "video")
    minimum, maximum = 3, 5

    @staticmethod
    def check(i, s):
        require(
            i.humor_level is None and i.comedic_device is None and len(i.hook.splitlines()) <= 2,
            "Invalid LinkedIn style.",
        )
        require(emoji.emoji_count(i.hook + i.caption + i.cta) <= 2, "Too many emojis.")
        require(
            not re.search(r"\b(lmao|rofl|lol|bruh)\b", i.hook + " " + i.caption, re.I),
            "Use professional wording.",
        )


class Instagram:
    template = "instagram_ideas_v1"
    formats = ("reel", "carousel", "static", "story")
    minimum, maximum = 5, 10

    @staticmethod
    def check(i, s):
        require(
            i.humor_level is not None and 0 <= i.humor_level <= s.humor_boundary.instagram,
            "Humor exceeds brand boundary.",
        )
        require(bool(i.comedic_device) == bool(i.humor_level), "Invalid comedic device.")
        require(len(i.hook.splitlines()) == 1, "Use a single opening line.")
        if i.format == "reel":
            beat = i.script_or_slides[0]
            require(
                len(i.hook) <= 90 and i.hook in (beat.on_screen_text, beat.voice_or_action),
                "Open with the hook.",
            )


STRATEGIES = {"linkedin": LinkedIn, "instagram": Instagram}


def public(i):
    # Include all spoken and on-screen script lines in evidence checks.
    return dict(
        hook=i["hook"],
        caption="\n".join(
            [i["caption"]]
            + [
                b[k]
                for b in i["script_or_slides"]
                for k in ("on_screen_text", "voice_or_action")
                if b[k]
            ]
        ),
        cta=i["cta"],
    )


def validate(raw, platform, count, s, sections, previous, requested="mixed"):
    items = json.loads(raw)
    require(isinstance(items, list) and len(items) == count, "Incorrect idea count.")
    strategy = STRATEGIES[platform]
    refs = {m for p in sections.values() for m in re.findall(r"^#{2,3} (\d+(?:\.\d+)?)", p, re.M)}
    bank = set(sum(s.hashtags.values(), []))
    result = []
    for row in items:
        i = Idea.model_validate(row)
        require(
            i.platform == platform
            and i.format in strategy.formats
            and requested in ("mixed", i.format)
            and i.pillar in s.pillars,
            "Invalid platform, format or pillar.",
        )
        require(set(i.brand_fit.profile_sections_used) <= refs, "Invalid reference.")
        require(
            set(i.visual_direction.palette_roles) <= {c.role for c in s.palette},
            "Unknown palette role.",
        )
        require(
            strategy.minimum <= len(i.hashtags) <= strategy.maximum
            and len(set(i.hashtags)) == len(i.hashtags)
            and set(i.hashtags) <= bank
            and all(re.fullmatch(r"#\w+", t) for t in i.hashtags),
            "Invalid hashtag bank.",
        )
        require(
            not re.search(
                r"\*\*|__|^\s*[#>\x60]|\[.*?\]\(",
                "\n".join((i.hook, i.caption, i.cta)),
                re.M,
            ),
            "Use plain text.",
        )
        require(
            not re.search(r"(?:^|\s)#\w+", i.caption),
            "Put hashtags in the hashtag array.",
        )
        require(i.hook not in i.caption and i.cta not in i.caption, "Separate hook and CTA.")
        beats = i.script_or_slides
        if i.format in ("reel", "story", "carousel", "document_carousel", "video"):
            require(len(beats) >= 2, "Missing script.")
        require(all(b.n == n for n, b in enumerate(beats, 1)), "Invalid beat sequence.")
        strategy.check(i, s)
        idea = i.model_dump()
        creative = json.dumps(
            {k: v for k, v in idea.items() if k not in ("brand_fit", "why_it_works")},
            ensure_ascii=False,
        ).casefold()
        require(
            not any(
                t.strip() and t.casefold() in creative
                for t in s.humor_boundary.hard_limits + s.never_do
            ),
            "Prohibited content.",
        )
        require(
            all("[DATA NEEDED]" in x for x in i.evidence_needed),
            "Mark missing evidence.",
        )
        for old in result + previous:
            if beats and old.get("script_or_slides"):
                require(
                    beats[0].visual.casefold() != old["script_or_slides"][0]["visual"].casefold(),
                    "Repeated opening scene.",
                )
            require(
                posts.similarity(idea, dict(old, caption=old.get("caption", old["concept"]))) < 0.78
                and old["concept"].casefold() != i.concept.casefold(),
                "Repeated idea.",
            )
        if platform == "instagram":
            require(
                all(
                    (requested != "mixed" or old["format"] != i.format)
                    and (not i.comedic_device or old["comedic_device"] != i.comedic_device)
                    for old in result
                ),
                "Vary formats and devices.",
            )
        result.append(idea)
    return result


def generate(adapter, body, s, parts, sources, previous):
    strategy = STRATEGIES[body.platform]
    sections = context(parts)
    require(
        s.pillars and len(set(sum(s.hashtags.values(), []))) >= strategy.minimum,
        "Add a pillar and enough approved hashtags to the profile.",
    )
    data = dict(
        platform=body.platform,
        count=body.count,
        topic=body.topic,
        profile=sections,
        evidence=sources,
        avoid=[r["title"] for r in previous[:12]],
    )
    system = (
        prompt(strategy.template)
        + "\nReturn exactly count items. Use exact pillar, palette role and hashtag strings, empty palette_roles if absent. No customer claims or numbers without an exact approved proof sentence. For reels put the exact hook in first on_screen_text. Use at least two beats for scripts and slides. Omit unsupported facts. Avoid all listed prior angles."
    )
    return validated(
        adapter,
        system,
        data,
        [],
        True,
        lambda raw: validate(raw, body.platform, body.count, s, sections, previous),
    )


def markdown(item, copy_text):
    """Produce a writer and designer handoff without exporting internal checks."""
    lines = [
        "# " + item["title"],
        item["platform"] + " / " + item["format"] + " / " + item["pillar"],
        item["concept"],
        "## Post",
        copy_text,
    ]
    if item["script_or_slides"]:
        lines.append("## Script or slides")
        for b in item["script_or_slides"]:
            lines.extend(
                [
                    f"### {b['n']}. {b['on_screen_text']}",
                    b["visual"],
                    b["voice_or_action"],
                ]
            )
    lines.append("## Visual direction")
    for k, value in item["visual_direction"].items():
        if value:
            lines.append(
                "**"
                + k.replace("_", " ").title()
                + "**  \n"
                + (", ".join(value) if isinstance(value, list) else value)
            )
    lines.extend(
        [
            "## Brand fit",
            item["why_it_works"],
            "Profile sections " + ", ".join(item["brand_fit"]["profile_sections_used"]),
            *item["brand_fit"]["risks"],
        ]
    )
    return "\n\n".join(lines)
