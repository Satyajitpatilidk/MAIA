from datetime import timedelta

import pytest
from sqlalchemy import select

from app.api.v1.deps import has_feature_permission
from app.db.revision13.base import utc_now
from app.db.revision13.models import AccountSession, AuditEvent, UserPermissionOverride
from tests.test_revision13_identity import _account, _headers

API = "/api/v1"
ADMIN = API + "/admin"
ACCOUNTS = API + "/accounts"


@pytest.fixture()
def people(client, db_session):
    return tuple((account, _headers(account)) for account in (
        _account(db_session, "SUPER_ADMIN", "root"),
        _account(db_session, "ADMIN", "test2"),
        _account(db_session, "USER", "test1"),
    ))


def policy(client, headers, user, feature, action, enabled=True, expected=None):
    return client.put(ADMIN + "/policy", headers=headers, json={
        "role": user.user_role, "account": str(user.id), "reason": "Scope test",
        "feature": feature, "action": action, "enabled": enabled, "expected": expected})


def test_boundary_and_inherit(people, client, db_session):
    (sa, root), (admin, support), (user, ordinary) = people
    for account in (sa, admin, user):
        assert has_feature_permission(db_session, account, "competitors", "discover")
        assert not has_feature_permission(db_session, account, "invented", "unknown")
    for headers in (support, ordinary):
        for path in ("/permissions", "/access-grants", "/providers", "/keys", "/database/schema"):
            assert client.get(ADMIN + path, headers=headers).status_code == 403
    assert policy(client, root, user, "admin.users", "read").status_code == 422
    assert policy(client, root, admin, "admin.keys", "read").status_code == 422
    assert policy(client, root, sa, "chat", "read", False).status_code == 422
    assert client.put(ADMIN+"/feature-permissions", headers=root, json={
        "principal_role":"ADMIN","feature":"admin.users","action":"create","is_enabled":True}).status_code == 422
    db_session.add(UserPermissionOverride(owner_user_id=user.id, feature="admin.audit",
                                         action="read", is_enabled=True, changed_by_user_id=sa.id))
    db_session.commit()
    assert client.get(ADMIN+"/audit-logs", headers=ordinary).status_code == 403
    assert policy(client, root, admin, "reports", "read", False).is_success
    assert policy(client, root, admin, "reports", "read", True).status_code == 409
    assert client.get(API+"/reports", headers=support).status_code == 403
    assert policy(client, root, admin, "reports", "read", None, False).is_success
    assert client.get(API+"/reports", headers=support).is_success


