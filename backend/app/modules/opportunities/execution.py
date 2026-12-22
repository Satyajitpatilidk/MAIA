"""One active run per company. Commit each source independently for durable progress."""
from collections import Counter
from datetime import timedelta
from math import ceil
import hashlib

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm.exc import StaleDataError

from app.core.config import get_settings
from app.db.revision13.base import utc_now
from app.db.revision13.models import (
    AudienceSegment, CompanyContext, Notification, OpportunityCampaign, OpportunityLead,
    OpportunityRun, UserAccount,
)
from app.db.session import session_scope
from .connectors import collect, availability
from .discovery import Configuration, Window, evaluate, plan
from .service import check, commit, offerings, rivals, scoped


def estimate(config, sources, settings):
    # Conservative reservation for two pages per X feed, author expansions and AI batches.
    ready = availability(settings)
    sources = [s for s in sources if ready["X" if s.startswith("#") else "Reddit"]]
    x_reads = sum(s.startswith("#") for s in sources) * 2 * max(10, config.limit)
    if config.method == "Both":
        x_reads *= 2
    ai = ceil(config.limit/10) * len(sources) if config.ai_analysis else 0
    return ceil(x_reads * 1.5) + ai * getattr(settings, "OPPORTUNITY_AI_BATCH_CENTS", 5)


def enqueue(db, actor, cid, config, window, settings, now, campaign=None, retry=None):
    context = check(db, actor, cid, "discover")
    if getattr(settings, "OPPORTUNITY_BROWSER_ONLY", False):
        raise HTTPException(409, "API discovery is paused. Use Explore Leads to search Reddit.")
    sources, queries = plan(config, window)
    if not offerings(db, actor, cid, config.offerings):
        raise HTTPException(422, "Add a product or service in Company Contexts first.")
    if config.ai_analysis and not getattr(settings, "OPPORTUNITY_AI_ANALYSIS", False):
        raise HTTPException(422, "AI processing of provider text is disabled.")
    if window.start > now + timedelta(minutes=1):
        raise HTTPException(422,"Start time must be in the past.")
    if window.end <= now - timedelta(days=getattr(settings,"OPPORTUNITY_RETENTION_DAYS",30)):
        raise HTTPException(422,"Search window is outside the configured retention period.")
    if config.context_version and context.version != config.context_version:
        raise HTTPException(409, "Company context changed. Review and save discovery settings again.")
    if retry:
        sources = [s for s in sources if s in retry]
    if not sources:
        raise HTTPException(422, "No active sources to retry.")
    # Serialize reservations across a user's companies on databases with row locking.
    db.scalar(select(UserAccount).where(UserAccount.id == actor.id).with_for_update())
    running = db.scalar(scoped(OpportunityRun, actor, cid).where(OpportunityRun.status.in_(["Queued","Running"])))
    if running:
        raise HTTPException(409, "A discovery run is active. See Automation.")
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    month = day.replace(day=1)
    totals = [(r.created_at, r.details["reserved"]) for r in db.scalars(select(OpportunityRun).where(
        OpportunityRun.owner_user_id == actor.id, OpportunityRun.created_at >= month))]
    reserved = estimate(config, sources, settings)
    if (reserved > config.budget_cents
        or reserved + sum(n for t,n in totals if t >= day) > getattr(settings, "OPPORTUNITY_DAILY_CENTS", 500)
        or reserved + sum(n for _,n in totals) > getattr(settings, "OPPORTUNITY_MONTHLY_CENTS", 3000)):
        raise HTTPException(422, "Estimated reads exceed a run, daily or monthly budget. Reduce sources or limits.")
    record = OpportunityRun(owner_user_id=actor.id, company_context_id=cid, status="Queued",
        campaign_id=campaign.id if campaign else None, created_at=now, updated_at=now,
        details={"config":config.model_dump(mode="json"), "window":window.model_dump(mode="json"),
                 "name":campaign.name if campaign else "On demand", "sources":sources, "queries":queries,
                 "reserved":reserved, "checkpoints":{}, "retrieved":0, "duplicates":0, "ids":[],
                 "warnings":[], "attempt":0})
    db.add(record)
    commit(db, actor, cid, "queued", sources=len(sources), reserved=reserved)
    return record


