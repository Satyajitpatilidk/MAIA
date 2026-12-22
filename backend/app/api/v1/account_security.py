"""Security projections exclude credentials, token material and raw network data."""

import io
import secrets
from datetime import timedelta
from uuid import UUID
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query, Response, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import case, select, func, and_, or_
from sqlalchemy.orm import aliased
from sqlalchemy.orm import Session

from app.api.v1.deps import CurrentUserAccount, has_feature_permission, require_user_action, capabilities
from app.core.config import get_settings
from app.core.security import verify_password
from app.db.revision13.base import utc_now
from app.db.revision13.models import (
    AccountCredential as C,
    AccountSession as S,
    AuditEvent as E,
    UserAccount as U,
)
from app.db.session import get_db
from app.modules.identity.sessions import check_session, event, lock, revoke

router = APIRouter(prefix="/api/v1/accounts", tags=["Account security"])


def allowed(db, actor, action):
    return actor.user_role == "SUPER_ADMIN" or (
        actor.user_role == "ADMIN" and has_feature_permission(db, actor, "admin.security", action)
    )


@router.get("/security-permissions")
def permissions(actor: CurrentUserAccount, db: Session = Depends(get_db)):
    return dict(read=allowed(db, actor, "read"), activity=allowed(db, actor, "activity"), capabilities=capabilities(db, actor))


