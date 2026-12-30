from datetime import timedelta
from io import BytesIO
from uuid import UUID, uuid4

from pypdf import PdfReader
from sqlalchemy import select

from app.db.revision13.base import utc_now
from app.db.revision13.models import AccountCredential, AccountSession, AuditEvent, UserAccount
from tests.test_revision13_identity import _account, _headers

BASE = "/api/v1/accounts"


def create(client, db):
    actor = _account(db, "SUPER_ADMIN", "security-root")
    headers = _headers(actor)
    data = {"username": "Sample", "login_id": "sample@example.org", "user_role": "USER"}
    response = client.post(BASE, headers=headers, json=data)
    assert response.status_code == 201 and response.headers["cache-control"] == "no-store"
    return headers, response.json()


def test_issue_pdf_filters_and_expiry(client, db_session):
    h, r = create(client, db_session)
    uid = r["id"]
    temp = r["temporary_password"]
    assert len(temp) == 20
    url = f"{BASE}/{uid}/credential-pdf"
    opening = "test-document-only-2026"
    pdf = client.post(url, headers=h, json={"temporary_password": temp, "opening_password": opening})
    assert pdf.status_code == 200
    doc = PdfReader(BytesIO(pdf.content))
    assert doc.is_encrypted and doc.decrypt(opening)
    assert temp in doc.pages[0].extract_text()
    data = client.get(BASE + "/security?role=USER", headers=h)
    assert temp not in data.text and data.json()["counts"] == {"Pending": 1}
    assert temp not in client.get(BASE + "/security-events", headers=h).text
    state = db_session.get(AccountCredential, UUID(uid))
    state.expires_at = utc_now() - timedelta(seconds=1)
    db_session.commit()
    assert client.post(url, headers=h, json={"temporary_password": temp}).status_code == 409
    assert (
        client.post("/api/v1/auth/login", json={"login_id": r["login_id"], "password": temp}).status_code
        == 401
    )
    assert client.get(BASE + "/security?status=Expired", headers=h).json()["total"] == 1
    body = {"generation": 1, "reason": "expired"}
    path = f"{BASE}/{uid}/password-reset"
    issued = client.post(path, headers=h, json=body)
    assert issued.json()["temporary_password"] != temp
    assert client.post(path, headers=h, json=body).status_code == 409


def test_revoke_and_reactivate(client, db_session):
    h, r = create(client, db_session)
    user = _account(db_session, "USER", "standard-user")
    a, b = _headers(user), _headers(user)
    path = f"{BASE}/{user.id}"
    assert client.get(BASE + "/security", headers=a).status_code == 403
    assert client.get(BASE + "/security-events", headers=b).status_code == 403
    sessions = client.get(path + "/sessions", headers=a).json()
    assert len(sessions) == 2
    other = next(x for x in sessions if not x["current"])
    assert (
        client.post(
            path + "/sessions/revoke", headers=a, json={"reason": "lost", "session_id": other["id"]}
        ).status_code
        == 200
    )
    assert client.get("/api/v1/auth/me", headers=b).status_code == 401
    assert client.get("/api/v1/auth/me", headers=a).status_code == 200
    for flag in (False, True):
        assert (
            client.patch(path + "/status", headers=h, json={"reason": "test", "is_active": flag}).status_code
            == 200
        )
    assert client.get("/api/v1/auth/me", headers=a).status_code == 401
    assert (
        client.patch(
            path + "/status", headers=h, json={"reason": "departed", "is_active": False, "revoke": True}
        ).status_code
        == 200
    )
    assert client.get(BASE + "/security?access=Revoked", headers=h).json()["total"] == 1
    assert (
        client.patch(path + "/status", headers=h, json={"reason": "returned", "is_active": True}).status_code
        == 200
    )
    assert (
        client.post(
            "/api/v1/auth/login", json={"login_id": user.login_id, "password": "correct horse battery staple"}
        ).status_code
        == 401
    )


def test_setup_cancellation_and_validation(client, db_session):
    h, r = create(client, db_session)
    login = client.post(
        "/api/v1/auth/login", json={"login_id": r["login_id"], "password": r["temporary_password"]}
    )
    token = login.json()["setup_token"]
    url = "/api/v1/auth/password-setup"
    for p in ("short", "1234567890123456", r["temporary_password"]):
        response = client.post(url, json={"password": p, "confirmation": p, "setup_token": token})
        assert response.status_code == 422 and p not in response.text
    invalid = client.post(BASE, headers=h, json={"initial_password": r["temporary_password"]})
    assert invalid.status_code == 422 and r["temporary_password"] not in invalid.text
    assert (
        client.patch(
            BASE + "/" + r["id"] + "/status", headers=h, json={"reason": "stop", "is_active": False}
        ).status_code
        == 200
    )
    p = "a new long passphrase"
    assert client.post(url, json={"password": p, "confirmation": p, "setup_token": token}).status_code == 401