def process(db, record, settings, now, collector=collect):
    if record.status != "Queued":
        return
    if getattr(settings, "OPPORTUNITY_BROWSER_ONLY", False):
        record.status = "Cancelled"
        record.details = {**record.details, "warnings": ["API discovery is paused."]}
        db.commit()
        return
    record.status = "Running"
    record.details = {**record.details, "attempt":record.details["attempt"]+1}
    db.commit()
    actor = db.get(UserAccount, record.owner_user_id)
    cid = record.company_context_id
    config = Configuration(**record.details["config"])
    window = Window(**record.details["window"])
    if not actor or not actor.is_active:
        raise HTTPException(403, "Account inactive.")
    def authorize():
        db.refresh(actor)
        if not actor.is_active:
            raise HTTPException(403, "Account inactive.")
        check(db, actor, cid, "discover")
        if record.campaign_id:
            check(db, actor, cid, "campaigns")
            check(db, actor, cid, "campaign.run")
        else:
            check(db, actor, cid, "discovery.run")

    authorize()
    items = offerings(db, actor, cid, config.offerings)
    names = [r.name for r in rivals(db,actor,cid) if r.id in config.competitors]
    audience = [s.name for s in db.scalars(scoped(AudienceSegment,actor,cid))]
    feedback = Counter()
    monitored = {}
    for row in db.scalars(scoped(OpportunityLead,actor,cid)):
        if (row.workflow or {}).get("monitor") and row.assessment.get("thread"):
            monitored.setdefault(row.assessment["thread"], []).append(row)
        value = (row.workflow or {}).get("feedback")
        if value:
            for s in row.assessment["sources"]:
                feedback[s] += {"Excellent":2,"Relevant":1,"Irrelevant":-1}.get(value,0)
    for index, source in enumerate(record.details["sources"]):
        db.refresh(record)
        if record.status != "Running":
            return
        d = record.details
        if source in d["checkpoints"]:
            continue
        remaining = config.limit - d["retrieved"]
        if remaining <= 0:
            record.details = {**d,"warnings":[*d["warnings"], "Conversation limit reached before all sources."]}
            break
        # Reserve a fair share for every selected source.
        limit = ceil(remaining/(len(d["sources"])-index))
        section = config.model_copy(update={"limit":limit})
        db.commit()
        authorize()
        rows, warnings = collector(settings, [source], section, window, now)
        authorize()
        cutoff = now - timedelta(days=getattr(settings,"OPPORTUNITY_RETENTION_DAYS",30))
        if window.start < cutoff - timedelta(minutes=1):
            warnings.append(source + " excludes conversations before " + cutoff.isoformat() + " under retention settings.")
        excluded = set(db.scalars(select(OpportunityLead.source_key).where(
            OpportunityLead.company_context_id==cid,OpportunityLead.owner_user_id==actor.id,
            OpportunityLead.source_key.in_([removed_key(cid,r["key"]) for r in rows]))))
        rows = [r for r in rows if r["published"] >= now-timedelta(days=getattr(settings,"OPPORTUNITY_RETENTION_DAYS",30))
                and removed_key(cid,r["key"]) not in excluded]
        matches = evaluate(rows, section, window, items, d["queries"], now, settings=settings, warnings=warnings,
                           competitors=names, audience=audience, feedback=feedback)
        db.refresh(record)
        if record.status != "Running":
            return
        existing = {r.source_key:r for r in db.scalars(scoped(OpportunityLead,actor,cid).where(
            OpportunityLead.source_key.in_([row["key"] for row in rows])))}
        ids = list(d["ids"])
        duplicates = 0
        for row in rows:
            old = existing.get(row["key"])
            for tracked in monitored.get(row.get("thread"), []):
                if row["published"] < tracked.published_at:
                    continue
                if tracked.source_key == row["key"] and tracked.assessment["text"] == row["text"]:
                    continue
                fingerprint = hashlib.sha256((row["key"]+row["text"]).encode()).hexdigest()
                flow = tracked.workflow or {}
                if fingerprint not in flow.get("observed", []):
                    tracked.workflow = {**flow, "observed":[*flow.get("observed", [])[-99:],fingerprint],
                                        "last_activity":now.isoformat()}
                    db.add(Notification(owner_user_id=actor.id, category="opportunities",
                        title="Monitored conversation updated", body=tracked.assessment["offering"],
                        related_entity_type="opportunity_lead", related_entity_id=tracked.id))
            if old and row["text"] != old.assessment["text"] and row["key"] not in matches:
                old.assessment = {**old.assessment, "text":row["text"], "outdated":True}
                old.workflow = {**(old.workflow or {}), "draft":None}
        for key, match in matches.items():
            lead = existing.get(key)
            published = match.pop("published")
            if lead is None:
                lead = OpportunityLead(company_context_id=cid, owner_user_id=actor.id, source_key=key,
                                       published_at=published)
                db.add(lead)
            else:
                duplicates += 1
                if lead.assessment["text"] != match["text"]:
                    lead.workflow = {**(lead.workflow or {}), "draft":None}
                if config.ignore_reviewed and lead.status != "New":
                    if lead.assessment["text"] != match["text"]:
                        lead.assessment = match
                    continue
                for attr in ("sources","queries","methods"):
                    match[attr] = sorted(set(lead.assessment[attr]) | set(match[attr]))
            lead.assessment = match
            db.flush()
            if str(lead.id) not in ids:
                ids.append(str(lead.id))
        checkpoint = {"rows":len(rows), "matches":len(matches), "warnings":warnings}
        record.details = {**d, "ids":ids, "warnings":d["warnings"]+warnings,
            "retrieved":d["retrieved"]+len(rows), "duplicates":d["duplicates"]+duplicates,
            "checkpoints":{**d["checkpoints"],source:checkpoint}}
        authorize()
        db.commit()
    authorize()
    d = record.details
    record.status = "Partial" if d["warnings"] else "Completed"
    if config.notify and (d["ids"] or d["warnings"]):
        context = db.get(CompanyContext,cid)
        db.add(Notification(owner_user_id=actor.id, category="opportunities",
            title=f"{context.name[:120]} · {len(d['ids'])} opportunities",
            body=f"{d['name']} · {record.status} · {d['retrieved']} conversations retrieved",
            related_entity_type="opportunity_run", related_entity_id=record.id))
    commit(db, actor, cid, "run", run=str(record.id), qualified=len(d["ids"]), retrieved=d["retrieved"])


