"""Read current, owner-scoped evidence from the original stores without copying permissions."""
from hashlib import sha256
import json
import time
import sqlite3

from sqlalchemy import select
from fastapi import HTTPException
from app.modules.competitors import linkedin_store

from app.db.revision13.models import (
    AudienceSegment, CompanyContext, CompanyOffering, CompanySourceCheck, CompanyWebsiteSource, Competitor,
    CompetitorLinkedInAnalysis, ResearchFinding, ResearchJob,
)
from app.modules.companies.intelligence import PROFILE, reviewed
from app.modules.competitors.explorer import canonical, store, store_path
from app.modules.competitors.service import normalize_url_and_hash


def storage_key(row):
    prefix = "own:" if isinstance(row, CompanyContext) else ""
    return f"{row.owner_user_id}/{prefix}{row.id}/{row.website or ''}"


def fresh_page(key, url, approved_at, *, max_age=86400):
    """Read a version only after the caller has verified current scope and URL approval."""
    if not key or not approved_at or not store_path().is_file():
        return None
    exact = canonical(url, url)
    if not exact or url not in (exact, exact.removesuffix("/")):
        return None
    try:
        with store(key) as (state, local):
            page = state["pages"].get(exact)
            if not page or page["status"] != "Collected" or not page["versions"]:
                return None
            latest = page["versions"][0]
            if not 0 <= time.time() - latest["at"] <= max_age or latest["at"] < approved_at:
                return None
            if latest["provider"] in ("FAKE", "DETERMINISTIC_FAKE", "SIMULATED"):
                return None
            row = local.execute("SELECT content FROM versions WHERE key=? AND id=?", (key,latest["id"])).fetchone()
            if row and row[0] and sha256(row[0].encode()).hexdigest() == latest["hash"]:
                return dict(content=row[0], title=latest["title"], provider=latest["provider"],
                            version=latest["id"], collected=latest["at"])
    except (sqlite3.Error, KeyError, ValueError, OSError):
        return None
    return None


