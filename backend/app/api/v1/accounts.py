"""Super Admin account provisioning and explicit administrative access grants."""

from datetime import timezone, timedelta
from app.api.v1.deps import validate_policy, require_user_action
import secrets
from sqlalchemy.exc import IntegrityError
from app.modules.identity.sessions import lock, issue, check_session, event
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.deps import CurrentUserAccount, has_feature_permission, require_roles
from app.api.v1.schemas import (
    AccountCreateRequest,
    AccountDTO,
    AccountStatusHistoryDTO,
    AccountStatusRequest,
    AdminAccessGrantDTO,
    AdminAccessGrantRequest,
    PasswordResetRequest,
    FeaturePermissionDTO,
    FeaturePermissionRequest,
)
from app.db.revision13.base import utc_now
from app.db.revision13.models import (
    AccountStatusHistory,
    AdminAccessGrant,
    AuditEvent,
    FeaturePermission,
    UserAccount,
)
from app.db.session import get_db
from app.modules.identity.access import authorize_owner_access, provision_account, set_account_status

router = APIRouter(prefix="/api/v1", tags=["Revision 13 accounts"])
SuperAdmin = Depends(require_roles("SUPER_ADMIN"))


@router.get("/accounts", response_model=list[AccountDTO])
def list_accounts(
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
    offset: int = Query(0, ge=0),
    limit: int = Query(200, ge=1, le=200),
    search: str | None = Query(default=None, max_length=160),
    role: str | None = Query(default=None, pattern=r"^(SUPER_ADMIN|ADMIN|USER)$"),
    is_active: bool | None = None,
) -> list[AccountDTO]:
    if actor.user_role != "SUPER_ADMIN" and not has_feature_permission(db, actor, "admin.users", "read"):
        raise HTTPException(status_code=403, detail="Account monitoring permission required")
    db.add(AuditEvent(actor_user_id=actor.id, action="account.listed", entity_type="user_account"))
    db.commit()
    query = select(UserAccount)
    if actor.user_role == "ADMIN":
        query = query.where(UserAccount.user_role == "USER")
    if search:
        normalized = f"%{search.strip().casefold()}%"
        query = query.where(
            (UserAccount.username.ilike(normalized)) | (UserAccount.login_id.ilike(normalized))
        )
    if role:
        query = query.where(UserAccount.user_role == role)
    if is_active is not None:
        query = query.where(UserAccount.is_active == int(is_active))
    accounts = db.scalars(
        query.order_by(UserAccount.datecreated, UserAccount.login_id).offset(offset).limit(limit)
    ).all()
    return [AccountDTO.model_validate(item) for item in accounts]


@router.get("/accounts/{account_id}", response_model=AccountDTO)
def get_account(
    account_id: uuid.UUID,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> AccountDTO:
    account = db.get(UserAccount, account_id)
    if account is None:
        raise HTTPException(status_code=404, detail="Account not found")
    if actor.id != account.id:
        authorize_owner_access(
            db,
            actor=actor,
            target_owner_id=account.id,
            scope="account:read",
            entity_type="user_account",
            entity_id=account.id,
        )
    return AccountDTO.model_validate(account)


def recent(db, actor):
    check_session(db, actor, actor.current_session_id, recent=True)


def issued(db, account, state, actor, hours):
    result = issue(db, account, state, actor, hours)
    return {**AccountDTO.model_validate(account).model_dump(), **result}


def can_create(actor: CurrentUserAccount, db: Session = Depends(get_db)):
    require_user_action(db, actor, "create", "USER")


@router.post("/accounts", status_code=201, dependencies=[Depends(can_create)])
def create_account(
    body: AccountCreateRequest, actor: CurrentUserAccount, db: Session = Depends(get_db)
):
    require_user_action(db, actor, "create", body.user_role)
    recent(db, actor)
    try:
        account = provision_account(
            db,
            username=body.username,
            login_id=body.login_id,
            user_role=body.user_role,
            initial_password=secrets.token_urlsafe(32),
            actor=actor,
            commit=False,
        )
        account, state = lock(db, account.id)
        state.purpose = "initial"
        if not has_feature_permission(db, actor, "admin.users", "issue"):
            db.commit()
            return {**AccountDTO.model_validate(account).model_dump(), "awaiting_issuance": True}
        return issued(db, account, state, actor, body.hours)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            409, "Login ID already exists. Check Users before reissuing credentials."
        ) from None


@router.patch("/accounts/{account_id}/status", response_model=AccountDTO)
def update_account_status(
    account_id: uuid.UUID,
    body: AccountStatusRequest,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
):
    recent(db, actor)
    account, _ = lock(db, account_id)
    updated = set_account_status(
        db, account=account, is_active=body.is_active, actor=actor, reason=body.reason, offboard=body.revoke
    )
    return AccountDTO.model_validate(updated)