def execute(run_id, factory=None):
    with session_scope(factory) as db:
        record = db.get(OpportunityRun, run_id)
        if not record:
            return
        try:
            process(db, record, get_settings(), utc_now())
        except StaleDataError:
            db.rollback()  # Another worker claimed the job or the user cancelled it.
        except Exception as exc:
            db.rollback()
            db.refresh(record)
            if record.status == "Running":
                record.status = "Failed"
                message = exc.detail if isinstance(exc, HTTPException) else "Processing failed. Retry unfinished sources."
                record.details = {**record.details,"warnings":[*record.details["warnings"],message]}
                db.commit()


def scheduled_window(campaign, now):
    return Window(start=now-timedelta(hours=campaign.lookback_hours), end=now, revision=campaign.revision)


def removed_key(cid,key):
    return "removed:"+hashlib.sha256((str(cid)+key).encode()).hexdigest()


def retire(lead):
    """Remove provider text, links, identifiers and drafts while preserving suppression."""
    if lead.assessment.get("removed"):
        return
    flow = lead.workflow or {}
    author_key = hashlib.sha256((str(lead.company_context_id)+lead.assessment["author"].casefold()).encode()).hexdigest()
    lead.source_key = removed_key(lead.company_context_id,lead.source_key)
    lead.assessment = {"author":"Unavailable","text":"Content removed","removed":True,"outdated":True,
                       "terms":[],"queries":[],"sources":[],"methods":[],"factors":{},"score":0,"offering":"Expired"}
    lead.workflow = {"suppression":author_key,"blocked":bool(flow.get("blocked") or flow.get("sent")
                                                              or flow.get("dispatching"))}
    lead.notes = ""
    lead.status = "Closed"


def tick(factory=None):
    """Run once per minute from the deployment scheduler. No in-process timer on API startup."""
    now, settings = utc_now(), get_settings()
    with session_scope(factory) as db:
        for row in db.scalars(select(OpportunityRun).where(
                OpportunityRun.status=="Running",OpportunityRun.updated_at < now-timedelta(minutes=30))):
            row.status = "Queued" if row.details["attempt"] < 2 else "Failed"
        db.commit()
        due = db.scalars(select(OpportunityCampaign).where(
            OpportunityCampaign.enabled.is_(True), OpportunityCampaign.next_at <= now)).all()
        for campaign in due:
            if getattr(settings, "OPPORTUNITY_BROWSER_ONLY", False):
                break
            try:
                actor = db.get(UserAccount, campaign.owner_user_id)
                if not actor.is_active:
                    raise HTTPException(403, "Account inactive")
                check(db,actor,campaign.company_context_id,"campaign.run")
                campaign.next_at = now + timedelta(minutes=campaign.interval_minutes)
                enqueue(db, actor, campaign.company_context_id, Configuration(**campaign.configuration),
                        scheduled_window(campaign,now),settings,now,campaign)
            except (HTTPException, StaleDataError) as exc:
                db.rollback()
                if isinstance(exc,HTTPException) and (exc.status_code != 409 or "context changed" in str(exc.detail)):
                    campaign.enabled = False
                    db.add(Notification(owner_user_id=campaign.owner_user_id, category="opportunities",
                        title="Discovery paused · "+campaign.name, body=str(exc.detail)))
                    db.commit()
        queued = db.scalars(select(OpportunityRun.id).where(OpportunityRun.status=="Queued")
                            .order_by(OpportunityRun.created_at).limit(20)).all()
        for lead in db.scalars(select(OpportunityLead).where(~OpportunityLead.source_key.startswith("removed:"))):
            if lead.published_at < now - timedelta(days=settings.OPPORTUNITY_RETENTION_DAYS):
                retire(lead)
                continue
            flow = lead.workflow or {}
            due_date = flow.get("follow_up")
            if due_date and due_date <= now.date().isoformat() and flow.get("notified") != due_date and not flow.get("blocked"):
                db.add(Notification(owner_user_id=lead.owner_user_id, category="opportunities",
                    title="Opportunity follow-up due",body=lead.assessment["offering"],
                    related_entity_type="opportunity_lead",related_entity_id=lead.id))
                lead.workflow = {**flow, "notified":due_date}
        db.commit()
    for run_id in queued:
        execute(run_id, factory)


if __name__ == "__main__":
    tick()