def test_delegated_issuance_and_target_limits(people, client, db_session):
    (sa, root), (admin, support), (user, ordinary) = people
    directory = client.get(ACCOUNTS+"/security", headers=support).json()
    assert directory["total"] == 1 and "sessions" not in directory["items"][0]
    assert client.get(ACCOUNTS+f"/{user.id}/sessions", headers=support).status_code == 403
    assert policy(client, root, admin, "admin.users", "create").is_success
    assert client.post(ACCOUNTS, headers=support, json={
        "username":"Peer","login_id":"peer","user_role":"ADMIN"}).status_code == 403
    row = db_session.scalar(select(AccountSession).where(AccountSession.user_id==admin.id))
    row.created_at -= timedelta(minutes=15)
    db_session.commit()
    body = {"username":"Helper", "login_id":"helper", "user_role":"USER"}
    assert client.post(ACCOUNTS, headers=support, json=body).json()["detail"]["code"] == "reauth_required"
    assert client.post(API+"/auth/reauthenticate", headers=support,
                       json={"password":"correct horse battery staple"}).is_success
    result = client.post(ACCOUNTS, headers=support, json=body)
    assert result.status_code == 201
    path = ACCOUNTS + "/" + result.json()["id"] + "/credential-pdf"
    assert result.json()["awaiting_issuance"] and "temporary_password" not in result.json()
    directory = client.get(ACCOUNTS+"/security", headers=support, params={"status":"Awaiting issuance"}).json()
    assert [r["login_id"] for r in directory["items"]] == ["helper"]
    base = path.removesuffix("/credential-pdf")
    request = {"reason":"First setup", "generation":0}
    for alias in ("/password-reset", "/credentials/regenerate"):
        assert client.post(base+alias, headers=support, json=request).status_code == 403
    assert policy(client, root, admin, "admin.users", "issue").is_success
    result = client.post(base+"/password-reset", headers=support, json=request)
    assert result.is_success
    assert client.post(base+"/credentials/regenerate", headers=support, json=dict(request,generation=1)).status_code == 403
    payload = {"temporary_password":result.json()["temporary_password"]}
    assert client.post(path, headers=support, json=payload).status_code == 403
    assert policy(client, root, admin, "admin.users", "pdf").is_success
    assert client.post(path, headers=support, json=payload).content.startswith(b"%PDF")
    assert client.post(path, headers=root, json=payload).status_code == 409
    assert policy(client, root, admin, "admin.users", "suspend").is_success
    suspend = {"reason":"Support request", "is_active":False}
    for uid in (sa.id,admin.id):
        assert client.patch(ACCOUNTS+f"/{uid}/status", headers=support,json=suspend).status_code == 403
    assert client.patch(ACCOUNTS+f"/{user.id}/status",headers=support,json=suspend).is_success
    assert client.get(API+"/auth/me",headers=ordinary).status_code == 401
    assert client.patch(ACCOUNTS+f"/{user.id}/status",headers=support,
                        json=dict(suspend,is_active=True)).status_code == 403


def test_grants_and_role_invalidation(people, client, db_session):
    (sa,root),(admin,support),(user,ordinary)=people
    path=ADMIN+"/access-grants"
    data={"grantee_user_id":str(admin.id),"target_user_id":str(user.id),"scopes":["account:read"]}
    assert client.post(path,headers=root,json=data).status_code==422
    data["reason"]="Support case"
    assert client.post(path,headers=root,json=dict(data,expires_at=(utc_now()+timedelta(days=2)).isoformat())).status_code==422
    assert client.post(path,headers=root,json=dict(data,grantee_user_id=str(sa.id))).status_code==403
    assert client.post(path,headers=root,json=data).is_success
    assert client.get(ACCOUNTS+f"/{user.id}",headers=support).is_success
    assert client.post(ADMIN+f"/users/{admin.id}/role",headers=root,
                       json={"role":"USER","expected":"ADMIN","reason":"End of rotation"}).is_success
    assert not client.get(path,headers=root).json()["items"]
    assert client.get(API+"/auth/me",headers=support).status_code==401


def test_filtered_audit_and_security_history(people, client, db_session):
    (sa,root),(admin,support),(user,ordinary)=people
    hidden = AuditEvent(action="credential.activate",entity_type="credential_selection",details={"revision":2})
    visible = AuditEvent(action="profile.updated",actor_user_id=sa.id,details={"private":"hidden"})
    db_session.add_all([visible,hidden])
    db_session.commit()
    path=ADMIN+"/audit-logs"
    rows=client.get(path,headers=support).json()
    assert [r["id"] for r in rows]==[visible.id]
    assert rows[0]["details"] is None and rows[0]["actor_user_id"] is None
    assert client.get(path+f"/{hidden.id}",headers=support).status_code==404
    assert client.get(path+f"/{hidden.id}",headers=root).is_success
    assert client.get(ACCOUNTS+"/security-events?account="+str(user.id),headers=ordinary).is_success
    assert policy(client,root,admin,"admin.security","activity").is_success
    assert client.get(ACCOUNTS+"/security-events",headers=support).is_success