@router.post("/accounts/{account_id}/credentials/regenerate")
@router.post("/accounts/{account_id}/password-reset")
def reset_password(
    account_id: uuid.UUID,
    body: PasswordResetRequest,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
):
    recent(db, actor)
    account, state = lock(db, account_id)
    first = state.purpose == "initial" and state.issued_at is None
    require_user_action(db, actor, "issue" if first else "reset", account.user_role)
    if account.user_role == "SUPER_ADMIN":
        raise HTTPException(403, "Use platform recovery")
    if not body.reason.strip():
        raise HTTPException(422, "Provide a reason")
    if body.generation != state.generation:
        raise HTTPException(409, "Credentials changed. Refresh before continuing.")
    event(db, account, "initial_issue" if first else "password_reset", actor, reason=body.reason.strip())
    return issued(db, account, state, actor, body.hours)


@router.get("/accounts/{account_id}/status-history", response_model=list[AccountStatusHistoryDTO])
def account_status_history(
    account_id: uuid.UUID,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> list[AccountStatusHistoryDTO]:
    if actor.user_role != "SUPER_ADMIN" and not has_feature_permission(db, actor, "admin.users", "read"):
        raise HTTPException(status_code=403, detail="Account monitoring permission required")
    target = db.get(UserAccount, account_id)
    if not target or (actor.user_role == "ADMIN" and target.user_role != "USER"):
        raise HTTPException(status_code=404, detail="Account not found")
    db.add(
        AuditEvent(
            actor_user_id=actor.id,
            subject_owner_id=account_id,
            action="account.status_history_read",
            entity_type="account_status_history",
            entity_id=account_id,
        )
    )
    db.commit()
    rows = db.scalars(
        select(AccountStatusHistory)
        .where(AccountStatusHistory.user_id == account_id)
        .order_by(AccountStatusHistory.changed_at)
    ).all()
    result = [AccountStatusHistoryDTO.model_validate(item) for item in rows]
    if actor.user_role != "SUPER_ADMIN":
        for record in result:
            record.reason = None
    return result


def serialize_grant_change(db):
    # SQLite ignores SELECT FOR UPDATE. Take its writer reservation before reading
    # the active set. PostgreSQL serializes approvals via the ordered account locks.
    connection = db.connection()
    if connection.dialect.name == "sqlite" and not connection.connection.driver_connection.in_transaction:
        connection.exec_driver_sql("BEGIN IMMEDIATE")


@router.post("/admin/access-grants", response_model=AdminAccessGrantDTO, status_code=status.HTTP_201_CREATED)
def create_access_grant(
    body: AdminAccessGrantRequest,
    actor: UserAccount = SuperAdmin,
    db: Session = Depends(get_db),
) -> AdminAccessGrantDTO:
    recent(db, actor)
    from .deps import delegation_enabled
    if not delegation_enabled("owner:read"):
        raise HTTPException(403, "Support grants are disabled for this rollout.")
    serialize_grant_change(db)
    accounts = {row.id: row for row in db.scalars(
        select(UserAccount).where(UserAccount.id.in_([body.grantee_user_id, body.target_user_id]))
        .order_by(UserAccount.id).with_for_update().execution_options(populate_existing=True)
    )}
    grantee, target = accounts.get(body.grantee_user_id), accounts.get(body.target_user_id)
    if grantee is None or target is None:
        raise HTTPException(status_code=404, detail="Account not found")
    if grantee.user_role not in {"ADMIN", "SUPER_ADMIN"}:
        raise HTTPException(status_code=422, detail="Access grants can only be assigned to Admin accounts")
    if actor.id == grantee.id or target.id == grantee.id or not grantee.is_active or not target.is_active:
        raise HTTPException(403, "Choose a different active recipient and owner. Self-approval is prohibited.")
    if grantee.user_role == "ADMIN" and target.user_role != "USER":
        raise HTTPException(403, "Admin access is limited to User records.")
    now = utc_now()
    expires_at = body.expires_at.astimezone(timezone.utc) if body.expires_at else now + timedelta(hours=1)
    if not body.reason.strip() or not now < expires_at <= now + timedelta(hours=24):
        raise HTTPException(422, "Provide a reason and an expiry within 24 hours.")
    scopes = body.scopes
    if body.resource_id:
        from app.db.revision13.models import BrandProfile, BrandSet, CompanyContext, Competitor, geo_runs
        if len(scopes) != 1:
            raise HTTPException(422, "Choose one scope for a specific record.")
        scope = scopes[0]
        if scope == "account:read":
            owner = body.resource_id
        elif scope == "geo.read":
            owner = db.scalar(select(geo_runs.c.owner).where(geo_runs.c.id == body.resource_id))
        else:
            model = {"company_context:read": CompanyContext, "competitor:read": Competitor,
                     "brand_profile:read": BrandProfile, "brand_idea:read": BrandSet}[scope]
            owner = db.scalar(select(model.owner_user_id).where(model.id == body.resource_id))
        if owner != target.id:
            raise HTTPException(422, "Choose a record belonging to this owner.")
        scopes = [f"{scope}@{body.resource_id}"]
    active = db.scalars(select(AdminAccessGrant).where(
        AdminAccessGrant.grantee_user_id == grantee.id, AdminAccessGrant.target_user_id == target.id,
        AdminAccessGrant.revoked_at.is_(None), AdminAccessGrant.expires_at > now
    ).with_for_update())
    for previous in active:
        for old in previous.scopes:
            if any(old == new or old.startswith(new + "@") or new.startswith(old + "@") for new in scopes):
                raise HTTPException(409, "Overlapping grant already active. Review or revoke it first.")
    grant = AdminAccessGrant(
        grantee_user_id=grantee.id,
        grantee_role=grantee.user_role,
        target_user_id=target.id,
        granted_by_user_id=actor.id,
        scopes=scopes,
        expires_at=expires_at,
    )
    db.add(grant)
    db.flush()
    db.add(
        AuditEvent(
            actor_user_id=actor.id,
            subject_owner_id=target.id,
            action="owner_access.grant_created",
            entity_type="admin_access_grant",
            entity_id=grant.id,
            details={"grantee_user_id": str(grantee.id), "scopes": scopes, "reason": body.reason.strip(), "expires_at": expires_at.isoformat()},
        )
    )
    db.commit()
    db.refresh(grant)
    return AdminAccessGrantDTO.model_validate(grant)


@router.delete("/admin/access-grants/{grant_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_access_grant(
    grant_id: uuid.UUID,
    actor: UserAccount = SuperAdmin,
    db: Session = Depends(get_db),
) -> None:
    recent(db, actor)
    serialize_grant_change(db)
    grant = db.get(AdminAccessGrant, grant_id, with_for_update=True)
    if grant is None:
        raise HTTPException(status_code=404, detail="Access grant not found")
    if grant.revoked_at is not None:
        raise HTTPException(status_code=409, detail="Access grant is already revoked")
    grant.revoked_at = utc_now()
    db.add(
        AuditEvent(
            actor_user_id=actor.id,
            subject_owner_id=grant.target_user_id,
            action="owner_access.grant_revoked",
            entity_type="admin_access_grant",
            entity_id=grant.id,
        )
    )
    db.commit()


@router.get("/admin/feature-permissions", response_model=list[FeaturePermissionDTO])
def list_feature_permissions(
    actor: UserAccount = SuperAdmin,
    db: Session = Depends(get_db),
) -> list[FeaturePermissionDTO]:
    rows = db.scalars(
        select(FeaturePermission).order_by(
            FeaturePermission.principal_role,
            FeaturePermission.feature,
            FeaturePermission.action,
        )
    ).all()
    return [FeaturePermissionDTO.model_validate(row) for row in rows]


@router.put("/admin/feature-permissions", response_model=FeaturePermissionDTO)
def set_feature_permission(
    body: FeaturePermissionRequest,
    actor: UserAccount = SuperAdmin,
    db: Session = Depends(get_db),
) -> FeaturePermissionDTO:
    recent(db, actor)
    validate_policy(body.principal_role, body.feature, body.action)
    permission = db.scalar(
        select(FeaturePermission).where(
            FeaturePermission.principal_role == body.principal_role,
            FeaturePermission.feature == body.feature,
            FeaturePermission.action == body.action,
        )
    )
    previous = permission.is_enabled if permission else None
    if permission is None:
        permission = FeaturePermission(
            principal_role=body.principal_role,
            feature=body.feature,
            action=body.action,
            is_enabled=body.is_enabled,
            changed_by_user_id=actor.id,
            changed_at=utc_now(),
        )
        db.add(permission)
    else:
        permission.is_enabled = body.is_enabled
        permission.changed_by_user_id = actor.id
        permission.changed_at = utc_now()
    db.flush()
    db.add(
        AuditEvent(
            actor_user_id=actor.id,
            action="feature_permission.changed",
            entity_type="feature_permission",
            entity_id=permission.id,
            details={
                "previous": previous,
                "principal_role": body.principal_role,
                "feature": body.feature,
                "action": body.action,
                "is_enabled": body.is_enabled,
            },
        )
    )
    db.commit()
    db.refresh(permission)
    return FeaturePermissionDTO.model_validate(permission)
