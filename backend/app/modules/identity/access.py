"""Backend ownership policy for private user-owned records."""

from __future__ import annotations

import uuid
from datetime import timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.db.revision13.base import utc_now
from app.db.revision13.models import AdminAccessGrant, AuditEvent, UserAccount

READ_FEATURES = {
    "account:read": "admin.users",
    "company_context:read": "company_context",
    "competitor:read": "competitors",
    "geo.read": "geo",
    "brand_profile:read": "brand_profiles",
    "brand_idea:read": "brand_profiles",
}
ADMIN_SCOPES = frozenset(READ_FEATURES)


def normalize_login_id(value: str) -> str:
    return value.strip().casefold()


def provision_account(
    db: Session,
    *,
    username: str,
    login_id: str,
    user_role: str,
    initial_password: str,
    actor: UserAccount,
    commit: bool = True,
) -> UserAccount:
    from app.api.v1.deps import require_user_action
    require_user_action(db, actor, "create", user_role)
    if user_role not in {"ADMIN", "USER"}:
        raise HTTPException(status_code=422, detail="Only Admin and User accounts can be provisioned here")
    normalized_login_id = normalize_login_id(login_id)
    if db.scalar(select(UserAccount.id).where(UserAccount.login_id == normalized_login_id)):
        raise HTTPException(status_code=409, detail="Login ID is already assigned")
    now = utc_now()
    account = UserAccount(
        username=username.strip(),
        login_id=normalized_login_id,
        user_role=user_role,
        password_hash=hash_password(initial_password),
        is_active=1,
        datecreated=now,
        datedisabled=None,
        datetimepc=now,
    )
    db.add(account)
    db.flush()
    db.add(
        AuditEvent(
            actor_user_id=actor.id,
            subject_owner_id=account.id,
            action="account.provisioned",
            entity_type="user_account",
            entity_id=account.id,
            details={"role": user_role},
        )
    )
    if commit:
        db.commit()
        db.refresh(account)
    return account


def set_account_status(
    db: Session,
    *,
    account: UserAccount,
    is_active: bool,
    actor: UserAccount,
    reason: str | None,
    offboard: bool = False,
) -> UserAccount:
    from app.api.v1.deps import require_user_action
    require_user_action(db, actor, "reactivate" if is_active else "suspend", account.user_role)
    if offboard and actor.user_role != "SUPER_ADMIN":
        raise HTTPException(403, "Only a Super Admin can revoke access")
    if account.user_role == "SUPER_ADMIN":
        raise HTTPException(status_code=403, detail="Super Admin status is managed through platform recovery")
    from .sessions import lock, revoke, event
    import secrets

    account, state = lock(db, account.id)
    if offboard and is_active:
        raise HTTPException(422, "Cannot revoke and activate together")
    if not (reason or "").strip():
        raise HTTPException(422, "Provide a reason")
    new_state = 1 if is_active else 0
    if account.is_active == new_state and not (offboard and not state.revoked_at):
        raise HTTPException(status_code=409, detail="Account already has the requested status")
    now = utc_now()
    previous = account.is_active
    account.is_active = new_state
    if not is_active:
        account.datedisabled = now
        revoke(db, account, "offboarded" if offboard else "suspended")
        state.generation += 1
        if state.temporary_hash or offboard:
            state.cancelled_at = now
            state.temporary_hash = None
            state.purpose = "reset"
        if offboard:
            state.revoked_at = now
            if not state.previous_hash:
                state.previous_hash = account.password_hash
            account.password_hash = hash_password(secrets.token_urlsafe(32))
            event(db, account, "revoked", actor)
    else:
        state.revoked_at = None
    # Reactivation deliberately preserves the last datedisabled value.
    from app.db.revision13.models import AccountStatusHistory

    db.add(
        AccountStatusHistory(
            user_id=account.id,
            previous_is_active=previous,
            new_is_active=new_state,
            changed_by_user_id=actor.id,
            changed_at=now,
            reason=reason.strip() if reason else None,
        )
    )
    db.add(
        AuditEvent(
            actor_user_id=actor.id,
            subject_owner_id=account.id,
            action="account.status_changed",
            entity_type="user_account",
            entity_id=account.id,
            details={"previous_is_active": previous, "new_is_active": new_state},
        )
    )
    db.commit()
    db.refresh(account)
    return account


def authorize_owner_access(
    db: Session,
    *,
    actor: UserAccount,
    target_owner_id: uuid.UUID,
    scope: str,
    entity_type: str,
    entity_id: uuid.UUID | None = None,
) -> None:
    """Allow self access or require an explicit scoped grant for cross-user access."""
    if actor.id == target_owner_id:
        return
    now = utc_now()
    grants = db.scalars(
        select(AdminAccessGrant).where(
            AdminAccessGrant.grantee_user_id == actor.id,
            AdminAccessGrant.grantee_role == actor.user_role,
            AdminAccessGrant.target_user_id == target_owner_id,
            AdminAccessGrant.revoked_at.is_(None),
        )
    ).all()
    from app.api.v1.deps import has_feature_permission
    owner = db.get(UserAccount, target_owner_id)
    from app.api.v1.deps import delegation_enabled
    eligible = (delegation_enabled("owner:read") and scope in READ_FEATURES and owner and owner.is_active
                and actor.user_role in {"SUPER_ADMIN", "ADMIN"}
                and (actor.user_role == "SUPER_ADMIN" or owner.user_role == "USER")
                and has_feature_permission(db, actor, READ_FEATURES[scope], "read"))
    active_grant = next(
        (
            grant
            for grant in grants
            if eligible and grant.expires_at and _utc(grant.expires_at) > now
            and (scope in (grant.scopes or []) or
                 (entity_id is not None and f"{scope}@{entity_id}" in (grant.scopes or [])))
            and grant.granted_by_user_id != actor.id
            and db.scalar(select(UserAccount.id).where(
                UserAccount.id == grant.granted_by_user_id, UserAccount.user_role == "SUPER_ADMIN",
                UserAccount.is_active == 1
            )) is not None
        ),
        None,
    )
    action = "owner_access.granted" if active_grant else "owner_access.denied"
    db.add(
        AuditEvent(
            actor_user_id=actor.id,
            subject_owner_id=target_owner_id,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            details={"scope": scope, "grant_id": str(active_grant.id) if active_grant else None},
        )
    )
    db.commit()
    if not active_grant:
        raise HTTPException(status_code=404, detail="Record not found")


def _utc(value):
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)
