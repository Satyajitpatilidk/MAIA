from __future__ import annotations

import uuid

from cryptography.fernet import Fernet
from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import hash_password
from tests.identity_session import create_access_token
from app.db.revision13.base import utc_now
from app.db.revision13.models import (
    AuditEvent,
    IntegrationConnection,
    Notification,
    ProviderConnection,
    ResearchJob,
    UserAccount,
)
from app.modules.identity.credentials import decrypt_credential
from app.modules.research.registry import AgentRegistry


def _account(db_session, role: str, login: str) -> UserAccount:
    row = UserAccount(
        username=login,
        user_role=role,
        login_id=login,
        password_hash=hash_password("safe-test-password"),
        is_active=1,
        datecreated=utc_now(),
        datetimepc=utc_now(),
    )
    db_session.add(row)
    db_session.commit()
    return row


def _headers(account: UserAccount) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(account.id, account.password_hash)}"}


def test_admin_user_monitoring_is_read_only_and_role_filtered(client, db_session) -> None:
    root = _account(db_session, "SUPER_ADMIN", "misa-root-admin")
    admin = _account(db_session, "ADMIN", "misa-monitor-admin")
    user = _account(db_session, "USER", "misa-monitor-user")

    response = client.get("/api/v1/accounts?search=monitor&role=USER", headers=_headers(admin))
    assert response.status_code == 200
    assert [row["login_id"] for row in response.json()] == ["misa-monitor-user"]
    assert client.get("/api/v1/accounts", headers=_headers(user)).status_code == 403
    assert client.post(
        "/api/v1/accounts",
        headers=_headers(admin),
        json={
            "username": "Should Not Create",
            "login_id": "not-created",
            "user_role": "USER",
            "initial_password": "safe-test-password",
        },
    ).status_code == 403
    assert client.get("/api/v1/accounts", headers=_headers(root)).status_code == 200


def test_database_schema_is_super_admin_only_and_reports_runtime_visibility(client, db_session) -> None:
    root = _account(db_session, "SUPER_ADMIN", "schema-root")
    admin = _account(db_session, "ADMIN", "schema-admin")
    path = "/api/v1/admin/database/schema"

    assert client.get(path).status_code == 401
    assert client.get(path, headers=_headers(admin)).status_code == 403
    assert client.delete(path, headers=_headers(root)).status_code == 405

    initial = client.get(path, headers=_headers(root))
    assert initial.status_code == 200
    if db_session.bind.dialect.name == "postgresql":
        payload = initial.json()
        assert payload["dialect"] == "postgresql"
        assert payload["database_name"] == "misa_postgres_test"
        assert payload["server_version"]
        assert payload["migration_table_visible"] is True
        assert payload["migration_revisions"] == ["r13_0012"]
        assert payload["missing_or_not_visible_tables"] == []
        return
    assert initial.json()["migration_revisions"] is None
    assert initial.json()["migration_table_visible"] is False
    assert initial.json()["missing_or_not_visible_tables"] == []

    connection = db_session.connection()
    connection.exec_driver_sql("CREATE TABLE misa_alembic_version (version_num VARCHAR(32) NOT NULL)")
    connection.exec_driver_sql("INSERT INTO misa_alembic_version VALUES ('r13_0012')")
    connection.exec_driver_sql("CREATE TABLE unrelated_private (id INTEGER PRIMARY KEY)")
    connection.exec_driver_sql("DROP TABLE misa_notifications")
    db_session.commit()

    response = client.get(path, headers=_headers(root))
    assert response.status_code == 200
    payload = response.json()
    assert payload["dialect"] == "sqlite"
    assert payload["server_version"]
    assert payload["migration_revisions"] == ["r13_0012"]
    assert payload["migration_table_visible"] is True
    assert payload["missing_or_not_visible_tables"] == ["misa_notifications"]
    assert "misa_user_accounts" in payload["visible_required_tables"]
    assert "unrelated_private" not in response.text


def test_user_permission_override_changes_backend_authorization(client, db_session) -> None:
    root = _account(db_session, "SUPER_ADMIN", "misa-permission-root")
    user = _account(db_session, "USER", "misa-permission-user")
    headers = _headers(user)
    assert client.get("/api/v1/chat/conversations", headers=headers).status_code == 200

    denied = client.put(
        f"/api/v1/admin/users/{user.id}/permissions",
        headers=_headers(root),
        json={"feature": "chat", "action": "read", "is_enabled": False},
    )
    assert denied.status_code == 200
    assert client.get("/api/v1/chat/conversations", headers=headers).status_code == 403

    allowed = client.put(
        f"/api/v1/admin/users/{user.id}/permissions",
        headers=_headers(root),
        json={"feature": "chat", "action": "read", "is_enabled": True},
    )
    assert allowed.status_code == 200
    assert client.get("/api/v1/chat/conversations", headers=headers).status_code == 200


