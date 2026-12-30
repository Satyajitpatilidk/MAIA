"""Owned discovery settings, campaigns, review, approved outreach and aggregate reports."""
from datetime import date, timedelta
from typing import Literal
from uuid import UUID

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Response
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.deps import CurrentUserAccount, has_feature_permission
from app.core.config import get_settings
from app.db.revision13.base import utc_now
from app.db.revision13.models import (
    AudienceSegment, AuditEvent, CompanyDocument, CompanyWebsiteSource, OpportunityCampaign, OperatingLocation,
    OpportunityLead, OpportunityRun, OpportunityWorkspace, TargetMarket,
)
from app.db.session import get_db
from app.modules.opportunities import analytics, execution, outreach
from app.modules.opportunities.connectors import availability, collect
from app.modules.opportunities.previews import PreviewSearch, discussion_link, search_discussions
from app.modules.opportunities.discovery import Configuration, Strict, Window, plan, suggest
from app.modules.opportunities.service import (
    check, commit, configuration, history, offerings, require_lead, require_schema, rivals, scoped, serialize,
)

router = APIRouter(prefix="/api/v1/opportunities", tags=["Opportunity Intelligence"])


def owned(db, actor, cid, model, key):
    record = db.scalar(scoped(model,actor,cid).where(model.id==key))
    if record is None:
        raise HTTPException(404,"Record not found")
    return record


def campaign_view(c):
    return {"id":c.id,"name":c.name,"enabled":c.enabled,"next_at":c.next_at,
            "interval_minutes":c.interval_minutes,"lookback_hours":c.lookback_hours,
            "config":c.configuration,"revision":c.revision}


def run_view(r):
    return {"id":r.id,"status":r.status,"created_at":r.created_at,"campaign_id":r.campaign_id,
            **{k:v for k,v in r.details.items() if k!="config"}}


def connections(db, actor, cid):
    choices = outreach.senders(get_settings(),cid)
    records = db.scalars(select(AuditEvent).where(AuditEvent.subject_owner_id==actor.id,
        AuditEvent.entity_id==cid,AuditEvent.action=="opportunities.sender").order_by(AuditEvent.id.desc()))
    linked = {}
    for entry in records:
        linked.setdefault(entry.details["sender"],entry.details["connected"])
    return {name:linked.get(name,False) for name in choices}


@router.get("/access")
def access(actor: CurrentUserAccount, db: Session = Depends(get_db)):
    return {"read": has_feature_permission(db, actor, "opportunities", "read")
            and has_feature_permission(db, actor, "company_context", "read")}



@router.post("/{context_id}/reddit-search")
def reddit_search(context_id: UUID, body: PreviewSearch, actor: CurrentUserAccount,
                  response: Response, db: Session = Depends(get_db)):
    check(db, actor, context_id, "discover")
    response.headers["Cache-Control"] = "private, no-store"
    return {"results": search_discussions(body, utc_now())}


class Bookmark(Strict):
    url: str = Field(min_length=1, max_length=2048)
    action: Literal["save", "remove"]
    revision: int = Field(ge=0)


@router.post("/{context_id}/bookmarks")
def bookmark(context_id: UUID, body: Bookmark, actor: CurrentUserAccount, db: Session = Depends(get_db)):
    check(db, actor, context_id, "review")
    url = discussion_link(body.url)
    row = db.get(OpportunityWorkspace, context_id)
    if body.revision != (row.revision if row else 0):
        raise HTTPException(409, "Workspace changed. Reload and try again.")
    if not row:
        row = OpportunityWorkspace(owner_user_id=actor.id, company_context_id=context_id, configuration={})
        db.add(row)
    links = list(row.configuration.get("_reddit_links", []))
    if body.action == "save" and url not in links:
        if len(links) >= 500:
            raise HTTPException(422, "Remove an older link before saving more than 500 links.")
        links.insert(0, url)
    elif body.action == "remove" and url in links:
        links.remove(url)
    row.configuration = {**row.configuration, "_reddit_links": links}
    commit(db, actor, context_id, "bookmark", operation=body.action)
    return {"bookmarks": links, "revision": row.revision}