def test_self_change_and_logout(client, db_session):
    u = _account(db_session, "USER", "self-test")
    h = _headers(u)
    p = "a new test passphrase"
    body = {"current_password": "correct horse battery staple", "password": p, "confirmation": p}
    assert client.post("/api/v1/auth/change-password", headers=h, json=body).status_code == 200
    assert client.get("/api/v1/auth/me", headers=h).status_code == 401
    token = client.post("/api/v1/auth/login", json={"login_id": u.login_id, "password": p}).json()[
        "access_token"
    ]
    h = {"Authorization": "Bearer " + token}
    assert client.post("/api/v1/auth/logout", headers=h).status_code == 200
    assert client.get("/api/v1/auth/me", headers=h).status_code == 401


def test_paging_and_recent_login(client, db_session):
    h, r = create(client, db_session)
    for n in range(205):
        db_session.add(
            UserAccount(username="Paging", login_id=f"paging{n}", user_role="USER", password_hash="disabled")
        )
    db_session.commit()
    results = client.get(BASE + "/security?page=9&search=Paging", headers=h).json()
    assert results["total"] == 205 and len(results["items"]) == 5
    row = db_session.scalar(select(AccountSession))
    row.created_at = utc_now() - timedelta(hours=1)
    db_session.commit()
    assert (
        client.post(
            BASE + "/" + r["id"] + "/password-reset", headers=h, json={"reason": "lost", "generation": 1}
        ).status_code
        == 403
    )


def test_pending_setup_replaced_and_throttled(client, db_session, monkeypatch):
    from app.modules.identity import sessions

    throttle_time = utc_now()
    monkeypatch.setattr(sessions, "utc_now", lambda: throttle_time)
    h, r = create(client, db_session)
    path = BASE + "/" + r["id"]
    body = {"login_id": r["login_id"], "password": r["temporary_password"]}
    setup = client.post("/api/v1/auth/login", json=body).json()["setup_token"]
    response = client.post(
        path + "/credentials/regenerate", headers=h, json={"generation": 1, "reason": "new device"}
    )
    assert response.status_code == 200
    data = {
        "setup_token": setup,
        "password": "old setup must expire",
        "confirmation": "old setup must expire",
    }
    assert client.post("/api/v1/auth/password-setup", json=data).status_code == 401
    assert client.post("/api/v1/auth/login", json=body).status_code == 401
    for i in range(8):
        assert (
            client.post(
                "/api/v1/auth/login", json={"login_id": "no-account", "password": "invalid"}
            ).status_code
            == 401
        )
    assert (
        client.post("/api/v1/auth/login", json={"login_id": "no-account", "password": "invalid"}).status_code
        == 429
    )


def test_legacy_hash_upgrade_and_account_isolation(client, db_session):
    import hashlib, base64, os

    a = _account(db_session, "USER", "legacy-login")
    b = _account(db_session, "USER", "different-login")
    secret = "valid legacy secret"
    salt = os.urandom(16)
    digest = hashlib.scrypt(secret.encode(), salt=salt, n=16384, r=8, p=1, dklen=32)
    a.password_hash = (
        "scrypt$16384$8$1$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(digest).decode()
    )
    db_session.commit()
    token = client.post("/api/v1/auth/login", json={"login_id": a.login_id, "password": secret}).json()[
        "access_token"
    ]
    db_session.refresh(a)
    assert a.password_hash.startswith("scrypt$16384$8$5$")
    headers = {"Authorization": "Bearer " + token}
    assert client.get(f"{BASE}/{b.id}/sessions", headers=headers).status_code == 403
    assert (
        client.post(f"{BASE}/{b.id}/sessions/revoke", headers=headers, json={"reason": "denied"}).status_code
        == 403
    )
    assert client.get(f"{BASE}/security-events?account={b.id}", headers=headers).status_code == 403
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 200


def test_step_up_is_scoped_and_does_not_extend_sessions(client, db_session):
    root = _account(db_session, "SUPER_ADMIN", "verify-root")
    limited = _account(db_session, "ADMIN", "limited")
    first, other = _headers(root), _headers(root)
    for row in db_session.scalars(select(AccountSession)):
        row.created_at = utc_now() - timedelta(minutes=12)
    db_session.commit()
    expiry = row.expires_at
    body = {"login_id": "pending-test", "username": "Pending", "user_role": "USER"}
    verify = "/api/v1/auth/reauthenticate"
    pw = {"password": "correct horse battery staple"}
    assert client.post(BASE, headers=first, json=body).json()["detail"]["code"] == "reauth_required"
    assert client.post(verify, headers=_headers(limited), json=pw).status_code == 403
    assert client.post(verify, headers=first, json={"password": "wrong"}).status_code == 403
    assert client.post(BASE, headers=first, json=body).status_code == 403
    assert client.post(verify, headers=first, json=pw).status_code == 200
    assert client.post(BASE, headers=other, json=body).status_code == 403
    assert client.post(BASE, headers=first, json=body).status_code == 201
    db_session.refresh(row)
    assert row.expires_at == expiry
    entry = db_session.scalar(select(AuditEvent).where(AuditEvent.action == "account.identity_confirmed"))
    entry.created_at = utc_now() - timedelta(minutes=11)
    db_session.commit()
    assert client.post(BASE, headers=first, json=body).status_code == 403
    assert client.post("/api/v1/auth/logout", headers=first).status_code == 200
    assert client.post(verify, headers=first, json=pw).status_code == 401
