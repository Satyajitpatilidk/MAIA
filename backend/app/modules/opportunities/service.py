"""Authorization, owned context and transaction helpers."""
from fastapi import HTTPException
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError

from app.api.v1.deps import has_feature_permission
from app.db.revision13.models import (
    AuditEvent, CompanyOffering, CompanyProduct, OpportunityLead, OpportunityWorkspace, Competitor,
)
from app.modules.competitors.service import ensure_owned_context
from .discovery import Configuration

def require_schema(db):
    """Keep the rest of the API available while the deployment awaits migration."""
    connection = db.connection()
    if connection.dialect.name == "postgresql":
        present = db.scalar(text("""
            SELECT to_regclass('public.misa_opportunity_workspaces') IS NOT NULL
               AND to_regclass('public.misa_opportunity_leads') IS NOT NULL
               AND to_regclass('public.misa_opportunity_campaigns') IS NOT NULL
               AND to_regclass('public.misa_opportunity_runs') IS NOT NULL
        """))
    else:
        inspector = inspect(connection)
        present = all(inspector.has_table("misa_opportunity_" + name)
                      for name in ("workspaces", "leads", "campaigns", "runs"))
    if not present:
        raise HTTPException(503, "Opportunity Intelligence requires database migration r13_0015. "
                                 "Ask the database administrator to complete the upgrade.")


def check(db, actor, context_id, action="read"):
    if not has_feature_permission(db, actor, "company_context", "read") or not all(
        has_feature_permission(db, actor, "opportunities", a) for a in {"read", action}
    ):
        raise HTTPException(403, "Opportunity permission required")
    context = ensure_owned_context(db, actor.id, context_id)
    require_schema(db)
    return context


def offerings(db, actor, context_id, selected=None):
    items = db.scalars(select(CompanyOffering).where(
        CompanyOffering.owner_user_id == actor.id,
        CompanyOffering.company_context_id == context_id,
    ).order_by(CompanyOffering.name)).all()
    # Older contexts can still carry products outside the newer offering collection.
    names = {item.name.casefold() for item in items if item.offering_type == "PRODUCT"}
    items.extend(item for item in db.scalars(select(CompanyProduct).where(
        CompanyProduct.owner_user_id == actor.id, CompanyProduct.company_context_id == context_id,
    ).order_by(CompanyProduct.name)) if item.name.casefold() not in names)
    if selected and set(selected) - {item.id for item in items}:
        raise HTTPException(422, "An offering is unavailable. Refresh your selection.")
    return [item for item in items if not selected or item.id in selected]


def configuration(db, context_id):
    row = db.get(OpportunityWorkspace, context_id)
    if not row:
        return Configuration()
    # Bookmarks are company data, never search inputs or campaign snapshots.
    values = dict(row.configuration)
    values.pop("_reddit_links", None)
    return Configuration(**values, revision=row.revision)


def commit(db, actor, context_id, action, **details):
    db.add(AuditEvent(actor_user_id=actor.id, subject_owner_id=actor.id,
                      entity_type="company_context", entity_id=context_id,
                      action="opportunities." + action, details=details))
    try:
        db.commit()
    except (IntegrityError, StaleDataError):
        db.rollback()
        raise HTTPException(409, "Workspace changed. Reload and try again.")


def serialize(row):
    return {**row.assessment, "id": row.id, "published": row.published_at,
            "status": row.status, "notes": row.notes, "workflow": row.workflow or {}, "version_id": row.lock_version}



def scoped(model, actor, context_id):
    return select(model).where(model.owner_user_id == actor.id, model.company_context_id == context_id)


def rivals(db, actor, context_id):
    if not has_feature_permission(db, actor, "competitors", "read"):
        return []
    return db.scalars(scoped(Competitor, actor, context_id).where(Competitor.approval_status == "APPROVED")).all()


def require_lead(db, actor, context_id, lead_id, action="review"):
    check(db, actor, context_id, action)
    row = db.scalar(scoped(OpportunityLead, actor, context_id).where(OpportunityLead.id == lead_id))
    if row is None or row.assessment.get("removed"):
        raise HTTPException(404, "Opportunity not found")
    return row


def history(row, event, now, **details):
    flow = row.workflow or {}
    entry = {"event": event, "at": now.isoformat(), **details}
    row.workflow = {**flow, "history": [*flow.get("history", [])[-99:], entry]}