@router.get("/{context_id}")
def workspace(context_id: UUID, actor: CurrentUserAccount, db: Session = Depends(get_db),
              offset: int = Query(0,ge=0)):
    context = check(db,actor,context_id)
    settings = get_settings()
    leads = db.scalars(scoped(OpportunityLead,actor,context_id).where(
        ~OpportunityLead.source_key.startswith("removed:")).order_by(
        OpportunityLead.published_at.desc(),OpportunityLead.id).offset(offset).limit(201)).all()
    campaigns = db.scalars(scoped(OpportunityCampaign,actor,context_id).order_by(OpportunityCampaign.name))
    runs = db.scalars(scoped(OpportunityRun,actor,context_id).order_by(OpportunityRun.created_at.desc()).limit(50))
    actions = ["manage","review","discover","campaigns","analytics","export","draft","approve","publish","connect"]
    row = db.get(OpportunityWorkspace, context_id)
    browser_only = getattr(settings, "OPPORTUNITY_BROWSER_ONLY", False)
    permissions = [a for a in actions if has_feature_permission(db, actor, "opportunities", a)]
    return {"config":configuration(db,context_id),"providers":availability(settings),
            "browser_only":browser_only,"bookmarks":row.configuration.get("_reddit_links", []) if row else [],
            "google_cx":getattr(settings, "OPPORTUNITY_GOOGLE_CX", "").strip() if "discover" in permissions else "",
            "batch_cents":getattr(settings,"OPPORTUNITY_AI_BATCH_CENTS",5),
            "permissions":permissions,
            "senders":connections(db,actor,context_id),"publish_enabled":not browser_only and getattr(settings,"OPPORTUNITY_PUBLISH_ENABLED",False),
            "ai_enabled":getattr(settings,"OPPORTUNITY_AI_ANALYSIS",False),"context_version":context.version,
            "competitors":[{"id":r.id,"name":r.name} for r in rivals(db,actor,context_id)],
            "documents":len(db.scalars(scoped(CompanyDocument,actor,context_id)).all()),
            "websites":[s.source_url for s in db.scalars(scoped(CompanyWebsiteSource,actor,context_id))],
            "offerings":[{"id":o.id,"name":o.name,"type":getattr(o,"offering_type","PRODUCT")}
                         for o in offerings(db,actor,context_id)],
            "campaigns":[campaign_view(c) for c in campaigns],"runs":[run_view(r) for r in runs],
            "leads":[serialize(row) for row in leads[:200]],"more":len(leads)>200}


@router.put("/{context_id}")
def save(context_id: UUID, config: Configuration, actor: CurrentUserAccount, db: Session = Depends(get_db)):
    context = check(db, actor, context_id, "manage")
    if config.context_version and config.context_version != context.version:
        raise HTTPException(409,"Company changed. Reload and review settings before saving.")
    config.context_version = context.version
    bindings = [s.offering for s in config.sources+config.queries if s.offering]
    offerings(db, actor, context_id, config.offerings+bindings)
    if set(config.competitors)-{r.id for r in rivals(db,actor,context_id)}:
        raise HTTPException(422,"Review unavailable competitor selections.")
    row = db.get(OpportunityWorkspace, context_id)
    if config.revision != (row.revision if row else 0):
        raise HTTPException(409, "Workspace changed. Reload and try again.")
    if not row:
        row = OpportunityWorkspace(owner_user_id=actor.id, company_context_id=context_id)
        db.add(row)
    links = (row.configuration or {}).get("_reddit_links", [])
    row.configuration = {**config.model_dump(mode="json", exclude={"revision"}), "_reddit_links": links}
    commit(db, actor, context_id, "save", sources=len(config.sources), queries=len(config.queries),
           previous_revision=config.revision, mode=config.mode, method=config.method, context_version=context.version)
    return configuration(db, context_id)


