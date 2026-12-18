"""Lossless free-text section editor using the original guide validator."""
import re
import json
import yaml
from datetime import date
from .profiles import TEMPLATE, parse, approvable, Summary
from .service import status


def split(md):
    return re.split(r"^##+ .+?\n", md, flags=re.M)


def render(md, v):
    if md:
        head, s, _ = parse(status(md, "draft"))
        header = head.model_dump()
        obj = s.model_dump()
    else:
        header = dict(schema_version=1, brand_name="", brand_aliases=[], industry="", platforms_analyzed=[], sources=[dict(
            type="text", platform="other", description="User questionnaire", items_reviewed=1)], analysis_date=date.today().isoformat(), confidence="low", status="draft")
        obj = json.loads(TEMPLATE.split("```json")[1].split("```")[0])
        obj["palette"] = []
    parts = split(md or TEMPLATE)
    titles = re.findall(r"^##+ .+$", TEMPLATE, re.M)
    if v is None:
        return dict(name=header["brand_name"], industry=header["industry"], sections=[x.strip() if md else "" for x in parts[1:-1]], titles=titles[:-1], colors=", ".join(p["hex"] for p in obj["palette"]), fonts=obj["typography"], tone=obj["tone_scores"], linkedin=obj["humor_boundary"]["linkedin"], instagram=obj["humor_boundary"]["instagram"], limits=", ".join(obj["humor_boundary"]["hard_limits"]), pillars=", ".join(obj["pillars"]), never=", ".join(obj["never_do"]), cta=", ".join(obj["cta_bank"]), **{k: ", ".join(tags) for k, tags in obj["hashtags"].items()})

    def items(key):
        return list(dict.fromkeys(x.strip() for x in v[key].split(",") if x.strip()))

    def tags(key):
        result = ["#"+x.lstrip("#") for x in items(key)]
        if any(not re.fullmatch(r"#\w+", x) for x in result):
            raise ValueError()
        return list(dict.fromkeys(result))
    name = v["name"].strip()
    if not name or not v["industry"].strip() or not items("pillars") or not v["sections"][1].strip():
        raise ValueError()
    header.update(brand_name=name, industry=v["industry"], analysis_date=date.today().isoformat())
    old = {p["hex"]: p for p in obj["palette"]}
    s = Summary(brand_name=name, palette=[old.get(x, dict(role="Custom", hex=x, confidence="user-defined")) for x in items("colors")], typography=v["fonts"], tone_scores=v["tone"], pillars=items(
        "pillars"), humor_boundary=dict(linkedin=v["linkedin"], instagram=v["instagram"], hard_limits=items("limits")), hashtags={k: tags(k) for k in ("core", "local", "niche")}, cta_bank=items("cta"), never_do=items("never"))
    intro = parts[0].split("# Brand Profile: ", 1)[1].partition("\n")[2].strip() if md else ""
    result = "---\n"+yaml.safe_dump(header, allow_unicode=True,
                                    sort_keys=False)+"---\n\n# Brand Profile: "+name+"\n"+intro+"\n"
    for title, raw in zip(titles[:-1], v["sections"], strict=True):
        text = raw.strip()
        append = []
        if "4.1 " in title:
            text = re.sub(r"#[0-9a-fA-F]{6}\b", lambda m: m[0] if m[0]
                          in items("colors") else "[removed]", text)
            append = ["Approximate palette"]+items("colors")
        if "## 5." in title:
            append = s.pillars
        if "8.2 " in title:
            append = s.never_do
        if "8.3 " in title:
            text = re.sub(r"(?i)(linkedin|instagram)\s*[:|=-]\s*\d+", "", text)
            append = ["LinkedIn: "+str(v["linkedin"]), "Instagram: " +
                      str(v["instagram"])]+items("limits")
        if "## 9." in title:
            append = sum(s.hashtags.values(), [])+s.cta_bank
        text += "".join("\n- "+x for x in append if x not in text)
        result += "\n"+title+"\n"+(text.strip() or "[not found]")+"\n"
    result += "\n"+titles[-1]+"\n```json\n"+s.model_dump_json(indent=2)+"\n```\n"
    _, summary, sections = parse(result)
    approvable(summary, sections)
    return {"markdown": result}