def test_monitoring_and_session_delegation(people, client):
    (sa, root), (admin, support), (user, ordinary) = people
    assert client.get("/api/metrics").status_code == 401
    assert client.get("/api/metrics", headers=ordinary).status_code == 403
    assert client.get("/api/metrics", headers=support).is_success
    assert client.get(ADMIN+"/active-jobs", headers=support).is_success
    assert client.post(ADMIN+f"/active-jobs/{sa.id}/stop", headers=support,
                       json={"reason":"test"}).status_code == 403
    assert policy(client, root, admin, "admin.security", "read").is_success
    assert client.get(ACCOUNTS+f"/{sa.id}/sessions", headers=support).status_code == 404
    assert client.get(ACCOUNTS+f"/{user.id}/sessions", headers=support).is_success
    path = ACCOUNTS+f"/{user.id}/sessions/revoke"
    assert client.post(path, headers=support, json={"reason":"issue"}).status_code == 403
    assert policy(client, root, admin, "admin.users", "revoke_sessions").is_success
    assert client.post(path, headers=support, json={"reason":"issue"}).is_success
    assert client.get(API+"/me/profile", headers=ordinary).status_code == 401
    assert client.post(ACCOUNTS+f"/{sa.id}/sessions/revoke", headers=support,
                       json={"reason":"issue"}).status_code == 403


def test_rollout_preview_and_rollback(people, client, monkeypatch):
    from app.core.config import get_settings
    (_, root), (admin, support), (_, ordinary) = people
    cfg = get_settings()
    assert policy(client, root, admin, "admin.users", "create").is_success
    preview = client.get(ADMIN+"/access-grants", headers=root).json()["preview"]
    row = next(r for r in preview["changes"] if r["id"] == str(admin.id))
    assert {"company_context:manage", "research:write", "admin.users:create"} <= set(row["added"])
    for stage, allowed, delegated in (("protected", False, False), ("business", True, False),
                                      ("delegation", True, True), ("protected", False, False)):
        monkeypatch.setattr(cfg, "ROLE_ROLLOUT", stage)
        monkeypatch.setattr(cfg, "ROLE_DELEGATED_ACTIONS", "admin.users:create")
        caps = client.get(ACCOUNTS+"/security-permissions", headers=support).json()["capabilities"]
        assert ("company_context:manage" in caps) == allowed
        assert ("admin.users:create" in caps) == delegated
        assert client.get(ADMIN+"/keys", headers=support).status_code == 403
        assert client.get(API+"/me/profile", headers=ordinary).is_success


def test_record_grant_expiry_and_overlap(people, client, db_session):
    from app.db.revision13.models import AdminAccessGrant, CompanyContext
    (_, root), (admin, support), (owner, _) = people
    rows = [CompanyContext(owner_user_id=owner.id, name=name) for name in ("One","Two")]
    db_session.add_all(rows)
    db_session.commit()
    path = ADMIN+"/access-grants"
    payload = dict(grantee_user_id=str(admin.id), target_user_id=str(owner.id),
                   scopes=["company_context:read"], reason="One record", resource_id=str(rows[0].id))
    assert client.post(path, headers=root, json=dict(payload, resource_id=str(owner.id))).status_code == 422
    result = client.post(path, headers=root, json=payload)
    assert result.status_code == 201
    assert client.post(path, headers=root, json=payload).status_code == 409
    assert client.post(path, headers=root, json=dict(payload, resource_id=None)).status_code == 409
    endpoint = API+"/company-contexts/"
    assert client.get(endpoint+str(rows[0].id), headers=support).is_success
    assert client.get(endpoint+str(rows[1].id), headers=support).status_code == 404
    grant = db_session.scalar(select(AdminAccessGrant))
    grant.expires_at = utc_now()-timedelta(seconds=1)
    db_session.commit()
    assert client.get(endpoint+str(rows[0].id), headers=support).status_code == 404
    assert client.post(path, headers=root, json=payload).status_code == 201


