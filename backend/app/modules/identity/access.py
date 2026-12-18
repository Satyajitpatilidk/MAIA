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

ADMIN_SCOPES = frozenset(
    {
        "account:read",
        "company_context:read",
        "competitor:read",
        "research_job:read",
        "chat:read",
        "file:read",
        "brand_profile:read",
        "brand_idea:read",
        "notification:read",
        "company_context:restore",
    }
)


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
) -> UserAccount:
    if actor.user_role != "SUPER_ADMIN":
        raise HTTPException(status_code=403, detail="Super Admin permission required")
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
) -> UserAccount:
    if actor.user_role != "SUPER_ADMIN":
        raise HTTPException(status_code=403, detail="Super Admin permission required")
    if account.user_role == "SUPER_ADMIN":
        raise HTTPException(status_code=403, detail="Super Admin status is managed through platform recovery")
    new_state = 1 if is_active else 0
    if account.is_active == new_state:
        raise HTTPException(status_code=409, detail="Account already has the requested status")
    now = utc_now()
    previous = account.is_active
    account.is_active = new_state
    if not is_active:
        account.datedisabled = now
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


def reset_account_password(db: Session, *, account: UserAccount, password: str, actor: UserAccount) -> None:
    if actor.user_role != "SUPER_ADMIN":
        raise HTTPException(status_code=403, detail="Super Admin permission required")
    if account.user_role not in {"ADMIN", "USER"}:
        raise HTTPException(status_code=403, detail="Only Admin and User passwords can be reset here")
    account.password_hash = hash_password(password)
    account.datetimepc = utc_now()
    db.add(
        AuditEvent(
            actor_user_id=actor.id,
            subject_owner_id=account.id,
            action="account.password_reset",
            entity_type="user_account",
            entity_id=account.id,
        )
    )
    db.commit()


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
    active_grant = next(
        (
            grant
            for grant in grants
            if scope in (grant.scopes or [])
            and (grant.expires_at is None or _utc(grant.expires_at) > now)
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