@router.post("/{context_id}/suggest")
def suggestions(context_id: UUID, config: Configuration, actor: CurrentUserAccount, db: Session = Depends(get_db)):
    context = check(db, actor, context_id, "discover")
    items = offerings(db, actor, context_id, config.offerings)
    if not items:
        raise HTTPException(422, "Add a product or service in Company Contexts first.")
    def scoped(model):
        return db.scalars(select(model).where(model.owner_user_id == actor.id,
                          model.company_context_id == context_id).order_by(model.id).limit(12))

    audience = [{"name": a.name, "needs": (a.needs or "")[:300], "industry": a.industry}
                for a in scoped(AudienceSegment)]
    markets = [m.name for m in scoped(TargetMarket)]
    competitors = [c.name for c in rivals(db,actor,context_id) if c.id in config.competitors]
    profile = context.profile or {}
    evidence = {"growth":str(profile.get("growth_profile") or {})[:1000],
                "operating_locations":[getattr(loc,"city",None) for loc in scoped(OperatingLocation)],
                "websites":[w.source_url.split("?")[0][:200] for w in scoped(CompanyWebsiteSource)]}
    result = suggest(get_settings(), context, items, audience, markets, competitors, evidence)
    commit(db, actor, context_id, "suggest", count=len(result.ideas))
    return result



@router.post("/{context_id}/run")
def run(context_id: UUID, window: Window, actor: CurrentUserAccount, background: BackgroundTasks,
        db: Session = Depends(get_db), asynchronous: bool = False):
    check(db, actor, context_id, "discover")
    config = configuration(db,context_id)
    if config.revision!=window.revision:
        raise HTTPException(409,"Reload your settings before searching.")
    settings, now = get_settings(), utc_now()
    record = execution.enqueue(db,actor,context_id,config,window,settings,now)
    if asynchronous:
        background.add_task(execution.execute,record.id)
        return run_view(record)
    execution.process(db,record,settings,now,collect)
    return result(db,actor,context_id,record)


def result(db,actor,cid,record):
    ids = [UUID(x) for x in record.details["ids"]]
    leads = db.scalars(scoped(OpportunityLead,actor,cid).where(OpportunityLead.id.in_(ids),~OpportunityLead.source_key.startswith("removed:")))
    return {**run_view(record),"leads":[serialize(r) for r in leads]}


@router.get("/{context_id}/runs/{run_id}")
def progress(context_id: UUID,run_id: UUID,actor: CurrentUserAccount,db: Session=Depends(get_db)):
    check(db,actor,context_id)
    return result(db,actor,context_id,owned(db,actor,context_id,OpportunityRun,run_id))


@router.post("/{context_id}/runs/{run_id}/{action}")
def control(context_id: UUID,run_id: UUID,action: Literal["cancel","retry"],actor: CurrentUserAccount,
            background: BackgroundTasks,db: Session=Depends(get_db)):
    check(db,actor,context_id,"discover")
    r = owned(db,actor,context_id,OpportunityRun,run_id)
    if action=="cancel":
        if r.status not in ("Running","Queued"):
            raise HTTPException(409,"Run has already finished.")
        r.status="Cancelled"
        commit(db,actor,context_id,"cancel",run=str(r.id))
    else:
        if r.status not in ("Failed","Partial","Cancelled"):
            raise HTTPException(409,"Only interrupted or partial runs can be retried.")
        d=r.details
        retry=[s for s in d["sources"] if s not in d["checkpoints"] or d["checkpoints"][s]["warnings"]]
        r=execution.enqueue(db,actor,context_id,Configuration(**d["config"]),Window(**d["window"]),
                            get_settings(),utc_now(),retry=retry)
        background.add_task(execution.execute,r.id)
    return run_view(r)


class Campaign(Strict):
    name: str = Field(min_length=1,max_length=120)
    enabled: bool=False
    interval_minutes: int=Field(default=360,ge=15,le=43200)
    lookback_hours: int=Field(default=12,ge=1,le=720)
    id: UUID | None=None
    revision: int=0


