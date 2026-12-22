"""Account and session transitions. Serialize credential changes on the owner row."""

from datetime import timedelta
from pathlib import Path
from functools import lru_cache
import hashlib
import hmac
import secrets
import string
import unicodedata
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select, update, func
from app.core.config import get_settings
from app.core.security import create_access_token, hash_password, verify_password
from app.db.revision13.base import utc_now
from app.db.revision13.models import (
    AccountCredential as Credential,
    AccountSession as Session,
    AuditEvent,
    UserAccount,
)


def event(db, user, action, actor=None, **data):
    if action in {
        "setup_completed",
        "password_changed",
        "session_revoked",
        "all_sessions_revoked",
        "password_reset",
        "revoked",
    }:
        from app.db.revision13.models import Notification

        db.add(
            Notification(
                owner_user_id=user.id,
                category="security",
                title=action.replace("_", " ").capitalize(),
                body="Review your security activity in My Profile. Contact your administrator if this was unexpected.",
            )
        )
    db.add(
        AuditEvent(
            actor_user_id=actor.id if actor else None,
            subject_owner_id=user.id if user else None,
            action="account." + action,
            entity_type="user_account",
            entity_id=user.id if user else None,
            details=data or None,
        )
    )


def lock(db, uid):
    user = db.scalar(
        select(UserAccount)
        .where(UserAccount.id == uid)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not user:
        raise HTTPException(404, "Account not found")
    state = db.get(Credential, uid, populate_existing=True)
    if state is None:
        state = Credential(user_id=uid, generation=0)
        db.add(state)
        db.flush()
    return user, state


def verification_key(sid):
    return hmac.new(
        get_settings().JWT_SECRET_KEY.encode(), b"reauth:" + sid.bytes, hashlib.sha256
    ).hexdigest()


def check_session(db, user, sid, purpose="login", recent=False):
    now = utc_now()
    row = db.get(Session, sid, populate_existing=True)
    if (
        not user.is_active
        or not row
        or row.user_id != user.id
        or row.purpose != purpose
        or row.revoked_at
        or row.expires_at <= now
    ):
        raise HTTPException(401, "Session ended. Sign in again.")
    if recent and row.created_at < now - timedelta(minutes=10):
        verified = db.scalar(
            select(AuditEvent.id)
            .where(
                AuditEvent.subject_owner_id == user.id,
                AuditEvent.actor_user_id == user.id,
                AuditEvent.action == "account.identity_confirmed",
                AuditEvent.request_id == verification_key(sid),
                AuditEvent.created_at > now - timedelta(minutes=10),
            )
            .limit(1)
        )
        if verified is None:
            raise HTTPException(
                403, {"code": "reauth_required", "message": "Confirm your account password to continue."}
            )
    if purpose == "login" and not recent and row.last_seen < now - timedelta(minutes=5):
        db.execute(
            update(Session).where(Session.id == sid, Session.revoked_at.is_(None)).values(last_seen=now)
        )
        db.commit()
    return row


def revoke(db, user, reason, sid=None):
    stmt = update(Session).where(
        Session.user_id == user.id, Session.revoked_at.is_(None), Session.expires_at > utc_now()
    )
    if sid:
        stmt = stmt.where(Session.id == sid)
    result = db.execute(stmt.values(revoked_at=utc_now(), reason=reason))
    if sid and not result.rowcount:
        raise HTTPException(409, "Session is no longer active")


def device(agent):
    browser = next(
        (
            n
            for tag, n in [
                ("Edg/", "Edge"),
                ("Firefox/", "Firefox"),
                ("Chrome/", "Chrome"),
                ("Safari/", "Safari"),
            ]
            if tag in agent
        ),
        "Browser",
    )
    os = next(
        (n for n in ("Android", "iPhone", "iPad", "Windows", "Mac", "Linux") if n in agent), "Unknown OS"
    )
    return f"{browser} · {os}"


def start(db, user, purpose, agent, until=None):
    now = utc_now()
    end = now + timedelta(minutes=get_settings().ACCESS_TOKEN_EXPIRE_MINUTES)
    row = Session(
        id=uuid4(),
        user_id=user.id,
        purpose=purpose,
        device=device(agent),
        expires_at=min(end, until) if until else end,
    )
    db.add(row)
    return create_access_token(user.id, user.password_hash, row.id)


def issue(db, user, state, actor, hours):
    now = utc_now()
    if not user.is_active or user.user_role == "SUPER_ADMIN":
        raise HTTPException(409, "Account is not eligible for issuance")
    revoke(db, user, "credentials replaced")
    if state.purpose is None:
        state.previous_hash = user.password_hash
    user.password_hash = hash_password(secrets.token_urlsafe(32))
    user.datetimepc = now
    secret = "".join(secrets.choice(string.ascii_letters + string.digits + "!@#$%+-_") for _ in range(20))
    state.temporary_hash = hash_password(secret)
    state.generation += 1
    state.issued_at = now
    state.issued_by = actor.id
    state.expires_at = now + timedelta(hours=hours)
    state.cancelled_at = state.consumed_at = None
    state.purpose = "reset" if state.setup_at or state.previous_hash else "initial"
    event(db, user, "credentials_issued", actor, generation=state.generation, hours=hours)
    db.commit()
    return dict(temporary_password=secret, expires_at=state.expires_at, generation=state.generation)


@lru_cache(maxsize=1)
def common_digests():
    data = Path(__file__).with_name("common.sha256.bin").read_bytes()
    return frozenset(data[i : i + 32] for i in range(0, len(data), 32))


def password(value, user, state):
    value = unicodedata.normalize("NFC", value)
    if not 15 <= len(value) <= 128:
        raise HTTPException(422, "Use 15 to 128 characters.")
    normalized = "".join(c for c in value.casefold() if c.isalnum())
    blocked = {
        "password",
        "password123",
        "qwerty",
        "iloveyou",
        "admin",
        "letmein",
        "misa",
        user.login_id.casefold(),
    }
    if (
        value.strip().casefold() == user.login_id.casefold()
        or hashlib.sha256(value.strip().lower().encode()).digest() in common_digests()
        or (bool(normalized) and normalized in "1234567890" * 14)
        or (bool(normalized) and normalized in "0987654321" * 14)
        or len(set(value)) < 5
        or normalized.rstrip("0123456789") in blocked
        or normalized in {"12345678901234567890", "qwertyuiopasdfghjkl", "correcthorsebatterystaple"}
        or any(value == value[:i] * (len(value) // i) for i in range(1, 6))
    ):
        raise HTTPException(422, "Choose a less predictable passphrase.")
    import os

    path = os.environ.get("MISA_PASSWORD_BLOCKLIST")
    if path:
        digest = hashlib.sha1(value.encode(), usedforsecurity=False).hexdigest().upper()
        with open(path, encoding="ascii") as hashes:
            if any(line.strip().split(":")[0].upper() == digest for line in hashes):
                raise HTTPException(422, "Choose a different password. This one is blocked.")
    if any(
        h and verify_password(value, h)
        for h in (state.temporary_hash, state.previous_hash, user.password_hash)
    ):
        raise HTTPException(422, "Use a different password.")
    return hash_password(value)


def guard(db, login, request):
    # Shared across API workers. Avoid storing raw IP addresses or attempted login IDs.
    now = utc_now()
    # Opportunistic cleanup, scoped to transient authentication records only.
    if secrets.randbelow(100) == 0:
        from sqlalchemy import delete

        db.execute(
            delete(AuditEvent).where(
                AuditEvent.action == "auth.throttle", AuditEvent.created_at < now - timedelta(hours=1)
            )
        )
        db.execute(delete(Session).where(Session.expires_at < now - timedelta(days=90)))
    markers = []
    for key, limit in [
        ("user:" + login, 8),
        ("source:" + (request.client.host if request.client else "unknown"), 80),
    ]:
        tag = hmac.new(get_settings().JWT_SECRET_KEY.encode(), key.encode(), hashlib.sha256).hexdigest()
        count, last = db.execute(
            select(func.count(), func.max(AuditEvent.created_at)).where(
                AuditEvent.request_id == tag,
                AuditEvent.action == "auth.throttle",
                AuditEvent.created_at > now - timedelta(minutes=10),
            )
        ).one()
        if count >= limit and last + timedelta(seconds=min(300, 2 ** min(9, count - limit + 2))) > now:
            raise HTTPException(429, "Too many attempts. Wait before trying again.")
        markers.append(AuditEvent(action="auth.throttle", request_id=tag, created_at=now))
    return markers
