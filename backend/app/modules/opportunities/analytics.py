"""Aggregate owned records only. Exports omit posts, identities, drafts and notes."""
from collections import Counter, defaultdict
from datetime import timedelta

from app.db.revision13.models import OpportunityLead, OpportunityRun
from .service import scoped


def report(db, actor, cid, now, days):
    start = now - timedelta(days=days)
    runs = db.scalars(scoped(OpportunityRun,actor,cid).where(OpportunityRun.created_at>=start)).all()
    leads = db.scalars(scoped(OpportunityLead,actor,cid).where(OpportunityLead.published_at>=start)).all()
    tables = defaultdict(lambda: defaultdict(Counter))
    counts, trends, losses = Counter(), Counter(), Counter()
    hours = []
    for run in runs:
        d = run.details
        counts["runs"] += 1
        counts["retrieved"] += d["retrieved"]
        counts["duplicates"] += d["duplicates"]
        counts["reserved_cents"] += d["reserved"]
        counts["incomplete"] += int(run.status!="Completed")
        tables["Campaign"][d["name"]].update(runs=1,retrieved=d["retrieved"],matches=len(d["ids"]))
        for source, data in d["checkpoints"].items():
            tables["Source"][source].update(runs=1,retrieved=data["rows"])
    for lead in leads:
        a, flow = lead.assessment, lead.workflow or {}
        if a.get("outdated"):
            continue
        counts["qualified"] += 1
        score = a["score"]
        counts["hot" if score >= 85 else "warm" if score >= 70 else "potential" if score>=50 else "insight"] += 1
        events = flow.get("history",[])
        statuses = {e.get("status") for e in events} | {lead.status}
        won = int("Converted" in statuses)
        responded = int("Responded" in statuses or won)
        contacted = int("Contacted" in statuses or responded or bool(flow.get("sent")))
        if flow.get("sent"):
            from datetime import datetime
            hours.append((datetime.fromisoformat(flow["sent"])-lead.published_at).total_seconds()/3600)
        counts.update(contacted=contacted,responded=responded,converted=won)
        if lead.status in ("Closed","Dismissed"):
            losses[flow.get("reason") or "Unspecified"] += 1
        for dimension, values in (("Platform",["X" if lead.source_key.startswith("x:") else "Reddit"]),
                                  ("Offering",[a["offering"]]),("Intent",[a["intent"]]),
                                  ("Competitor",[a.get("competitor")]),("Source",a["sources"]),("Query",a["queries"])):
            for label in filter(None,values):
                tables[dimension][label].update(leads=1,contacted=contacted,converted=won)
        for term in a["terms"]:
            if len(term)<=50:
                trends[(a["offering"],term.casefold())]+=1
    counts["response_pct"]=round(100*counts["responded"]/max(1,counts["contacted"]),1)
    counts["conversion_pct"]=round(100*counts["converted"]/max(1,counts["qualified"]),1)
    counts["reserved_per_lead_cents"]=round(counts["reserved_cents"]/max(1,counts["qualified"]),1)
    return {"days":days,"as_of":now,"counts":dict(counts),"losses":dict(losses),
            "hours_to_contact":round(sum(hours)/len(hours),1) if hours else None,
            "dimensions":[{"group":g,"name":k,**v} for g,rows in tables.items() for k,v in rows.items()],
            "topics":[{"offering":o,"term":t,"count":n,
                       "idea":f"What should businesses check about {t} before choosing {o}?"}
                      for (o,t),n in trends.most_common(20)]}
