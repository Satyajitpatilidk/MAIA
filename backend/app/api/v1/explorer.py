"""Owner-only website exploration and evidence review."""
import hashlib
import json
from fastapi import Request
from app.modules.companies.service import load_context, append_revision, require_context_feature
from app.db.revision13.models import CompanyWebsiteSource, CompanyOffering
from app.api.v1.company_contexts import _audit as audit_context
from app.modules.companies import claim_review, evidence, intelligence, post_recommendations as posts
from app.modules.research.service import require_research_feature
import time
import sqlite3
import logging
from contextlib import closing
from threading import Event, Thread
from contextlib import asynccontextmanager
from app.modules.competitors.explorer import store_path, analysis_model
import uuid
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.competitors import _audit
from app.api.v1.competitor_schemas import SourceUrlApprovalCreate
from app.api.v1.discovery import record_crawl_approval
from app.api.v1.deps import CurrentUserAccount
from app.db.session import get_db, session_scope
from app.db.revision13.models import CompanyContext, Competitor, CompetitorEvidence, SourceUrlApproval, UserAccount
from app.modules.competitors.service import load_competitor_for_write, normalize_url_and_hash, require_competitor_feature
from app.modules.competitors.explorer import canonical, collect, gemini, queue, store

router = APIRouter(tags=["Website intelligence"])


PROFILE_FIELDS = intelligence.PROFILE
OFFERING_FIELDS = intelligence.OFFERINGS
EVIDENCE_FIELDS = intelligence.EVIDENCE


class Batch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    urls: list[str] = Field(min_length=1, max_length=10)
    approve: Literal[True]
    refresh: bool = False
    safe_http: bool = False


class Schedule(BaseModel):
    url: str
    days: Literal[0, 1, 7, 30]


