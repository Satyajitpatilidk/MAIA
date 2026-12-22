"""Role changes and delegated operational controls. All writes require recent authentication."""
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.api.v1.deps import CurrentUserAccount, has_feature_permission, require_roles, catalog, validate_policy
from app.db.revision13.base import utc_now
from app.db.revision13.models import (
    AdminAccessGrant, AuditEvent, FeaturePermission, ResearchJob, UserAccount, UserPermissionOverride,
)
from app.db.session import get_db
from app.modules.identity.access import ADMIN_SCOPES
from app.modules.identity.sessions import check_session, lock, revoke

router = APIRouter(prefix="/api/v1/admin", tags=["Roles and delegation"])
sa = Depends(require_roles("SUPER_ADMIN"))


class Reason(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    reason: str = Field(min_length=1, max_length=500)


class RoleChange(Reason):
    expected: Literal["USER", "ADMIN"]
    role: Literal["USER", "ADMIN"]


class Policy(Reason):
    role: Literal["USER", "ADMIN"]
    account: UUID | None = None
    feature: str
    action: str
    expected: bool | None
    enabled: bool | None


def rollout_preview(db):
    from .deps import decision
    from app.core.config import get_settings
    from collections import defaultdict
    personal = defaultdict(dict)
    roles = defaultdict(dict)
    for row in db.scalars(select(UserPermissionOverride)):
        personal[row.owner_user_id][row.feature, row.action] = row.is_enabled
    for row in db.scalars(select(FeaturePermission)):
        roles[row.principal_role][row.feature, row.action] = row.is_enabled
    changes = []
    for uid, role in db.execute(select(UserAccount.id, UserAccount.user_role).where(UserAccount.is_active == 1)):
        if role == "SUPER_ADMIN":
            changes.append({"id": uid, "role": role, "current": ["platform administration"],
                            "added": [], "removed": []})
            continue

        def snapshot(stage):
            return sorted(f"{f}:{a}" for f, a in catalog(role, True)
                          if decision(role, (f, a), personal[uid], roles[role], stage=stage))
        baseline, current, full = snapshot("protected"), snapshot(None), snapshot("delegation")
        changes.append({"id": uid, "role": role, "current": current,
                        "added": sorted(set(full) - set(baseline)), "removed": sorted(set(baseline) - set(full))})
    return {"stage": get_settings().ROLE_ROLLOUT, "changes": changes}


@router.get("/access-grants")
def grants(actor: UserAccount = sa, db: Session = Depends(get_db)):
    rows = db.scalars(select(AdminAccessGrant).where(
        AdminAccessGrant.revoked_at.is_(None), AdminAccessGrant.expires_at > utc_now()
    ).order_by(AdminAccessGrant.expires_at)).all()
    from app.modules.identity.operations import activity, RULES
    started, observations = activity()
    return {"observed_since": started, "observations": [
        {"account": uid, "permission": key, "time": when} for (uid, key), when in observations
    ], "tracked": sorted(":".join(pair) for pair in RULES),
        "preview": rollout_preview(db), "scopes": sorted(ADMIN_SCOPES), "items": rows, "issuer": actor.id}


@router.post("/users/{uid}/role")
def change_role(uid: UUID, body: RoleChange, actor: UserAccount = sa, db: Session = Depends(get_db)):
    check_session(db, actor, actor.current_session_id, recent=True)
    target, state = lock(db, uid)
    if target.user_role == "SUPER_ADMIN" or uid == actor.id:
        raise HTTPException(403, "Protected account")
    if target.user_role != body.expected or body.role == target.user_role:
        raise HTTPException(409, "Role changed. Refresh the directory.")
    if body.role == "ADMIN" and (not target.is_active or state.temporary_hash or state.purpose):
        raise HTTPException(409, "Finish password setup and activate the account before promotion.")
    # A composite foreign key binds grants to the recipient role. Archive grant IDs in the audit.
    old = list(db.scalars(select(AdminAccessGrant.id).where(AdminAccessGrant.grantee_user_id == uid)))
    db.execute(delete(AdminAccessGrant).where(AdminAccessGrant.grantee_user_id == uid))
    db.execute(update(AdminAccessGrant).where(
        AdminAccessGrant.target_user_id == uid, AdminAccessGrant.revoked_at.is_(None)
    ).values(revoked_at=utc_now()))
    db.execute(delete(UserPermissionOverride).where(
        UserPermissionOverride.owner_user_id == uid,
        UserPermissionOverride.feature.like("admin.%")
    ))
    revoke(db, target, "role changed")
    target.user_role = body.role
    db.add(AuditEvent(actor_user_id=actor.id, subject_owner_id=uid, entity_id=uid,
                      entity_type="role", action="role.changed",
                      details={"from": body.expected, "to": body.role, "reason": body.reason,
                               "retired_grants": [str(i) for i in old]}))
    db.commit()
    return {"role": body.role}


class PolicyEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    feature: str
    action: str
    expected: bool | None
    enabled: bool | None


class PolicyBatch(Reason):
    role: Literal["USER", "ADMIN"]
    account: UUID | None = None
    changes: list[PolicyEdit] = Field(min_length=1, max_length=200)


class Preview(BaseModel):
    role: Literal["USER", "ADMIN"]
    account: UUID | None = None
    changes: list[PolicyEdit] = Field(min_length=1, max_length=200)


@router.post("/policy/preview")
def preview_policy(body: Preview, actor: UserAccount = sa, db: Session = Depends(get_db)):
    """Show effective changes including inherited actions and retained personal exceptions."""
    from collections import defaultdict
    from .deps import decision
    from app.modules.identity.permission_risk import describe
    role = body.role
    personal = defaultdict(dict)
    query = select(UserAccount.id).where(UserAccount.user_role == role)
    if body.account:
        query = query.where(UserAccount.id == body.account)
    else:
        query = query.where(UserAccount.is_active == 1)
    accounts = db.scalars(query).all()
    if body.account and not accounts:
        raise HTTPException(409, "Account role changed. Refresh permissions.")
    for row in db.scalars(select(UserPermissionOverride).where(UserPermissionOverride.owner_user_id.in_(query))):
        personal[row.owner_user_id][row.feature, row.action] = row.is_enabled
    roles = {(row.feature, row.action): row.is_enabled for row in db.scalars(
        select(FeaturePermission).where(FeaturePermission.principal_role == role))}
    proposed = dict(personal[body.account] if body.account else roles)
    for item in body.changes:
        pair = item.feature, item.action
        validate_policy(role, *pair, individual=bool(body.account))
        if proposed.get(pair) != item.expected:
            raise HTTPException(409, "Policy changed. Refresh permissions.")
        if item.enabled is None:
            proposed.pop(pair, None)
        else:
            proposed[pair] = item.enabled
    totals = defaultdict(int)
    affected = 0
    for uid in accounts:
        changed = False
        for pair in catalog(role, True):
            before = decision(role, pair, personal[uid], roles)
            after = decision(role, pair, proposed if body.account else personal[uid],
                             roles if body.account else proposed)
            if before != after:
                totals[pair, after] += 1
                changed = True
        affected += int(changed)
    return {"affected": affected, "evaluated": len(accounts),
            "changes": [{**describe(*pair), "enabled": enabled, "count": count}
                        for (pair, enabled), count in sorted(totals.items())]}


@router.get("/policy/history")
def policy_history(before: int | None = None, actor: UserAccount = sa, db: Session = Depends(get_db)):
    query = select(AuditEvent).where(AuditEvent.action.in_(
        ["permission.batch", "permission.changed", "user_permission.changed", "feature_permission.changed"]))
    if before is not None:
        query = query.where(AuditEvent.id < before)
    rows = db.scalars(query.order_by(AuditEvent.id.desc()).limit(251)).all()
    items = []
    for event in rows[:250]:
        d = event.details or {}
        if event.action == "permission.changed" and d.get("summarized"):
            continue
        edits = d.get("changes") or [dict(feature=d.get("feature"), action=d.get("action"),
            expected=d.get("expected", d.get("previous")), enabled=d.get("enabled", d.get("is_enabled")))]
        items.append(dict(id=event.id, time=event.created_at, actor=event.actor_user_id,
            role=d.get("role", d.get("principal_role")), account=d.get("account") or event.subject_owner_id,
            changes=edits, reason=d.get("reason"), batch=d.get("batch_id")))
        if len(items) == 25:
            break
    cursor = event.id if rows and (len(items) == 25 or len(rows) > 250) else None
    return {"items": items, "before": cursor}


def _apply_policy(db, actor, body: Policy, batch_id: str):
    validate_policy(body.role, body.feature, body.action, individual=bool(body.account))
    if body.account:
        target = db.get(UserAccount, body.account, with_for_update=True, populate_existing=True)
        if not target or target.user_role != body.role:
            raise HTTPException(409, "Account role changed. Refresh permissions.")
        model, key = UserPermissionOverride, {"owner_user_id": body.account}
    else:
        model, key = FeaturePermission, {"principal_role": body.role}
    key.update(feature=body.feature, action=body.action)
    row = db.scalar(select(model).filter_by(**key).with_for_update())
    current = row.is_enabled if row else None
    if current != body.expected:
        raise HTTPException(409, "Policy changed. Refresh permissions.")
    if body.enabled is None:
        if row:
            db.delete(row)
    else:
        if row is None:
            row = model(**key)
            db.add(row)
        row.is_enabled = body.enabled
        row.changed_at, row.changed_by_user_id = utc_now(), actor.id
    db.add(AuditEvent(actor_user_id=actor.id, subject_owner_id=body.account,
                      action="permission.changed", entity_type="policy",
                      details={**body.model_dump(mode="json"), "batch_id": batch_id, "summarized": True}))


@router.put("/policy")
def policy(body: Policy | PolicyBatch, actor: UserAccount = sa, db: Session = Depends(get_db)):
    check_session(db, actor, actor.current_session_id, recent=True)
    changes = [body] if isinstance(body, Policy) else [
        Policy(role=body.role, account=body.account, reason=body.reason, **item.model_dump())
        for item in body.changes
    ]
    if len({(item.feature, item.action) for item in changes}) != len(changes):
        raise HTTPException(422, "Duplicate permission in batch.")
    batch_id = str(uuid4())
    from sqlalchemy.exc import IntegrityError
    try:
        with db.no_autoflush:
            for item in sorted(changes, key=lambda row: (row.feature, row.action)):
                _apply_policy(db, actor, item, batch_id)
            db.add(AuditEvent(actor_user_id=actor.id, subject_owner_id=body.account,
                action="permission.batch", entity_type="policy", details={
                    "batch_id": batch_id, "role": body.role, "reason": body.reason,
                    "account": str(body.account) if body.account else None,
                    "changes": [item.model_dump(include={"feature", "action", "enabled", "expected"})
                                for item in changes]}))
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Policy changed. Refresh permissions.") from None
    return {"saved": True}


def jobs_for(actor):
    query = select(ResearchJob).join(UserAccount, UserAccount.id == ResearchJob.owner_user_id).where(
        ResearchJob.status.in_(("RUNNING", "RETRYING", "QUEUED")), ResearchJob.stop_requested.is_(False))
    return query.where(UserAccount.user_role == "USER") if actor.user_role == "ADMIN" else query


@router.get("/active-jobs")
def jobs(actor: CurrentUserAccount, db: Session = Depends(get_db)):
    if not has_feature_permission(db, actor, "admin.monitoring", "read"):
        raise HTTPException(403, "Monitoring permission required")
    return [{"id": j.id, "status": j.status, "updated": j.updated_at}
            for j in db.scalars(jobs_for(actor).order_by(ResearchJob.updated_at).limit(100))]


@router.post("/active-jobs/{job_id}/stop")
def stop(job_id: UUID, body: Reason, actor: CurrentUserAccount, db: Session = Depends(get_db)):
    if not all(has_feature_permission(db, actor, "admin.monitoring", a) for a in ("read", "stop")):
        raise HTTPException(403, "Job control permission required")
    check_session(db, actor, actor.current_session_id, recent=True)
    job = db.scalar(jobs_for(actor).where(ResearchJob.id == job_id).with_for_update())
    if not job:
        raise HTTPException(404, "Active job not found")
    job.stop_requested, job.pause_requested = True, False
    job.updated_at = utc_now()
    db.add(AuditEvent(actor_user_id=actor.id, subject_owner_id=job.owner_user_id,
                      entity_id=job.id, entity_type="research_job",
                      action="support.job_stopped", details={"reason": body.reason}))
    db.commit()
    return {"requested": True}