def test_profile_preferences_are_self_service_but_identity_fields_are_not(client, db_session) -> None:
    user = _account(db_session, "USER", "misa-profile-user")
    headers = _headers(user)
    response = client.patch(
        "/api/v1/me/profile",
        headers=headers,
        json={
            "display_name": "Updated Display",
            "contact_email": "profile@example.com",
            "preferences": {
                "theme": "dark",
                "timezone": "America/Los_Angeles",
                "date_format": "MM/DD/YYYY",
                "time_format": "12h",
                "default_landing_page": "/research",
            },
        },
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["display_name"] == "Updated Display"
    assert payload["login_id"] == user.login_id
    assert payload["user_role"] == "USER"
    assert payload["preferences"]["theme"] == "dark"
    assert client.patch(
        "/api/v1/me/profile",
        headers=headers,
        json={"user_role": "ADMIN"},
    ).status_code == 422
    assert client.get("/api/v1/me/profile", headers=headers).json()["contact_email"] == "profile@example.com"


def test_profile_picture_upload_is_private_and_validated(client, db_session, monkeypatch, tmp_path) -> None:
    from app.api.v1 import admin as admin_api
    from app.modules.files.storage import LocalPrivateFileStorage

    user = _account(db_session, "USER", "misa-picture-user")
    other = _account(db_session, "USER", "misa-picture-other")
    monkeypatch.setattr(admin_api, "get_file_storage", lambda: LocalPrivateFileStorage(tmp_path))
    headers = _headers(user)
    image = b"\x89PNG\r\n\x1a\n" + b"misa-test-image-bytes"
    uploaded = client.post(
        "/api/v1/me/profile/picture",
        headers=headers,
        files={"file": ("profile.png", image, "image/png")},
    )
    assert uploaded.status_code == 201, uploaded.text
    assert client.get("/api/v1/me/profile/picture", headers=headers).content == image
    assert client.get("/api/v1/me/profile/picture", headers=_headers(other)).status_code == 404
    rejected = client.post(
        "/api/v1/me/profile/picture",
        headers=headers,
        files={"file": ("fake.png", b"not an image", "image/png")},
    )
    assert rejected.status_code == 415


def test_notifications_are_private_filterable_and_markable(client, db_session) -> None:
    user = _account(db_session, "USER", "misa-notification-user")
    other = _account(db_session, "USER", "misa-notification-other")
    own_notice = Notification(
        owner_user_id=user.id,
        category="research_update",
        title="Research complete",
        body="Results are ready",
        created_at=utc_now(),
    )
    private_notice = Notification(
        owner_user_id=other.id,
        category="research_failure",
        title="Private failure",
        created_at=utc_now(),
    )
    db_session.add_all([own_notice, private_notice])
    db_session.commit()
    headers = _headers(user)

    listed = client.get("/api/v1/notifications?unread_only=true", headers=headers)
    assert listed.status_code == 200
    assert [item["title"] for item in listed.json()] == ["Research complete"]
    assert client.get("/api/v1/notifications/unread-count", headers=headers).json() == {"unread_count": 1}
    assert client.post(f"/api/v1/notifications/{private_notice.id}/read", headers=headers).status_code == 404
    assert client.post(f"/api/v1/notifications/{own_notice.id}/read", headers=headers).status_code == 200
    assert client.get("/api/v1/notifications/unread-count", headers=headers).json() == {"unread_count": 0}


def test_monitoring_reports_only_available_metrics_and_excludes_paused_jobs(client, db_session) -> None:
    admin = _account(db_session, "ADMIN", "misa-monitor-health")
    user = _account(db_session, "USER", "misa-monitor-job-owner")
    for status in ("RUNNING", "PAUSED", "AWAITING_REVIEW"):
        db_session.add(
            ResearchJob(
                owner_user_id=user.id,
                objective=f"Test {status}",
                status=status,
                competitor_ids=[],
                source_ids=[],
                geographic_scope={},
                research_focus=[],
                user_constraints=[],
                current_iteration=0,
                progress_percent=0,
                pause_requested=False,
                stop_requested=False,
                created_at=utc_now(),
                updated_at=utc_now(),
            )
        )
    db_session.commit()

    response = client.get("/api/v1/admin/monitoring", headers=_headers(admin))
    assert response.status_code == 200, response.text
    report = response.json()
    assert report["job_monitoring"]["active_worker_execution"] == 1
    assert report["job_monitoring"]["paused_jobs"] == 1
    assert report["job_monitoring"]["awaiting_review_jobs"] == 1
    assert report["system_health"]["cpu_usage"] is None
    assert report["system_health"]["token_usage"] is None


def test_provider_credentials_are_encrypted_write_only_and_fake_tests_are_labeled(
    client,
    db_session,
    monkeypatch,
) -> None:
    root = _account(db_session, "SUPER_ADMIN", "misa-provider-root")
    key = Fernet.generate_key().decode("ascii")
    monkeypatch.setenv("CREDENTIAL_ENCRYPTION_KEY", key)
    get_settings.cache_clear()
    try:
        created = client.post(
            "/api/v1/admin/providers",
            headers=_headers(root),
            json={
                "provider_name": "deterministic_fake",
                "display_name": "Development Fake",
                "model_name": "deterministic-v1",
            },
        )
        assert created.status_code == 201, created.text
        connection_id = created.json()["id"]
        secret = "fake-provider-secret-never-return"
        saved = client.put(
            f"/api/v1/admin/providers/{connection_id}/credential",
            headers=_headers(root),
            json={"secret": secret},
        )
        assert saved.status_code == 200
        assert secret not in saved.text

        row = db_session.get(ProviderConnection, uuid.UUID(connection_id))
        assert row is not None
        assert row.credential_ciphertext != secret
        assert decrypt_credential(row.credential_ciphertext) == secret
        listed = client.get("/api/v1/admin/providers", headers=_headers(root))
        assert secret not in listed.text
        assert listed.json()[0]["credential_configured"] is True
        tested = client.post(f"/api/v1/admin/providers/{connection_id}/test", headers=_headers(root))
        assert tested.status_code == 200
        assert tested.json()["outcome"] == "SIMULATED"
        assert tested.json()["is_simulated"] is True
        assert client.post(f"/api/v1/admin/providers/{connection_id}/default", headers=_headers(root)).status_code == 200
        assert client.get("/api/v1/admin/providers", headers=_headers(root)).json()[0]["is_default"] is True
    finally:
        get_settings.cache_clear()


def test_unverified_external_integration_cannot_be_default_and_fallback_stays_same_type(
    client,
    db_session,
) -> None:
    root = _account(db_session, "SUPER_ADMIN", "misa-integration-root")
    headers = _headers(root)
    created = client.post(
        "/api/v1/admin/integrations",
        headers=headers,
        json={"integration_type": "exa", "name": "Primary", "config": {"region": "global"}},
    )
    assert created.status_code == 201, created.text
    primary_id = uuid.UUID(created.json()["id"])
    assert client.post(f"/api/v1/admin/integrations/{primary_id}/default", headers=headers).status_code == 409
    test_response = client.post(f"/api/v1/admin/integrations/{primary_id}/test", headers=headers)
    assert test_response.json()["outcome"] == "UNAVAILABLE"
    assert test_response.json()["is_simulated"] is False

    primary = IntegrationConnection(
        integration_type="exa",
        name="Verified primary",
        config={},
        status="VERIFIED",
        is_enabled=True,
        is_default=True,
        automatic_fallback=True,
        created_by_user_id=root.id,
        created_at=utc_now(),
        updated_at=utc_now(),
    )
    alternate = IntegrationConnection(
        integration_type="exa",
        name="Verified alternate",
        config={},
        status="VERIFIED",
        is_enabled=True,
        is_default=False,
        automatic_fallback=False,
        created_by_user_id=root.id,
        created_at=utc_now(),
        updated_at=utc_now(),
    )
    unrelated = IntegrationConnection(
        integration_type="firecrawl",
        name="Other integration",
        config={},
        status="VERIFIED",
        is_enabled=True,
        is_default=False,
        automatic_fallback=True,
        created_by_user_id=root.id,
        created_at=utc_now(),
        updated_at=utc_now(),
    )
    db_session.add_all([primary, alternate, unrelated])
    db_session.commit()
    from app.api.v1.admin import choose_verified_integration

    assert choose_verified_integration(db_session, "exa").id == primary.id
    primary.status = "UNVERIFIED"
    db_session.commit()
    assert choose_verified_integration(db_session, "exa").id == alternate.id


def test_agent_configuration_versions_apply_to_new_registry_instances(client, db_session) -> None:
    root = _account(db_session, "SUPER_ADMIN", "misa-agent-root")
    response = client.post(
        "/api/v1/admin/agents/reader/configuration",
        headers=_headers(root),
        json={"timeout_seconds": 47, "max_retries": 3},
    )
    assert response.status_code == 200, response.text
    assert response.json()["version"] == 1
    definition = AgentRegistry(db=db_session).get("reader")
    assert definition is not None
    assert (definition.timeout_seconds, definition.max_retries) == (47, 3)
    assert client.get("/api/v1/admin/agent-configurations", headers=_headers(root)).status_code == 200


def test_audit_search_is_permissioned_and_includes_admin_events(client, db_session) -> None:
    root = _account(db_session, "SUPER_ADMIN", "misa-audit-root")
    admin = _account(db_session, "ADMIN", "misa-audit-reader")
    event = AuditEvent(
        actor_user_id=root.id,
        action="profile.updated",
        entity_type="user_profile",
        details={"result": "success", "changed_fields": ["theme"]},
        created_at=utc_now(),
    )
    db_session.add(event)
    db_session.commit()

    response = client.get(
        "/api/v1/admin/audit-logs?action=profile&result=success",
        headers=_headers(admin),
    )
    assert response.status_code == 200, response.text
    assert any(row["id"] == event.id for row in response.json())
    assert client.get("/api/v1/admin/audit-logs", headers=_headers(_account(db_session, "USER", "misa-audit-user"))).status_code == 403