@router.post("/{context_id}/campaigns")
def campaign(context_id: UUID,body: Campaign,actor: CurrentUserAccount,db: Session=Depends(get_db)):
    check(db,actor,context_id,"campaigns")
    check(db,actor,context_id,"discover")
    if body.enabled and getattr(get_settings(), "OPPORTUNITY_BROWSER_ONLY", False):
        raise HTTPException(409, "Scheduled API discovery is paused.")
    config=configuration(db,context_id)
    if body.id:
        c=owned(db,actor,context_id,OpportunityCampaign,body.id)
        if c.revision!=body.revision:
            raise HTTPException(409,"Campaign changed. Reload before editing.")
    else:
        c=OpportunityCampaign(owner_user_id=actor.id,company_context_id=context_id)
        db.add(c)
    c.name,c.interval_minutes,c.lookback_hours=body.name,body.interval_minutes,body.lookback_hours
    c.configuration=config.model_dump(mode="json")
    c.enabled=body.enabled
    c.next_at=utc_now()+timedelta(minutes=c.interval_minutes)
    now=utc_now()
    plan(config,Window(start=now-timedelta(hours=c.lookback_hours),end=now,revision=config.revision))
    commit(db,actor,context_id,"campaign",name=c.name)
    return campaign_view(c)


@router.post("/{context_id}/campaigns/{campaign_id}/{action}")
def manage(context_id: UUID,campaign_id: UUID,action: Literal["pause","resume","duplicate","run","delete"],
           actor: CurrentUserAccount,background: BackgroundTasks,db: Session=Depends(get_db)):
    check(db,actor,context_id,"campaigns")
    c=owned(db,actor,context_id,OpportunityCampaign,campaign_id)
    if action == "resume" and getattr(get_settings(), "OPPORTUNITY_BROWSER_ONLY", False):
        raise HTTPException(409, "Scheduled API discovery is paused.")
    if action=="run":
        now=utc_now()
        r=execution.enqueue(db,actor,context_id,Configuration(**c.configuration),
                            execution.scheduled_window(c,now),get_settings(),now,c)
        background.add_task(execution.execute,r.id)
        return run_view(r)
    if action=="duplicate":
        c=OpportunityCampaign(owner_user_id=actor.id,company_context_id=context_id,name=c.name[:110]+" (copy)",
            enabled=False,interval_minutes=c.interval_minutes,lookback_hours=c.lookback_hours,
            configuration=c.configuration,next_at=utc_now())
        db.add(c)
    elif action=="delete":
        db.delete(c)
    else:
        c.enabled=action=="resume"
        c.next_at=utc_now()+timedelta(minutes=c.interval_minutes)
    commit(db,actor,context_id,"campaign."+action,campaign=str(campaign_id))
    return {} if action=="delete" else campaign_view(c)


@router.get("/{context_id}/leads/{lead_id}")
def lead_detail(context_id: UUID,lead_id: UUID,actor: CurrentUserAccount,db: Session=Depends(get_db)):
    return serialize(require_lead(db,actor,context_id,lead_id,"read"))


@router.delete("/{context_id}/leads/{lead_id}")
def remove_lead(context_id: UUID,lead_id: UUID,actor: CurrentUserAccount,db: Session=Depends(get_db)):
    row=require_lead(db,actor,context_id,lead_id,"manage")
    execution.retire(row)
    commit(db,actor,context_id,"retire",lead=str(lead_id))
    return {"removed":True}


@router.get("/links/{kind}/{key}")
def resolve_link(kind: Literal["opportunity_lead","opportunity_run"],key: UUID,actor: CurrentUserAccount,
                 db: Session=Depends(get_db)):
    require_schema(db)
    model=OpportunityLead if kind=="opportunity_lead" else OpportunityRun
    record=db.scalar(select(model).where(model.owner_user_id==actor.id,model.id==key))
    if not record:
        raise HTTPException(404,"Record unavailable")
    check(db,actor,record.company_context_id)
    return {"company":record.company_context_id, "lead" if kind=="opportunity_lead" else "run":key}