@router.get("/security")
def directory(
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
    search: str = Query("", max_length=160),
    role: str = "",
    access: str = "",
    status: str = "",
    seen: Literal["", "never", "week", "older"] = "",
    sort: Literal["name", "recent", "oldest"] = "name",
    page: int = Query(1, ge=1),
    size: int = Query(25, ge=1, le=200),
):
    detailed = allowed(db, actor, "read")
    if not detailed and not has_feature_permission(db, actor, "admin.users", "read"):
        raise HTTPException(403, "Security monitoring permission required")
    now = utc_now()
    sessions = (
        select(func.count())
        .select_from(S)
        .where(S.user_id == U.id, S.revoked_at.is_(None), S.expires_at > now, S.purpose == "login")
        .correlate(U)
        .scalar_subquery()
    )
    mode = case((C.revoked_at.is_not(None), "Revoked"), (U.is_active == 0, "Suspended"), else_="Active")
    state = case(
        (and_(C.purpose == "initial", C.issued_at.is_(None)), "Awaiting issuance"),
        (and_(C.purpose.is_not(None), C.temporary_hash.is_(None)), "Reset required"),
        (and_(C.purpose.is_not(None), C.expires_at <= now), "Expired"),
        (and_(C.purpose.is_not(None), C.consumed_at <= now - timedelta(minutes=10)), "Expired"),
        (and_(C.purpose.is_not(None), C.consumed_at.is_not(None)), "Setup started"),
        (C.purpose == "initial", "Pending"),
        (C.purpose == "reset", "Pending"),
        (C.changed_at.is_not(None), "Established"),
        else_="Existing",
    )
    base = select(
        U.id,
        U.username,
        U.login_id,
        U.user_role,
        U.datecreated,
        mode.label("access"),
        state.label("status"),
        C.last_login,
        C.first_login,
        C.issued_at,
        C.expires_at,
        C.setup_at,
        C.changed_at,
        C.consumed_at,
        C.generation,
        C.purpose,
        sessions.label("sessions"),
    ).outerjoin(C, U.id == C.user_id)
    if actor.user_role == "ADMIN":
        base = base.where(U.user_role == "USER")
    if not detailed and (seen or sort == "recent"):
        raise HTTPException(403, "Session details permission required")
    if search.strip():
        term = "%" + search.strip() + "%"
        base = base.where(or_(U.username.ilike(term), U.login_id.ilike(term)))
    if role:
        base = base.where(U.user_role == role)
    if access:
        base = base.where(mode == access)
    if seen == "never":
        base = base.where(C.last_login.is_(None))
    if seen == "week":
        base = base.where(C.last_login >= now - timedelta(days=7))
    if seen == "older":
        base = base.where(C.last_login < now - timedelta(days=7))
    sub = base.subquery()
    counts = {k: v for k, v in db.execute(select(sub.c.status, func.count()).group_by(sub.c.status))}
    total = counts.get(status, 0) if status else sum(counts.values())
    if status:
        base = base.where(state == status)
    page = min(page, max(1, (total + size - 1) // size))
    order = {"name": U.username, "recent": C.last_login.desc(), "oldest": U.datecreated}[sort]
    rows = db.execute(
        base.order_by(case((C.last_login.is_(None), 1), else_=0) if sort == "recent" else order, order, U.id)
        .offset((page - 1) * size)
        .limit(size)
    ).mappings()
    basic = {"id", "username", "login_id", "user_role", "access", "status", "datecreated", "generation", "purpose"}
    return dict(items=[dict(r) if detailed else {k: v for k, v in r.items() if k in basic} for r in rows],
                total=total, page=page, counts=counts)


@router.get("/security-events")
def activity(
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
    account: UUID | None = None,
    page: int = Query(1, ge=1),
):
    if actor.id != account and not allowed(db, actor, "activity"):
        raise HTTPException(403, "Security history permission required")
    acting = aliased(U)
    q = (
        select(E.created_at, E.action, U.login_id, E.actor_user_id, acting.username.label("actor"))
        .join(U, U.id == E.subject_owner_id)
        .outerjoin(acting, acting.id == E.actor_user_id)
        .where(
            E.action.like("account.%"),
            E.entity_type == "user_account",
            E.created_at > utc_now() - timedelta(days=90),
        )
    )
    if actor.user_role == "ADMIN" and account != actor.id:
        q = q.where(U.user_role == "USER")
    if actor.user_role != "SUPER_ADMIN":
        q = q.with_only_columns(E.created_at, E.action, U.login_id, maintain_column_froms=True)
    if account:
        q = q.where(E.subject_owner_id == account)
    return [dict(r) for r in db.execute(q.order_by(E.id.desc()).offset((page - 1) * 25).limit(25)).mappings()]


@router.get("/{uid}/sessions")
def sessions(uid: UUID, actor: CurrentUserAccount, db: Session = Depends(get_db)):
    if actor.id != uid and not allowed(db, actor, "read"):
        raise HTTPException(403, "Not permitted")
    if actor.user_role == "ADMIN" and uid != actor.id and db.scalar(select(U.user_role).where(U.id == uid)) != "USER":
        raise HTTPException(404, "Account not found")
    rows = db.scalars(
        select(S)
        .where(S.user_id == uid, S.purpose == "login", S.revoked_at.is_(None), S.expires_at > utc_now())
        .order_by(S.last_seen.desc())
    )
    return [
        dict(
            id=x.id,
            device=x.device,
            created_at=x.created_at,
            last_seen=x.last_seen,
            expires_at=x.expires_at,
            current=actor.current_session_id == x.id,
        )
        for x in rows
    ]


class End(BaseModel):
    reason: str = Field(min_length=1, max_length=500)
    session_id: UUID | None = None


@router.post("/{uid}/sessions/revoke")
def end(uid: UUID, body: End, actor: CurrentUserAccount, db: Session = Depends(get_db)):
    if uid != actor.id:
        require_user_action(db, actor, "revoke_sessions", db.scalar(select(U.user_role).where(U.id == uid)))
    if not body.reason.strip():
        raise HTTPException(422, "Provide a reason")
    user, _ = lock(db, uid)
    if uid != actor.id and user.user_role == "SUPER_ADMIN":
        raise HTTPException(403, "Protected account")
    if uid != actor.id:
        require_user_action(db, actor, "revoke_sessions", user.user_role)
        check_session(db, actor, actor.current_session_id, recent=True)
    revoke(db, user, "session revoked", body.session_id)
    event(
        db, user, "session_revoked" if body.session_id else "all_sessions_revoked", actor, reason=body.reason
    )
    db.commit()
    return {"revoked": True}


class Download(BaseModel):
    model_config = ConfigDict(extra="forbid")
    temporary_password: str = Field(min_length=20, max_length=20)
    opening_password: str | None = Field(default=None, min_length=15, max_length=128)


@router.post("/{uid}/credential-pdf")
def download(
    uid: UUID, body: Download, actor: CurrentUserAccount, request: Request, db: Session = Depends(get_db)
):
    check_session(db, actor, actor.current_session_id, recent=True)
    user, state = lock(db, uid)
    require_user_action(db, actor, "pdf", user.user_role)
    if (
        state.issued_by != actor.id
        or not state.temporary_hash
        or state.consumed_at
        or state.expires_at <= utc_now()
        or state.issued_at < utc_now() - timedelta(minutes=10)
        or not verify_password(body.temporary_password, state.temporary_hash)
    ):
        raise HTTPException(409, "Download window closed. Reissue credentials if necessary.")
    if body.opening_password == body.temporary_password:
        raise HTTPException(422, "Use a separate PDF password.")
    from reportlab.pdfgen.canvas import Canvas

    from pypdf import PdfWriter, PdfReader

    buf = io.BytesIO()
    pdf = Canvas(buf, pagesize=(595, 842))
    pdf.setTitle("MISA | Confidential account access")
    pdf.setFillColorRGB(0.12, 0.14, 0.30)
    pdf.rect(0, 700, 595, 142, fill=1, stroke=0)
    pdf.setFillColorRGB(1, 1, 1)
    pdf.setFont("Helvetica-Bold", 24)
    pdf.drawString(46, 769, "MISA   /   Account access")
    pdf.setFont("Helvetica", 12)
    pdf.drawString(46, 735, "CONFIDENTIAL     |     Single-use temporary credentials")
    y = 674
    origins = get_settings().CORS_ORIGINS
    origin = request.headers.get("origin")
    login_url = get_settings().ACCOUNT_LOGIN_URL or (
        origin
        if origin in origins
        else next((x for x in origins if x.startswith(("https://", "http://localhost"))), "")
    )
    if not login_url.startswith(("https://", "http://localhost", "http://127.0.0.1")) or len(login_url) > 200:
        raise HTTPException(409, "Configure the account sign-in URL.")
    for label, value in [
        ("Sign in", login_url),
        ("Account", user.username if user.username.isascii() else user.login_id),
        ("Role", user.user_role),
        ("Login ID", user.login_id),
        ("Temporary password", body.temporary_password),
        ("Issued", state.issued_at.strftime("%d %b %Y, %H:%M UTC")),
        ("Valid until", state.expires_at.strftime("%d %b %Y, %H:%M UTC")),
    ]:
        pdf.setFont("Helvetica-Bold", 11)
        pdf.setFillColorRGB(0.28, 0.25, 0.7)
        pdf.drawString(46, y, label)
        pdf.setFont("Courier", 12)
        pdf.setFillColorRGB(0.12, 0.14, 0.30)
        for i in range(0, len(value), 65):
            y -= 20
            pdf.drawString(46, y, value[i : i + 65])
        y -= 30
    pdf.setFont("Helvetica", 12)
    for line in [
        "1. Sign in with the temporary password. It works once.",
        "2. Set a personal password within 10 minutes and before expiry.",
        "3. Sign in again and delete this file. Never forward it.",
        "Contact your administrator if you did not expect this document.",
    ]:
        y -= 25
        pdf.drawString(46, y, line)
    pdf.save()
    if body.opening_password:
        writer = PdfWriter()
        writer.append(PdfReader(buf))
        writer.encrypt(body.opening_password, owner_password=secrets.token_urlsafe(32), algorithm="AES-256")
        buf = io.BytesIO()
        writer.write(buf)
    event(db, user, "pdf_requested", actor, encrypted=bool(body.opening_password))
    db.commit()
    return Response(
        buf.getvalue(),
        media_type="application/pdf",
        headers={"Content-Disposition": "attachment; filename=MISA_Access.pdf"},
    )