class Research(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["recommend", "analyze", "changes", "gaps"]

    urls: list[str] = Field(min_length=1, max_length=100)
    goal: str = Field(min_length=1, max_length=1500, pattern=r"\S")


class Comparison(BaseModel):
    competitor_ids: list[uuid.UUID] = Field(min_length=1, max_length=5)
    goal: str = Field(min_length=1, max_length=1500, pattern=r"\S")


storage_key = evidence.storage_key


def workspace(request: Request, actor: CurrentUserAccount, db: Session = Depends(get_db)):
    if "context_id" in request.path_params:
        row = db.get(CompanyContext, request.path_params["context_id"])
        if not row or row.owner_user_id != actor.id:
            raise HTTPException(404, "Company Context not found.")
        require_context_feature(db, actor, "read")
        return row, storage_key(row)
    row = db.get(Competitor, request.path_params["competitor_id"])
    if not row or row.owner_user_id != actor.id or row.approval_status not in (None, "APPROVED"):
        raise HTTPException(404, "Approved competitor not found.")
    require_competitor_feature(db, actor, "read")
    return row, storage_key(row)


def manage(db, row, actor):
    check = require_context_feature if isinstance(row, CompanyContext) else require_competitor_feature
    check(db, actor, "manage")


def approved_urls(db, row):
    if isinstance(row, CompanyContext):
        return list(db.scalars(select(CompanyWebsiteSource.source_url).filter_by(
            owner_user_id=row.owner_user_id, company_context_id=row.id, approval_user_id=row.owner_user_id
        ).where(CompanyWebsiteSource.status != "REVOKED")))
    return [a.url for a in approvals(db, row)]


def approved(db, row, url):
    if isinstance(row, CompanyContext):
        return url in approved_urls(db, row)
    return normalize_url_and_hash(url)[1] in {a.url_hash for a in approvals(db, row)}


def approve_company_pages(db, row, actor, urls):
    existing = set(approved_urls(db, row))
    new = [url for url in urls if url not in existing]
    if new:
        require_context_feature(db, actor, "source.add")
    for url in new:
        digest = hashlib.sha256(url.encode()).hexdigest()
        if db.scalar(select(CompanyWebsiteSource.id).filter_by(company_context_id=row.id, source_url_hash=digest)):
            raise HTTPException(409, "Review this existing source in Company Contexts.")
        source = CompanyWebsiteSource(owner_user_id=actor.id, company_context_id=row.id, source_url=url,
                                      source_url_hash=digest, approval_user_id=actor.id)
        db.add(source)
        db.flush()
        audit_context(db, actor, row, "company_context.website_source_approved", "website_source",
                      source.id, {"source_url": url})
    if new:
        append_revision(db, row, actor, changed_fields=["website_sources"], summary="Approved Explorer pages")


def approvals(db, row):
    return db.scalars(select(SourceUrlApproval).filter_by(
        owner_user_id=row.owner_user_id, competitor_id=row.id, scope="COMPETITOR_CRAWL", status="APPROVED"
    )).all()


@router.get("")
def overview(scope=Depends(workspace), db: Session = Depends(get_db)):
    row, key = scope
    with store(key) as (state, _):
        for report in state["reports"]:
            if report["mode"] == "analyze":
                for item in report["items"]:
                    item["stale"] = not intelligence.current(state, item)
        return {**state, "pages": list(state["pages"].values()), "website": row.website,
                "name": row.name, "industry": row.industry, "profile": row.profile or {},
                "approved": approved_urls(db, row), "version": getattr(row, "version", None),
                "kind": "OWN_COMPANY" if isinstance(row, CompanyContext) else "COMPETITOR",
                "coverage": intelligence.coverage(state)}


@router.get("/versions/{version}")
def version_content(version: uuid.UUID, scope=Depends(workspace)):
    _, key = scope
    with store(key) as (_, local):
        row = local.execute("SELECT content FROM versions WHERE key=? AND id=?", (key, version.hex)).fetchone()
        if not row:
            raise HTTPException(404, "Page version not found.")
        return {"content": row[0]}


def run_batch(owner, competitor, key, batch, urls, safe_http, scheduled=False):
    def authorize(url):
        with session_scope() as db:
            actor = db.get(UserAccount, owner)
            if not actor or not actor.is_active:
                raise HTTPException(403, "Account unavailable.")
            own = key.split("/", 2)[1].startswith("own:")
            row = (load_context(db, competitor, actor, write=True) if own
                   else load_competitor_for_write(db, competitor, actor))
            gate = require_context_feature if own else require_competitor_feature
            gate(db, actor, "website.collect")
            if scheduled:
                gate(db, actor, "website.schedule")
                with store(key) as (state, _):
                    if not state["pages"].get(url, {}).get("monitor"):
                        raise HTTPException(409, "Monitoring stopped.")
            if (key != storage_key(row) or (not own and row.approval_status not in (None, "APPROVED"))
                    or not approved(db, row, url)):
                raise HTTPException(403, "Website or approval changed. Review the URL again.")
    collect(key, batch, urls, authorize, safe_http, scheduled)


@router.post("/batches", status_code=202)
def start(body: Batch, actor: CurrentUserAccount, tasks: BackgroundTasks,
          scope=Depends(workspace), db: Session = Depends(get_db)):
    row, key = scope
    manage(db, row, actor)
    base = row.website or body.urls[0]
    urls = list(dict.fromkeys(canonical(u, base) for u in body.urls))
    if not row.website or None in urls or any(canonical(u, base) != u for u in body.urls):
        raise HTTPException(422, "Use a full public URL on the saved website. Remove tracking parameters and fragments.")
    with store(key, True) as (state, _):
        batch = queue(state, urls, body.refresh)
        if isinstance(row, CompanyContext):
            approve_company_pages(db, row, actor, urls)
        seen = set()
        for url in urls if isinstance(row, Competitor) else []:
            digest = normalize_url_and_hash(url)[1]
            if digest not in seen:
                record_crawl_approval(SourceUrlApprovalCreate(competitor_id=row.id, url=url), actor, db)
                seen.add(digest)
        db.commit()
    tasks.add_task(run_batch, actor.id, row.id, key, batch, urls, body.safe_http)
    return {"batch": batch}


@router.post("/schedule")
def schedule(body: Schedule, actor: CurrentUserAccount, scope=Depends(workspace), db: Session = Depends(get_db)):
    row, key = scope
    manage(db, row, actor)
    if body.days and not approved(db, row, body.url):
        raise HTTPException(409, "Approve and refresh this URL before scheduling.")
    with store(key, True) as (state, _):
        page = state["pages"].get(body.url)
        if not page or not page["versions"]:
            raise HTTPException(422, "Collect this page first.")
        if body.days:
            page["monitor"] = {"days": body.days, "next": time.time() + body.days * 86400}
        else:
            page.pop("monitor", None)
    return {"days": body.days}


def run_due():
    path = store_path()
    if not path.is_file():
        return
    with closing(sqlite3.connect(path)) as db:
        keys = db.execute("""SELECT key FROM sessions WHERE body LIKE '%"monitor":%'""").fetchall()
    for (key,) in keys:
        if key.startswith("posts:"):
            continue
        try:
            run_due_for_workspace(key)
        except Exception:
            logging.getLogger(__name__).exception("One website schedule failed. Continuing with other schedules.")


def run_due_for_workspace(key):
    owner, competitor, _ = key.split("/", 2)
    with store(key, True) as (state, _):
        if state["active"]:
            return
        now = time.time()
        due = [p["url"] for p in state["pages"].values()
               if p.get("monitor") and p["monitor"]["next"] <= now][:10]
        if not due:
            return
        batch = queue(state, due, True)
        # The active batch reserves these pages. Set the next due time only on completion.
        for url in due:
            state["pages"][url]["monitor"]["last_attempt"] = now
    run_batch(uuid.UUID(owner), uuid.UUID(competitor.removeprefix("own:")), key, batch, due, False, scheduled=True)


@asynccontextmanager
async def lifespan(app):
    stop = Event()

    def monitor():
        from app.modules.competitors.linkedin_store import cleanup
        next_cleanup = 0
        while not stop.is_set():
            if time.monotonic() >= next_cleanup:
                try:
                    cleanup()
                    next_cleanup = time.monotonic() + 3600
                except Exception:
                    logging.getLogger(__name__).warning("Temporary LinkedIn cleanup failed. Retrying in one minute.")
            if stop.wait(60):
                break
            try:
                run_due()
            except Exception:
                logging.getLogger(__name__).warning("Website schedule check failed. Retrying next minute.")

    thread = Thread(target=monitor, daemon=True, name="website-monitor")
    thread.start()
    try:
        yield
    finally:
        stop.set()


def generate(key, mode, own, data):
    ids, instruction = intelligence.prompt(mode, own)
    items = intelligence.validate(mode, gemini(instruction, data), data)
    report = dict(id=uuid.uuid4().hex, at=time.time(), goal=data["goal"], mode=mode, items=items,
                  prompts=ids, prompt_version=intelligence.VERSION, model=analysis_model())
    with store(key, True) as (state, _):
        state["reports"].insert(0, report)
    return report


@router.post("/research")
def research(body: Research, actor: CurrentUserAccount, scope=Depends(workspace), db: Session = Depends(get_db)):
    row, key = scope
    manage(db, row, actor)
    own = isinstance(row, CompanyContext)
    sources = {}
    data = dict(company=row.name, goal=body.goal, pages=sources)
    with store(key) as (state, local):
        if body.mode == "gaps":
            data["missing"] = intelligence.coverage(state)["missing"]
            if not data["missing"]:
                raise HTTPException(422, "All tracked fields have reviewed evidence.")
        for url in body.urls:
            page = state["pages"].get(url)
            links = body.mode in ("recommend", "gaps")
            if not page or bool(page["versions"]) == links:
                raise HTTPException(422, "Choose uncollected links for ranking or saved pages for analysis.")
            item = {"label": page["label"][:300], "category": page["category"]}
            if not links:
                latest = page["versions"][0]
                item.update(version=latest["id"], collected=latest["at"])
                if body.mode == "changes":
                    if not latest["delta"]:
                        continue
                    item["delta"] = latest["delta"]
                else:
                    item["text"] = local.execute("SELECT content FROM versions WHERE key=? AND id=?",
                        (key, latest["id"])).fetchone()[0][:min(20000, 120000//len(body.urls))]
            sources[url] = item
    if not sources:
        raise HTTPException(422, "Select pages with changes since their previous collection.")
    db.rollback()
    return generate(key, body.mode, own, data)


@router.get("/comparison-options")
def options(actor: CurrentUserAccount, scope=Depends(workspace), db: Session = Depends(get_db)):
    if not isinstance(scope[0], CompanyContext):
        raise HTTPException(422, "Start a comparison from your own company.")
    require_competitor_feature(db, actor, "read")
    return [dict(id=r.id, name=r.name) for r in db.scalars(select(Competitor).filter_by(
        owner_user_id=actor.id).order_by(Competitor.name)) if r.approval_status in (None, "APPROVED")]


@router.post("/compare")
def compare(body: Comparison, actor: CurrentUserAccount, scope=Depends(workspace), db: Session = Depends(get_db)):
    row, key = scope
    if not isinstance(row, CompanyContext):
        raise HTTPException(422, "Start a comparison from your own company.")
    manage(db, row, actor)
    require_competitor_feature(db, actor, "read")
    records = [row]
    for rid in dict.fromkeys(body.competitor_ids):
        rival = db.get(Competitor, rid)
        if not rival or rival.owner_user_id != actor.id or rival.approval_status not in (None, "APPROVED"):
            raise HTTPException(404, "Approved competitor not found.")
        records.append(rival)
    evidence = {}
    for record in records:
        with store(storage_key(record)) as (state, _):
            facts = list(intelligence.reviewed(state))[:20]
            if not facts:
                raise HTTPException(422, f"Accept current website evidence for {record.name} first.")
            for fact in facts:
                evidence[str(len(evidence))] = dict(company=record.name, own=record is row,
                    **{k: fact[k] for k in ("field", "url", "quote", "version")})
    db.rollback()
    return generate(key, "compare", True, dict(goal=body.goal, evidence=evidence))


def finding(state, report_id, index):
    report = next((r for r in state["reports"] if r["id"] == report_id and r["mode"] == "analyze"), None)
    if not report or not 0 <= index < len(report["items"]):
        raise HTTPException(404, "Finding unavailable.")
    return report["items"][index]


@router.post("/review/{report_id}/{index}/{decision}")
def review(report_id: str, index: int, decision: Literal["accepted", "rejected", "pending"],
           actor: CurrentUserAccount, scope=Depends(workspace), db: Session = Depends(get_db)):
    row, key = scope
    manage(db, row, actor)
    with store(key, True) as (state, _):
        item = finding(state, report_id, index)
        if item.get("applied") or (decision == "accepted" and not intelligence.current(state, item)):
            raise HTTPException(409, "This finding is already saved or the source changed.")
        item.update(review=decision, reviewed_at=time.time())
    return {"review": decision}


@router.post("/apply/{report_id}/{index}")
def apply_quote(report_id: str, index: int, actor: CurrentUserAccount,
                scope=Depends(workspace), db: Session = Depends(get_db)):
    row, key = scope
    manage(db, row, actor)
    with store(key, True) as (state, _):
        item = finding(state, report_id, index)
        if item.get("applied") or item.get("review") == "rejected" or not intelligence.current(state, item):
            raise HTTPException(409, "Already saved, rejected or outdated. Review the latest evidence.")
        db.refresh(row, with_for_update=True)
        if storage_key(row) != key or (isinstance(row, Competitor) and row.approval_status not in (None, "APPROVED")):
            raise HTTPException(409, "The website or approval changed. Reload before saving.")
        save_quote(db, actor, row, item)
        db.commit()
        item.update(review="accepted", applied=True, reviewed_at=time.time())
    return {"field": item["field"]}


def save_quote(db, actor, row, item):
    own = isinstance(row, CompanyContext)
    field = item["field"]
    if not own:
        require_competitor_feature(db, actor, "offering.add" if field in OFFERING_FIELDS else "profile.edit")
    if own:
        require_context_feature(db, actor, "offering.add" if field in OFFERING_FIELDS else "information.edit")
    profile = dict(row.profile or {})
    if field in PROFILE_FIELDS:
        if profile.get(field):
            raise HTTPException(409, "This field already has a value.")
        profile[field] = item["quote"]
        profile["_provenance"] = {**profile.get("_provenance", {}), field: "WEBSITE"}
        row.profile = profile
    elif field in OFFERING_FIELDS:
        name = item.get("name")
        offerings = ([{"name": n} for n in db.scalars(select(CompanyOffering.name).filter_by(
            company_context_id=row.id, owner_user_id=actor.id))] if own else list(row.products_services or []))
        if not name or name not in item["quote"]:
            raise HTTPException(422, "The quote must include the offering name.")
        if any(str(o.get("name", "")).strip().casefold() == name.casefold() for o in offerings):
            raise HTTPException(409, "This offering already exists.")
        if own:
            db.add(CompanyOffering(owner_user_id=actor.id, company_context_id=row.id, name=name,
                offering_type=field.upper(), description=item["quote"], attributes={"source_url": item["url"]}))
            db.flush()
        else:
            row.products_services = offerings + [dict(id=str(uuid.uuid4()), offering_type=field.upper(),
                name=name, description=item["quote"], source="WEBSITE", source_url=item["url"])]
    elif field in EVIDENCE_FIELDS and not own:
        evidence = db.scalars(select(CompetitorEvidence).filter_by(
            owner_user_id=actor.id, competitor_id=row.id, source_url=item["url"]))
        if any((e.evidence or {}).get("title") == field and (e.evidence or {}).get("excerpt") == item["quote"]
               for e in evidence):
            raise HTTPException(409, "This evidence is already saved.")
    else:
        raise HTTPException(422, "Unsupported profile field.")
    if own:
        audit_context(db, actor, row, "company_context.website_quote_applied",
                      details={"field": field, "url": item["url"], "version": item["version"]})
        append_revision(db, row, actor, changed_fields=["offerings" if field in OFFERING_FIELDS else "profile."+field],
                        summary="Accepted website quote", source_reference="website:"+item["version"])
        return
    db.add(CompetitorEvidence(owner_user_id=actor.id, competitor_id=row.id, source_url=item["url"],
                              evidence=dict(title=field, excerpt=item["quote"], provider_mode="WEBSITE",
                                            source_reference=item["version"])))
    _audit(db, actor, row, "competitor.website_quote_applied", {"field": field, "url": item["url"]})


def post_scope(actor: CurrentUserAccount, scope=Depends(workspace), db: Session = Depends(get_db)):
    row, key = scope
    if not isinstance(row, CompanyContext):
        raise HTTPException(404, "Open Post Recommendations from a Company Context.")
    require_competitor_feature(db, actor, "read")
    require_research_feature(db, actor, "read")
    return row, "posts:" + key


@router.get("/posts")
def post_sources(scope=Depends(post_scope), db: Session = Depends(get_db)):
    row, key = scope
    sources, notes = evidence.catalog(db, row, approved_urls)
    with store(key) as (state, _):
        history = {}
        for run in reversed(state["reports"]):
            previous = history.setdefault(run["platform"], [])
            for idea in run["items"]:
                warning = posts.check_draft(idea, sources)
                idea.pop("warning", None)
                idea.pop("matches", None)
                if warning:
                    idea["warning"] = warning
                posts.grade(idea, sources, previous)
                previous.append(idea)
        pending = [key for key, entry in state.get("requests", {}).items()
                   if entry["status"] == "running" and time.time() - entry["at"] < 300]
        return dict(sources=sources, notes=notes, runs=state["reports"], pending=pending)


@router.post("/posts/{run_id}/items/{index}/feedback")
def post_feedback(run_id: str, index: int, body: posts.Feedback, actor: CurrentUserAccount,
                  scope=Depends(post_scope), db: Session = Depends(get_db)):
    row, key = scope
    manage(db, row, actor)
    with store(key, True) as (state, _):
        run = next((r for r in state["reports"] if r["id"] == run_id), None)
        if not run or not 0 <= index < len(run["items"]):
            raise HTTPException(404, "Reload drafts before leaving feedback.")
        run["items"][index]["feedback"] = body.verdict
    return body


@router.post("/posts/{run_id}/items/{index}/copy")
def copy_post(run_id: str, index: int, actor: CurrentUserAccount, body: posts.CopyDecision | None = None,
              scope=Depends(post_scope), db: Session = Depends(get_db)):
    row, key = scope
    with store(key) as (state, _):
        run = next((r for r in state["reports"] if r["id"] == run_id), None)
        if run is None or not 0 <= index < len(run["items"]):
            raise HTTPException(404, "This saved draft is unavailable. Reload sources.")
        idea = run["items"][index]
    sources, _ = evidence.catalog(db, row, approved_urls)
    warning = posts.check_draft(idea, sources)
    if warning:
        raise HTTPException(409, warning)
    if idea.get("claims") and not idea.get("approved_at"):
        if not body or not body.approve:
            raise HTTPException(422, "Review and approve the draft before copying.")
        manage(db, row, actor)
        with store(key, True) as (state, _):
            current = next((r for r in state["reports"] if r["id"] == run_id), None)
            if not current or index >= len(current["items"]) or current["items"][index] != idea:
                raise HTTPException(409, "Draft changed. Reload before approving.")
            idea["approved_at"] = time.time()
            current["items"][index] = idea
    return {"text": "\n\n".join(idea[k] for k in ("hook", "caption", "cta")),
            "approved_at": idea.get("approved_at")}


@router.post("/posts")
def recommend_posts(body: posts.Brief, actor: CurrentUserAccount,
                    scope=Depends(post_scope), db: Session = Depends(get_db)):
    row, key = scope
    manage(db, row, actor)
    require_research_feature(db, actor, "start")
    sources, _ = evidence.catalog(db, row, approved_urls)
    ids = list(dict.fromkeys(body.source_ids))
    if any(i not in sources for i in ids):
        raise HTTPException(409, "A selected source changed. Reload and check the selection.")
    if not any(sources[i]["own"] for i in ids):
        raise HTTPException(422, "Select at least one source about your own company.")
    aliases = {f"S{n}": i for n, i in enumerate(ids, 1)}
    selected = {ref: sources[i] for ref, i in aliases.items()}
    data = dict(company=row.name, platform=body.platform, goal=body.goal, sources=selected)
    request_id = body.request_id or uuid.uuid4().hex
    fingerprint = hashlib.sha256(json.dumps([body.goal, body.platform, ids]).encode()).hexdigest()
    with store(key, True) as (state, _):
        requests = state.setdefault("requests", {})
        if request_id in requests:
            entry = requests[request_id]
            if entry["fingerprint"] != fingerprint:
                raise HTTPException(409, "This request was already used for a different brief.")
            existing = next((r for r in state["reports"] if r["id"] == request_id), None)
            if existing:
                return existing
            raise HTTPException(409, "Already submitted. Check saved drafts before starting a new request.")
        requests[request_id] = dict(at=time.time(), status="running", fingerprint=fingerprint)
        for old_id in list(requests)[:-100]:
            if time.time() - requests[old_id]["at"] > 86400:
                del requests[old_id]
    db.rollback()
    def refresh():
        db.expire_all()
        current, _ = evidence.catalog(db, row, approved_urls)
        if storage_key(row) != key.removeprefix("posts:") or row.name != data["company"] or any(i not in current for i in ids):
            raise HTTPException(409, "Evidence changed during generation. Reload sources before retrying.")
        db.rollback()
        return current

    try:
        rows = gemini(posts.PROMPT, data, schema=posts.response_schema(selected))
        candidates = posts.validate_posts(rows, selected, for_review=True)
        ideas = claim_review.verify(candidates, selected, data["company"], refresh)
        current = refresh()
        with store(key, True) as (state, _):
            previous = [idea for r in state["reports"] if r["platform"] == body.platform for idea in r["items"]]
            kept = []
            for idea in ideas:
                idea["source_ids"] = [aliases[ref] for ref in idea["source_ids"]]
                for claim in idea["claims"]:
                    if "source_id" in claim:
                        claim["source_id"] = aliases[claim["source_id"]]
                if posts.check_draft(idea, current):
                    continue
                posts.grade(idea, current, previous + kept)
                if "Distinct from earlier drafts" not in idea["quality"]["review"]:
                    kept.append(idea)
            if not kept:
                raise HTTPException(422, "These ideas repeat saved drafts. Try a different buyer problem or format.")
            run = dict(id=request_id, at=time.time(), model=analysis_model(), prompt=posts.VERSION,
                       platform=body.platform, goal=body.goal, items=kept, source_count=len(ids))
            state["reports"].insert(0, run)
            del state["reports"][20:]
            state["requests"][request_id]["status"] = "saved"
        return run
    except Exception:
        with store(key, True) as (state, _):
            state["requests"][request_id]["status"] = "failed"
        raise