def passages(text, limit=1200):
    """Split near sentence boundaries and keep every full word where possible."""
    text = text.strip()
    while len(text) > limit:
        end = max(text.rfind(mark, limit // 2, limit) for mark in (". ", "! ", "? ", "\n"))
        if end < 0:
            end = text.rfind(" ", limit // 2, limit)
        end = end + 1 if end >= 0 else limit
        yield text[:end].strip()
        text = text[end:].lstrip()
    if text:
        yield text


def catalog(db, context, approved_urls):
    owner = context.owner_user_id
    scope = dict(owner_user_id=owner, company_context_id=context.id)
    groups = {}
    notes = []

    def add(group, label, text, own=False, url="", private=False):
        if not isinstance(text, str) or not text.strip():
            return
        if group.startswith("Deeper ") and len(groups.get(group, {})) >= 160:
            note = f"{group} limited to 160 excerpts. Narrow your research before drafting."
            if note not in notes:
                notes.append(note)
            return
        source = dict(group=group, label=label[:280], text=text.strip()[:1200],
                      own=own, url=url, private=private)
        token = sha256(json.dumps(source, sort_keys=True).encode()).hexdigest()[:24]
        groups.setdefault(group, {})[token] = source

    def page_sources(group, label, content, own, url, private=True):
        if not content:
            return
        # Preserve IDs for existing drafts. Extra passages always require explicit selection.
        add(group, label, content, own, url, private)
        if len(content.strip()) <= 1200:
            return
        for index, part in enumerate(passages(content[:24000]), 1):
            if index == 1:
                continue
            add("Deeper company passages" if own else "Deeper competitor passages",
                f"{label[:240]} / passage {index}", part, own, url, private=True)

    for field in ("industry", "description"):
        add("Company profile", field, getattr(context, field), True, private=True)
    for field in sorted(PROFILE):
        add("Company profile", field.replace("_", " "), (context.profile or {}).get(field), True, private=True)
    growth = (context.profile or {}).get("growth") or {}
    for field in ("ideal_customer", "target_industries", "target_regions", "company_size", "buyer_roles",
                  "customer_problems", "why_we_win", "offers", "brand_voice", "words_to_avoid"):
        value = growth.get(field)
        if isinstance(value, list):
            value = "; ".join(x for x in value if isinstance(x, str))
        add("Growth profile", field.replace("_", " "), value, True, private=True)
    for proof in growth.get("proof") or []:
        if proof.get("permission_granted") is True:
            add("Approved proof", proof["title"], proof["title"]+" "+(proof.get("detail") or ""),
                True, proof.get("url") or "", private=True)
    for model in (CompanyOffering, AudienceSegment):
        for record in db.scalars(select(model).filter_by(**scope).order_by(model.name).limit(50)):
            offering = isinstance(record, CompanyOffering)
            detail = record.description if offering else " / ".join(filter(None, [
                record.customer_type, record.industry, record.needs,
                ", ".join(record.target_roles or []), ", ".join(record.buying_factors or [])]))
            add("Offerings" if offering else "Audience", record.name,
                record.name + " " + (detail or ""), True, private=True)

    seen = set()
    checks = db.execute(select(CompanySourceCheck, CompanyWebsiteSource).join(
        CompanyWebsiteSource, CompanyWebsiteSource.id == CompanySourceCheck.website_source_id
    ).where(CompanySourceCheck.company_context_id == context.id, CompanySourceCheck.owner_user_id == owner,
            CompanyWebsiteSource.owner_user_id == owner, CompanyWebsiteSource.company_context_id == context.id,
            CompanyWebsiteSource.approval_user_id == owner, CompanyWebsiteSource.status != "REVOKED",
            CompanySourceCheck.status.in_(["HEALTHY", "AVAILABLE", "PARTIAL"]),
            CompanySourceCheck.content_text.is_not(None)
    ).order_by(CompanySourceCheck.checked_at.desc()).limit(100))
    for check, source in checks:
        if source.id not in seen and check.adapter_mode not in ("FAKE", "DETERMINISTIC_FAKE", "SIMULATED"):
            page_sources("Website checks", check.page_title or source.source_url, check.content_text, True, source.source_url, False)
            seen.add(source.id)

    rivals = {r.id: r for r in db.scalars(select(Competitor).filter_by(
        **scope, approval_status="APPROVED", is_simulated=False).order_by(Competitor.name))}
    versions = set()
    comparisons = []
    for company in [context, *rivals.values()]:
        own = company is context
        # Match the Explorer's exact company URLs and normalized competitor URLs.
        url_key = str if own else lambda url: normalize_url_and_hash(url)[0]
        allowed = {url_key(url) for url in approved_urls(db, company)}
        with store(storage_key(company)) as (state, local):
            if own:
                comparisons = [i for r in state["reports"] if r["mode"] == "compare" for i in r["items"]]
            for fact in reviewed(state):
                if url_key(fact["url"]) not in allowed:
                    continue
                versions.add((company.name, fact["version"], fact["quote"]))
                add("Reviewed website" if own else "Competitor evidence",
                    company.name + " / " + fact["field"], fact["quote"], own, fact["url"])
            pages = sorted((p for p in state["pages"].values() if p["versions"] and url_key(p["url"]) in allowed),
                           key=lambda p: p["versions"][0]["at"], reverse=True)
            for page in pages[:50]:
                content = local.execute("SELECT content FROM versions WHERE key=? AND id=?",
                    (storage_key(company), page["versions"][0]["id"])).fetchone()
                if content:
                    page_sources("Collected pages" if own else "Competitor pages",
                        company.name+" / "+page["label"], content[0], own, page["url"], private=True)
    for item in comparisons:
        if all((f["company"], f["version"], f["quote"]) in versions for f in (item["own"], item["rival"])):
            add("Comparisons", item["rival"]["company"], item["insight"], private=True)

    if rivals:
        try:
            with linkedin_store.history(db) as history:
                results = history.scalars(linkedin_store.visible().where(
                    CompetitorLinkedInAnalysis.owner_user_id == owner,
                    CompetitorLinkedInAnalysis.competitor_id.in_(rivals.keys()),
                    CompetitorLinkedInAnalysis.status == "COMPLETED"
                ).order_by(CompetitorLinkedInAnalysis.created_at.desc()).limit(30))
                for row in results:
                    add("LinkedIn analysis", rivals[row.competitor_id].name, row.result, private=True)
        except HTTPException as error:
            if error.status_code != 503:
                raise
            notes.append("LinkedIn analysis storage is unavailable here. Other sources are available.")
    for finding, job in db.execute(select(ResearchFinding, ResearchJob).join(
        ResearchJob, ResearchJob.id == ResearchFinding.research_job_id
    ).where(ResearchJob.owner_user_id == owner, ResearchJob.company_context_id == context.id,
            ResearchFinding.owner_user_id == owner, ResearchFinding.is_simulated.is_(False),
            ResearchFinding.review_status == "ACCEPTED"
    ).order_by(ResearchFinding.created_at.desc()).limit(60)):
        if finding.competitor_id and finding.competitor_id not in rivals:
            continue
        social = (job.context_snapshot or {}).get("instagram_collection") or "instagram" in finding.category.lower()
        add("Instagram research" if social else "Reviewed research", finding.title, finding.summary, private=True)

    sources = {key: val for group in groups.values() for key, val in group.items()}
    return sources, notes