def test_safe_availability(people, client, db_session):
    from app.db.revision13.models import CredentialSelection
    from app.api.v1.admin import measured_tokens
    (_, root), (_, support), (_, ordinary) = people
    db_session.add(CredentialSelection(provider="instagram", selection={}, revision=1,
        health={"expires_at":1, "status":"healthy", "digest":"private-diagnostic"}))
    db_session.commit()
    for path, headers in ((API+"/me/usage", ordinary), (ADMIN+"/monitoring", support)):
        result = client.get(path, headers=headers)
        assert result.is_success and "Unavailable" in result.text and "private-diagnostic" not in result.text
    assert measured_tokens({"total_tokens":5,"input_tokens":10,"output_tokens":20}) == 5
    assert measured_tokens({"input_tokens":0,"output_tokens":20}) == 20
    assert measured_tokens({"input_tokens":0}) is None


def test_simultaneous_grant_approval_and_revocation(tmp_path, engine):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from fastapi.testclient import TestClient
    from app.db.revision13.base import Revision13Base
    from app.db.session import use_sessionmaker
    from app.main import app

    # SQLite's default in-memory fixture shares a single connection. Use a file
    # for independent writers, or the migrated PostgreSQL runtime fixture.
    local = engine.dialect.name == "sqlite"
    if local:
        engine = create_engine("sqlite:///" + (tmp_path / "concurrent.db").as_posix())
        Revision13Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    use_sessionmaker(factory)
    try:
        with factory() as db:
            _account(db, "SUPER_ADMIN", "approver")
            recipient = _account(db, "ADMIN", "recipient")
            owner = _account(db, "USER", "owner")
            body = dict(grantee_user_id=str(recipient.id), target_user_id=str(owner.id),
                        scopes=["account:read"], reason="Concurrent approval")
        with TestClient(app) as client, ThreadPoolExecutor(max_workers=2) as pool:
            result = client.post(API+"/auth/login", json={
                "login_id":"approver", "password":"correct horse battery staple"})
            headers = {"Authorization":"Bearer "+result.json()["access_token"]}
            path = ADMIN+"/access-grants"
            barrier = Barrier(2, timeout=10)

            def approve(_):
                barrier.wait()
                return client.post(path, headers=headers, json=body).status_code

            assert sorted(pool.map(approve, range(2))) == [201,409]
            grants = client.get(path, headers=headers).json()["items"]
            assert len(grants) == 1

            def revoke(_):
                barrier.wait()
                return client.delete(path+"/"+grants[0]["id"], headers=headers).status_code

            assert sorted(pool.map(revoke, range(2))) == [204,409]
            assert not client.get(path, headers=headers).json()["items"]
    finally:
        use_sessionmaker(None)
        if local:
            engine.dispose()


def test_revocation_mid_stream(people, client, db_session):
    from app.main import app
    from app.api.v1.chat import get_chat_provider
    from tests.test_chat import ChatProviderEvent
    (sa, _), _, (user, headers) = people
    conversation = client.post(API+"/chat/conversations", headers=headers, json={}).json()

    class Provider:
        provider_name = "fixture"
        provider_mode = "TEST"
        is_simulated = True

        def stream_chat(self, request):
            yield ChatProviderEvent(event_type="delta", text="first-part")
            db_session.add(UserPermissionOverride(owner_user_id=user.id, feature="chat", action="send",
                                                   is_enabled=False, changed_by_user_id=sa.id))
            db_session.commit()
            yield ChatProviderEvent(event_type="delta", text="blocked-part")

    app.dependency_overrides[get_chat_provider] = Provider
    try:
        response = client.post(API+"/chat/conversations/"+conversation["id"]+"/messages/stream",
            headers=headers, json={"content":"Test", "idempotency_key":"role-cancellation-0001"})
        assert "first-part" in response.text and "cancelled" in response.text
        assert "blocked-part" not in response.text
    finally:
        app.dependency_overrides.pop(get_chat_provider)