class Review(Strict):
    status: Literal["New","Saved","Contacted","Responded","Converted","Dismissed","Closed"]
    notes: str=Field(default="",max_length=3000)
    tags: str=Field(default="",max_length=300)
    reason: str=Field(default="",max_length=240)
    follow_up: date | None=None
    feedback: Literal["","Excellent","Relevant","Irrelevant"]=""
    blocked: bool=False
    monitor: bool=False
    version_id: int | None=None


@router.patch("/{context_id}/leads/{lead_id}")
def review(context_id: UUID,lead_id: UUID,body: Review,actor: CurrentUserAccount,db: Session=Depends(get_db)):
    row=require_lead(db,actor,context_id,lead_id)
    if body.version_id and row.lock_version!=body.version_id:
        raise HTTPException(409,"Lead changed. Refresh before saving.")
    prior=row.status
    row.status,row.notes=body.status,body.notes
    flow={**(row.workflow or {}),**body.model_dump(mode="json",exclude={"status","notes","version_id"},exclude_unset=True)}
    if flow.get("follow_up") != (row.workflow or {}).get("follow_up"):
        flow.pop("notified",None)
    if body.status in ("Contacted","Responded","Converted"):
        flow.setdefault("sent",utc_now().isoformat())
    if flow.get("blocked") or body.status in ("Dismissed","Closed","Contacted","Responded","Converted"):
        flow["draft"]=None
    row.workflow=flow
    history(row,"Review",utc_now(),status=body.status,reason=body.reason)
    commit(db,actor,context_id,"review",lead=str(lead_id),previous=prior,status=row.status)
    return serialize(row)


@router.post("/{context_id}/leads/{lead_id}/outreach")
def respond(context_id: UUID,lead_id: UUID,body: outreach.DraftAction,actor: CurrentUserAccount,db: Session=Depends(get_db)):
    action={"approve":"approve","publish":"publish","manual":"review"}.get(body.action,"draft")
    if action == "draft":
        from .deps import require_operation
        require_operation(db, actor, "opportunities", "outreach." + body.action)
    context=check(db,actor,context_id,action)
    row=require_lead(db,actor,context_id,lead_id,action)
    if action == "publish" and getattr(get_settings(), "OPPORTUNITY_BROWSER_ONLY", False):
        raise HTTPException(409, "API publishing is paused.")
    connected=[name for name,on in connections(db,actor,context_id).items() if on]
    outreach.handle(db,actor,context,row,body,get_settings(),utc_now(),connected)
    return serialize(row)


class Sender(Strict):
    sender: str=Field(max_length=100)
    connected: bool


@router.post("/{context_id}/accounts")
def account(context_id: UUID,body: Sender,actor: CurrentUserAccount,db: Session=Depends(get_db)):
    check(db,actor,context_id,"connect")
    settings=get_settings()
    token=outreach.senders(settings,context_id).get(body.sender)
    if not token:
        raise HTTPException(404,"Account is not provisioned for this company.")
    if body.connected:
        if getattr(settings, "OPPORTUNITY_BROWSER_ONLY", False):
            raise HTTPException(409, "Platform account verification is paused.")
        with httpx.Client(timeout=10,follow_redirects=False) as client:
            outreach.verify(client,body.sender,token,settings)
    else:
        for lead in db.scalars(scoped(OpportunityLead,actor,context_id)):
            if ((lead.workflow or {}).get("draft") or {}).get("sender")==body.sender:
                lead.workflow={**lead.workflow,"draft":None}
    commit(db,actor,context_id,"sender",sender=body.sender,connected=body.connected)
    return connections(db,actor,context_id)


@router.get("/{context_id}/analytics")
def insights(context_id: UUID,actor: CurrentUserAccount,days: int=Query(30,ge=1,le=365),
             export: bool=False,db: Session=Depends(get_db)):
    check(db,actor,context_id,"analytics")
    if export:
        check(db,actor,context_id,"export")
    return analytics.report(db,actor,context_id,utc_now(),days)
