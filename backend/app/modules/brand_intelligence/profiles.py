"""Validate brand documents and select complete sections in priority order."""

import re, datetime, json
from pathlib import Path
import yaml
from pydantic import BaseModel, ConfigDict, Field
from typing import Literal, Annotated
from app.core.config import get_settings


def prompt(name):
    return (
        (Path(__file__).parent / "prompts" / (name + ".md")).read_text("utf8").strip()
    )


TEMPLATE = prompt("brand_profile_template")
HEAD = r"^#{2,3} [^\n]+"
Score = Annotated[int, Field(ge=0, le=5)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class Source(Strict):
    type: Literal["image", "video", "text", "pdf"]
    platform: Literal["instagram", "linkedin", "other"]
    description: str
    items_reviewed: int = Field(ge=0)


class Header(Strict):
    schema_version: Literal[1]
    brand_name: str = Field(min_length=1)
    brand_aliases: list[str]
    industry: str
    platforms_analyzed: list[str]
    sources: list[Source] = Field(min_length=1)
    analysis_date: str
    confidence: Literal["low", "medium", "high"]
    status: Literal["draft", "approved"]


class Color(Strict):
    role: str
    hex: str = Field(pattern="^#[0-9a-fA-F]{6}$")
    confidence: str


class Humor(Strict):
    linkedin: Score
    instagram: Score
    hard_limits: list[str]


class Summary(Strict):
    brand_name: str
    palette: list[Color]
    typography: dict[Literal["heading", "body"], str]
    tone_scores: dict[
        Literal["formal_casual", "serious_playful", "technical_simple", "bold_modest"],
        Score,
    ]
    pillars: list[str]
    humor_boundary: Humor
    hashtags: dict[Literal["core", "niche", "local"], list[str]]
    cta_bank: list[str]
    never_do: list[str]


def require(ok, message):
    if not ok:
        raise ValueError(message)


def parse(md, status="draft"):
    md = md.replace("\r\n", "\n").strip()
    require(
        len(md) <= 200000 and md.startswith("---\n") and "\n---\n" in md,
        "Missing YAML front matter or oversized profile.",
    )
    front, body = md[4:].split("\n---\n", 1)
    # Refuse YAML aliases and repeated front matter keys.
    try:
        require(
            not any(
                isinstance(t, (yaml.tokens.AnchorToken, yaml.tokens.AliasToken))
                for t in yaml.scan(front)
            ),
            "Aliases unsupported",
        )
        data = yaml.safe_load(front)
        require(
            len(yaml.compose(front, Loader=yaml.SafeLoader).value) == len(data),
            "Duplicate field",
        )
        h = Header.model_validate(data)
        datetime.date.fromisoformat(h.analysis_date)
    except Exception:
        raise ValueError(
            "Check front matter, source entries and quoted analysis date."
        ) from None
    require(h.status == status, "Expected status " + status)
    require(
        body.strip().startswith("# Brand Profile: " + h.brand_name + "\n"),
        "Profile title must match brand_name.",
    )
    require(
        re.findall(HEAD, body, re.M) == re.findall(HEAD, TEMPLATE, re.M),
        "Use all template headings in order, including subsections.",
    )
    parts = re.split(r"(?=^## \d+\.)", body, flags=re.M)[1:]
    require(
        all(p.partition("\n")[2].strip() for p in parts),
        "Fill every section or mark missing information.",
    )
    match = re.fullmatch(
        r"## 12\. Machine-readable summary\s*\x60{3}json\s*(\{.*\})\s*\x60{3}",
        parts[-1],
        re.S,
    )
    require(match, "Section 12 needs one fenced JSON object.")
    try:
        s = Summary.model_validate_json(match[1])
    except ValueError:
        raise ValueError(
            "Invalid summary JSON, hex value, score or humor boundary."
        ) from None
    require(
        s.brand_name == h.brand_name
        and len(s.typography) == 2
        and len(s.tone_scores) == 4
        and len(s.hashtags) == 3,
        "Incomplete summary or brand mismatch.",
    )
    # Do not misread hashtags outside the palette table as color values.
    palette = parts[3].split("### 4.2")[0]
    require(
        all(
            re.fullmatch(r"#[a-fA-F0-9]{6}", token)
            for token in re.findall(r"#\w+", palette)
        ),
        "Use #RRGGBB palette values.",
    )
    require(
        not s.palette or "approx" in palette.lower(),
        "Label palette colors approximate.",
    )
    colors = set(re.findall(r"#[A-F0-9]{6}\b", palette.upper()))
    require(
        colors == {c.hex.upper() for c in s.palette},
        "Palette in section 4 must match section 12.",
    )
    return h, s, {i + 1: p.strip() for i, p in enumerate(parts)}


def approvable(s, parts):
    # Require explicit human-readable safety limits before generation.
    limits = parts[8].split("### 8.3")[1].split("### 8.4")[0]
    for platform in ("linkedin", "instagram"):
        values = re.findall(platform + r"\s*[:|=-]\s*(\d+)", limits, re.I)
        require(
            values == [str(getattr(s.humor_boundary, platform))],
            f"Confirm {platform}: N in 8.3 to match section 12.",
        )
    for i, items in [
        (8, s.humor_boundary.hard_limits + s.never_do),
        (5, s.pillars),
        (9, sum(s.hashtags.values(), [])),
    ]:
        require(
            all(x.strip() and x in parts[i] for x in items),
            f"Section {i} must include its summary entries.",
        )


def context(parts):
    remaining = get_settings().BRAND_CONTEXT
    selected = {}
    for i in [12, 8, 3, 4, 5, 6, 9, 1, 2, 7, 10, 11]:
        if len(parts[i]) <= remaining:
            selected[str(i)] = parts[i]
            remaining -= len(parts[i])
        elif i in (12, 8):
            raise ValueError("Required guardrails exceed the profile context limit.")
    return selected
