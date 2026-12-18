"""Super Admin account provisioning and explicit administrative access grants."""

from datetime import timezone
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


@router.post("/accounts", status_code=201)
def create_account(
    body: AccountCreateRequest, actor: UserAccount = SuperAdmin, db: Session = Depends(get_db)
):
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
    actor: UserAccount = SuperAdmin,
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
    actor: UserAccount = SuperAdmin,
    db: Session = Depends(get_db),
):
    recent(db, actor)
    account, state = lock(db, account_id)
    if account.user_role == "SUPER_ADMIN":
        raise HTTPException(403, "Use platform recovery")
    if not body.reason.strip():
        raise HTTPException(422, "Provide a reason")
    if body.generation != state.generation:
        raise HTTPException(409, "Credentials changed. Refresh before continuing.")
    event(db, account, "password_reset", actor, reason=body.reason.strip())
    return issued(db, account, state, actor, body.hours)


@router.get("/accounts/{account_id}/status-history", response_model=list[AccountStatusHistoryDTO])
def account_status_history(
    account_id: uuid.UUID,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> list[AccountStatusHistoryDTO]:
    if actor.user_role != "SUPER_ADMIN" and not has_feature_permission(db, actor, "admin.users", "read"):
        raise HTTPException(status_code=403, detail="Account monitoring permission required")
    if db.get(UserAccount, account_id) is None:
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
    return [AccountStatusHistoryDTO.model_validate(item) for item in rows]


@router.post("/admin/access-grants", response_model=AdminAccessGrantDTO, status_code=status.HTTP_201_CREATED)
def create_access_grant(
    body: AdminAccessGrantRequest,
    actor: UserAccount = SuperAdmin,
    db: Session = Depends(get_db),
) -> AdminAccessGrantDTO:
    grantee = db.get(UserAccount, body.grantee_user_id)
    target = db.get(UserAccount, body.target_user_id)
    if grantee is None or target is None:
        raise HTTPException(status_code=404, detail="Account not found")
    if grantee.user_role not in {"ADMIN", "SUPER_ADMIN"}:
        raise HTTPException(status_code=422, detail="Access grants can only be assigned to Admin accounts")
    expires_at = body.expires_at.astimezone(timezone.utc) if body.expires_at else None
    if expires_at is not None and expires_at <= utc_now():
        raise HTTPException(status_code=422, detail="expires_at must be in the future")
    grant = AdminAccessGrant(
        grantee_user_id=grantee.id,
        grantee_role=grantee.user_role,
        target_user_id=target.id,
        granted_by_user_id=actor.id,
        scopes=body.scopes,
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
            details={"grantee_user_id": str(grantee.id), "scopes": body.scopes},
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
    grant = db.get(AdminAccessGrant, grant_id)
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
    permission = db.scalar(
        select(FeaturePermission).where(
            FeaturePermission.principal_role == body.principal_role,
            FeaturePermission.feature == body.feature,
            FeaturePermission.action == body.action,
        )
    )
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
