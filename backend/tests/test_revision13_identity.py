"""Tests for provisioned account lifecycle and private ownership authorization."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.core.config import Settings
from app.core.security import hash_password
from tests.identity_session import create_access_token
from app.db.revision13.base import utc_now
from app.db.revision13.models import AdminAccessGrant, AuditEvent, CompanyContext, SystemState, UserAccount
from app.api.v1.deps import require_feature
from app.main import create_app
from app.modules.identity.access import authorize_owner_access


def _account(db_session, role: str, login_id: str) -> UserAccount:
    account = UserAccount(
        username=login_id.title(),
        user_role=role,
        login_id=login_id,
        password_hash=hash_password("correct horse battery staple"),
        is_active=1,
        datecreated=utc_now(),
        datetimepc=utc_now(),
    )
    db_session.add(account)
    db_session.commit()
    return account


def _headers(account: UserAccount) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(account.id, account.password_hash)}"}


def test_public_signup_is_not_mounted_by_default() -> None:
    settings = Settings(
        DATABASE_URL="sqlite:///:memory:",
        APP_SIGNING_SECRET="test-signing-secret-value-32-characters",
    )
    paths = set(create_app(settings).openapi()["paths"])
    assert "/api/v1/auth/login" in paths
    assert "/api/v1/accounts" in paths
    assert "/api/auth/signup" not in paths


def test_super_admin_provisions_account_and_user_cannot_provision(client, db_session) -> None:
    super_admin = _account(db_session, "SUPER_ADMIN", "root-admin")
    user = _account(db_session, "USER", "regular-user")

    response = client.post(
        "/api/v1/accounts",
        json={
            "username": "New Customer",
            "login_id": "New.Customer",
            "user_role": "USER",
            "hours": 24,
        },
        headers=_headers(super_admin),
    )
    assert response.status_code == 201, response.text
    payload = response.json()
    assert payload["login_id"] == "new.customer"
    assert payload["user_role"] == "USER"
    assert "password_hash" not in payload
    assert "initial_password" not in payload
    assert (
        client.post(
            "/api/v1/accounts",
            json={
                "username": "Blocked",
                "login_id": "blocked-user",
                "user_role": "USER",
                "hours": 24,
            },
            headers=_headers(user),
        ).status_code
        == 403
    )
    duplicate = client.post(
        "/api/v1/accounts",
        json={
            "username": "Duplicate",
            "login_id": "NEW.CUSTOMER",
            "user_role": "ADMIN",
            "hours": 24,
        },
        headers=_headers(super_admin),
    )
    assert duplicate.status_code == 409


def test_login_password_reset_and_termination_block_existing_sessions(client, db_session) -> None:
    super_admin = _account(db_session, "SUPER_ADMIN", "root-password")
    provisioned = client.post(
        "/api/v1/accounts",
        json={
            "username": "Customer",
            "login_id": "customer-1",
            "user_role": "USER",
            "hours": 24,
        },
        headers=_headers(super_admin),
    )
    assert provisioned.status_code == 201
    account_id = provisioned.json()["id"]

    def onboard(response, personal):
        temp = response.json()["temporary_password"]
        body = {"login_id": "customer-1", "password": temp}
        setup = client.post("/api/v1/auth/login", json=body).json()["setup_token"]
        assert client.post("/api/v1/auth/login", json=body).status_code == 401
        assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {setup}"}).status_code == 401
        change = {"setup_token": setup, "password": personal, "confirmation": personal}
        assert client.post("/api/v1/auth/password-setup", json=change).status_code == 200
        assert client.post("/api/v1/auth/password-setup", json=change).status_code == 401

    onboard(provisioned, "first-customer-password")
    login = client.post(
        "/api/v1/auth/login", json={"login_id": "CUSTOMER-1", "password": "first-customer-password"}
    )
    assert login.status_code == 200
    customer_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    assert client.get("/api/v1/auth/me", headers=customer_headers).status_code == 200

    reset = client.post(
        f"/api/v1/accounts/{account_id}/password-reset",
        json={"reason": "lost password", "generation": 2},
        headers=_headers(super_admin),
    )
    assert reset.status_code == 200
    onboard(reset, "replacement-customer-password")
    assert client.get("/api/v1/auth/me", headers=customer_headers).status_code == 401
    assert (
        client.post(
            "/api/v1/auth/login", json={"login_id": "customer-1", "password": "first-customer-password"}
        ).status_code
        == 401
    )
    replacement = client.post(
        "/api/v1/auth/login", json={"login_id": "customer-1", "password": "replacement-customer-password"}
    )
    assert replacement.status_code == 200
    customer_headers = {"Authorization": f"Bearer {replacement.json()['access_token']}"}
    assert client.get("/api/v1/auth/me", headers=customer_headers).status_code == 200

    terminated = client.patch(
        f"/api/v1/accounts/{account_id}/status",
        json={"is_active": False, "reason": "access ended"},
        headers=_headers(super_admin),
    )
    assert terminated.status_code == 200
    assert terminated.json()["is_active"] == 0
    assert client.get("/api/v1/auth/me", headers=customer_headers).status_code == 401


def test_reactivation_preserves_latest_termination_timestamp_and_records_history(client, db_session) -> None:
    super_admin = _account(db_session, "SUPER_ADMIN", "root-status")
    customer = _account(db_session, "USER", "customer-status")
    termination = client.patch(
        f"/api/v1/accounts/{customer.id}/status",
        json={"is_active": False, "reason": "pause"},
        headers=_headers(super_admin),
    )
    assert termination.status_code == 200
    last_disabled = termination.json()["datedisabled"]
    reactivation = client.patch(
        f"/api/v1/accounts/{customer.id}/status",
        json={"is_active": True, "reason": "return"},
        headers=_headers(super_admin),
    )
    assert reactivation.status_code == 200
    assert reactivation.json()["is_active"] == 1
    assert reactivation.json()["datedisabled"] == last_disabled
    history = client.get(
        f"/api/v1/accounts/{customer.id}/status-history",
        headers=_headers(super_admin),
    )
    assert history.status_code == 200
    assert [item["new_is_active"] for item in history.json()] == [0, 1]


def test_user_and_admin_cannot_access_other_users_without_scoped_grant(client, db_session) -> None:
    super_admin = _account(db_session, "SUPER_ADMIN", "root-access")
    admin = _account(db_session, "ADMIN", "support-admin")
    owner = _account(db_session, "USER", "private-owner")
    stranger = _account(db_session, "USER", "private-stranger")
    context = CompanyContext(owner_user_id=owner.id, name="Private Context")
    db_session.add(context)
    db_session.commit()

    assert client.get(f"/api/v1/accounts/{stranger.id}", headers=_headers(owner)).status_code == 404
    assert client.get(f"/api/v1/accounts/{owner.id}", headers=_headers(admin)).status_code == 404
    assert client.get(f"/api/v1/accounts/{owner.id}", headers=_headers(super_admin)).status_code == 404

    grant = client.post(
        "/api/v1/admin/access-grants",
        json={
            "grantee_user_id": str(admin.id),
            "target_user_id": str(owner.id),
            "scopes": ["account:read", "company_context:read"],
        },
        headers=_headers(super_admin),
    )
    assert grant.status_code == 201, grant.text
    grant_id = uuid.UUID(grant.json()["id"])
    grant_row = db_session.get(AdminAccessGrant, grant_id)
    grant_row.expires_at = utc_now() - timedelta(minutes=1)
    db_session.commit()
    assert client.get(f"/api/v1/accounts/{owner.id}", headers=_headers(admin)).status_code == 404
    grant_row.expires_at = utc_now() + timedelta(minutes=5)
    db_session.commit()
    assert client.get(f"/api/v1/accounts/{owner.id}", headers=_headers(admin)).status_code == 200
    assert (
        db_session.scalar(
            select(AuditEvent.id).where(
                AuditEvent.actor_user_id == super_admin.id,
                AuditEvent.action == "owner_access.grant_created",
                AuditEvent.subject_owner_id == owner.id,
            )
        )
        is not None
    )

    authorize_owner_access(
        db_session,
        actor=admin,
        target_owner_id=owner.id,
        scope="company_context:read",
        entity_type="company_context",
        entity_id=context.id,
    )
    assert (
        db_session.scalar(
            select(AuditEvent.id).where(
                AuditEvent.actor_user_id == admin.id,
                AuditEvent.subject_owner_id == owner.id,
                AuditEvent.action == "owner_access.granted",
                AuditEvent.entity_id == context.id,
            )
        )
        is not None
    )

    revoked = client.delete(
        f"/api/v1/admin/access-grants/{grant.json()['id']}",
        headers=_headers(super_admin),
    )
    assert revoked.status_code == 204
    assert client.get(f"/api/v1/accounts/{owner.id}", headers=_headers(admin)).status_code == 404


def test_expired_session_is_rejected(client, db_session) -> None:
    account = _account(db_session, "USER", "expired-session")
    now = datetime.now(timezone.utc)
    from app.core.config import get_settings

    token = jwt.encode(
        {"sub": str(account.id), "iat": now - timedelta(hours=2), "exp": now - timedelta(hours=1)},
        get_settings().JWT_SECRET_KEY,
        algorithm=get_settings().JWT_ALGORITHM,
    )
    response = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


def test_super_admin_controls_role_feature_permissions(client, db_session) -> None:
    super_admin = _account(db_session, "SUPER_ADMIN", "permission-root")
    admin = _account(db_session, "ADMIN", "permission-admin")
    user = _account(db_session, "USER", "permission-user")
    check = require_feature("reports", "read")

    with pytest.raises(HTTPException) as denied:
        check(account=admin, db=db_session)
    assert denied.value.status_code == 403
    assert check(account=super_admin, db=db_session) is super_admin

    response = client.put(
        "/api/v1/admin/feature-permissions",
        json={"principal_role": "ADMIN", "feature": "reports", "action": "read", "is_enabled": True},
        headers=_headers(super_admin),
    )
    assert response.status_code == 200, response.text
    assert check(account=admin, db=db_session) is admin
    with pytest.raises(HTTPException) as user_denied:
        check(account=user, db=db_session)
    assert user_denied.value.status_code == 403
    assert client.get("/api/v1/admin/feature-permissions", headers=_headers(admin)).status_code == 403

    disabled = client.put(
        "/api/v1/admin/feature-permissions",
        json={"principal_role": "ADMIN", "feature": "reports", "action": "read", "is_enabled": False},
        headers=_headers(super_admin),
    )
    assert disabled.status_code == 200
    with pytest.raises(HTTPException):
        check(account=admin, db=db_session)
