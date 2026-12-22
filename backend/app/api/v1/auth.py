"""Password sign-in, restricted onboarding and self-service."""

from datetime import timedelta
import unicodedata
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.deps import CurrentUserAccount
from app.api.v1.schemas import AccountDTO, LoginRequest
from app.core.security import decode_access_token, hash_password, verify_password
from app.db.revision13.base import utc_now
from app.db.revision13.models import UserAccount, AuditEvent
from app.db.session import get_db
from app.modules.identity.access import normalize_login_id
from app.modules.identity.sessions import (
    check_session,
    event,
    guard,
    lock,
    password,
    revoke,
    start,
    verification_key,
)

router = APIRouter(prefix="/api/v1/auth", tags=["Revision 13 authentication"])
_DUMMY_HASH = hash_password("not-a-real-account-password")


@router.post("/login")
def login(body: LoginRequest, request: Request, db: Session = Depends(get_db)):
    name = normalize_login_id(body.login_id)
    failures = guard(db, name, request)
    uid = db.scalar(select(UserAccount.id).where(UserAccount.login_id == name))
    user, state = lock(db, uid) if uid else (None, None)
    setup = bool(state and state.purpose)
    digest = (state.temporary_hash if setup else user.password_hash) if user else None
    candidate = unicodedata.normalize("NFC", body.password) if state and state.changed_at else body.password
    valid = verify_password(candidate, digest or _DUMMY_HASH)
    now = utc_now()
    if (
        not valid
        or not user
        or not user.is_active
        or not digest
        or (setup and (state.consumed_at or state.expires_at <= now))
    ):
        db.add_all(failures)
        if user:
            event(db, user, "login_failed")
        db.commit()
        raise HTTPException(401, "Invalid login ID or password")
    agent = request.headers.get("user-agent", "")
    if setup:
        state.consumed_at = now
        token = start(db, user, "setup", agent, min(now + timedelta(minutes=10), state.expires_at))
        event(db, user, "setup_started", user)
        db.commit()
        return {"setup_token": token, "username": user.username}
    if user.password_hash.startswith("scrypt$16384$8$1$"):
        user.password_hash = hash_password(candidate)
        revoke(db, user, "hash upgraded")
    state.first_login = state.first_login or now
    state.last_login = now
    token = start(db, user, "login", agent)
    event(db, user, "login", user)
    db.commit()
    return dict(access_token=token, token_type="bearer", user=AccountDTO.model_validate(user))


class NewPassword(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: str = Field(max_length=256)
    confirmation: str = Field(max_length=256)


class Setup(NewPassword):
    setup_token: str = Field(max_length=2048)


class Change(NewPassword):
    current_password: str = Field(max_length=256)


def finish(db, user, state, body, deadline=None):
    if body.password != body.confirmation:
        raise HTTPException(422, "Passwords must match.")
    new_hash = password(body.password, user, state)
    now = utc_now()
    if state.purpose and (
        not state.temporary_hash or state.expires_at <= now or not deadline or deadline <= now
    ):
        raise HTTPException(401, "Setup expired. Request new credentials.")
    action = "setup_completed" if state.purpose else "password_changed"
    state.setup_at = state.setup_at or now
    state.changed_at = user.datetimepc = now
    state.temporary_hash = state.previous_hash = state.purpose = None
    state.generation += 1
    user.password_hash = new_hash
    revoke(db, user, "password changed")
    event(db, user, action, user)
    db.commit()
    return {"updated": True}


@router.post("/password-setup")
def setup(body: Setup, db: Session = Depends(get_db)):
    decoded = decode_access_token(body.setup_token)
    if not decoded:
        raise HTTPException(401, "Setup expired. Request new credentials.")
    uid, _, sid = decoded
    user, state = lock(db, uid)
    setup_session = check_session(db, user, sid, "setup")
    if not state.purpose or not state.consumed_at or not state.temporary_hash:
        raise HTTPException(401, "Setup ended.")
    return finish(db, user, state, body, setup_session.expires_at)


@router.post("/change-password")
def change(body: Change, actor: CurrentUserAccount, request: Request, db: Session = Depends(get_db)):
    failures = guard(db, actor.login_id, request)
    user, state = lock(db, actor.id)
    check_session(db, user, actor.current_session_id)
    candidate = (
        unicodedata.normalize("NFC", body.current_password) if state.changed_at else body.current_password
    )
    if not verify_password(candidate, user.password_hash):
        db.add_all(failures)
        event(db, user, "password_verification_failed", user)
        db.commit()
        raise HTTPException(403, "Current password is incorrect.")
    return finish(db, user, state, body)


class Reauthenticate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: str = Field(min_length=1, max_length=256, repr=False)


@router.post("/reauthenticate")
def reauthenticate(
    body: Reauthenticate, actor: CurrentUserAccount, request: Request, db: Session = Depends(get_db)
):
    if actor.user_role != "SUPER_ADMIN":
        from app.api.v1.deps import capabilities, DELEGATED
        active = set(capabilities(db, actor))
        if actor.user_role != "ADMIN" or not any(
            f"{feature}:{action}" in active for feature, action in DELEGATED if feature != "admin.security"
        ):
            raise HTTPException(403, "Delegated management permission required")
    sid = actor.current_session_id
    failures = guard(db, actor.login_id, request)
    user, state = lock(db, actor.id)
    check_session(db, user, sid)
    candidate = unicodedata.normalize("NFC", body.password) if state.changed_at else body.password
    if not verify_password(candidate, user.password_hash):
        db.add_all(failures)
        event(db, user, "password_verification_failed", user)
        db.commit()
        raise HTTPException(403, "Incorrect password. Try again.")
    db.add(
        AuditEvent(
            actor_user_id=user.id,
            subject_owner_id=user.id,
            entity_type="user_account",
            entity_id=user.id,
            action="account.identity_confirmed",
            request_id=verification_key(sid),
        )
    )
    db.commit()
    return {"verified": True}


@router.post("/logout")
def logout(actor: CurrentUserAccount, db: Session = Depends(get_db)):
    revoke(db, actor, "signed out", actor.current_session_id)
    event(db, actor, "logout", actor)
    db.commit()
    return {"signed_out": True}


@router.get("/me", response_model=AccountDTO)
def current_account(account: CurrentUserAccount):
    return AccountDTO.model_validate(account)
