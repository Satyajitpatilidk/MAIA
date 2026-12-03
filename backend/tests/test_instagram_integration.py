from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import logging
from urllib.parse import parse_qs, urlsplit
import uuid

from cryptography.fernet import Fernet
import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import select

from app.core.config import Settings, get_settings
from app.core.security import hash_password
from app.db.revision13.base import utc_now
from app.db.revision13.models import (
    CompanyContext,
    IntegrationConnection,
    IntegrationConnectionTest,
    ResearchEvidence,
    SystemState,
    UserAccount,
)
from app.modules.identity.credentials import decrypt_credential
from app.modules.integrations.instagram import InstagramSnapshot
from app.modules.research import agents as research_agents
from app.modules.research import execution as research_execution
from app.modules.research import service as research_service
from app.main import MetaOAuthCallbackLogRedactionMiddleware
from app.modules.integrations.instagram import (
    InstagramGraphClient,
    InstagramIntegrationError,
    _select_professional_account,
    begin_facebook_login,
    complete_facebook_login,
    consume_oauth_state,
    fetch_instagram_snapshot,
)


@pytest.fixture(autouse=True)
def clear_settings_cache():
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _settings(*, account_id: str = "") -> Settings:
    return Settings.model_construct(
        META_APP_ID="test-app-id",
        META_APP_SECRET=SecretStr("test-app-secret"),
        META_GRAPH_API_VERSION="v27.0",
        META_OAUTH_REDIRECT_URI=(
            "http://localhost:8000/api/v1/admin/integrations/"
            "instagram/facebook-login/callback"
        ),
        META_INSTAGRAM_ACCOUNT_ID=account_id,
        ENVIRONMENT="development",
        CREDENTIAL_ENCRYPTION_KEY="",
    )


def _account(
    db_session,
    role: str = "SUPER_ADMIN",
    login: str = "misa-root",
) -> UserAccount:
    account = UserAccount(
        username=login,
        user_role=role,
        login_id=login,
        password_hash=hash_password("safe-test-password"),
        is_active=1,
        datecreated=utc_now(),
        datetimepc=utc_now(),
    )
    db_session.add(account)
    db_session.commit()
    return account


def _headers(account: UserAccount) -> dict[str, str]:
    from app.core.security import create_access_token

    return {"Authorization": f"Bearer {create_access_token(account.id, account.password_hash)}"}


def _state_from(url: str) -> str:
    return parse_qs(urlsplit(url).query)["state"][0]


def _oauth_transport(pages: list[dict[str, object]]) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/oauth/access_token"):
            query = request.url.params
            if query.get("code") == "authorization-code":
                return httpx.Response(200, json={"access_token": "short-lived-user-token"})
            if query.get("grant_type") == "fb_exchange_token":
                return httpx.Response(
                    200,
                    json={"access_token": "long-lived-user-token", "expires_in": 3600},
                )
        if request.url.path.endswith("/me/accounts"):
            return httpx.Response(200, json={"data": pages})
        return httpx.Response(404, json={"error": {"message": "unexpected endpoint"}})

    return httpx.MockTransport(handler)


def test_facebook_login_state_is_one_time_and_authorization_url_has_only_public_app_fields(db_session) -> None:
    account = _account(db_session)
    url = begin_facebook_login(db_session, _settings(), account)
    query = parse_qs(urlsplit(url).query)
    state = query["state"][0]

    assert url.startswith("https://www.facebook.com/v27.0/dialog/oauth?")
    assert query["client_id"] == ["test-app-id"]
    assert "test-app-secret" not in url
    assert set(query["scope"][0].split(",")) == {
        "instagram_basic",
        "instagram_manage_insights",
        "pages_show_list",
        "pages_read_engagement",
    }
    assert db_session.get(SystemState, f"meta.instagram.oauth.{state}") is not None
    assert consume_oauth_state(db_session, state).id == account.id
    assert db_session.get(SystemState, f"meta.instagram.oauth.{state}") is None
    with pytest.raises(InstagramIntegrationError, match="invalid or expired"):
        consume_oauth_state(db_session, state)


def test_oauth_callback_query_is_removed_from_asgi_access_log_scope() -> None:
    observed: dict[str, object] = {}

    async def app(scope, _receive, _send) -> None:
        observed["query_string"] = scope["query_string"]
        observed["oauth_state"] = scope["state"]["misa_meta_instagram_oauth"]

    scope = {
        "type": "http",
        "path": "/api/v1/admin/integrations/instagram/facebook-login/callback",
        "query_string": b"code=authorization-code&state=oauth-state&error_description=not-retained",
    }

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(_message) -> None:
        return None

    asyncio.run(MetaOAuthCallbackLogRedactionMiddleware(app)(scope, receive, send))

    assert observed["query_string"] == b""
    assert observed["oauth_state"] == {
        "code": "authorization-code",
        "state": "oauth-state",
        "error": None,
    }


def test_oauth_exchanges_and_encrypts_only_the_selected_page_token(
    db_session,
    monkeypatch,
    caplog,
) -> None:
    caplog.set_level(logging.INFO)
    account = _account(db_session)
    state = _state_from(begin_facebook_login(db_session, _settings(), account))
    encryption_key = Fernet.generate_key().decode("ascii")
    monkeypatch.setenv("CREDENTIAL_ENCRYPTION_KEY", encryption_key)
    get_settings.cache_clear()
    transport = _oauth_transport(
        [
            {
                "id": "456",
                "name": "MISA Page",
                "access_token": "page-access-token-secret",
                "instagram_business_account": {
                    "id": "123",
                    "username": "misa_business",
                    "account_type": "BUSINESS",
                },
            }
        ]
    )

    connection = complete_facebook_login(
        db_session,
        _settings(),
        state=state,
        code="authorization-code",
        transport=transport,
    )

    assert connection.integration_type == "instagram_facebook_login"
    assert connection.config["instagram_user_id"] == "123"
    assert connection.config["facebook_page_id"] == "456"
    assert connection.status == "UNVERIFIED"
    assert connection.is_default is False
    assert "page-access-token-secret" not in (connection.credential_ciphertext or "")
    assert decrypt_credential(connection.credential_ciphertext or "") == "page-access-token-secret"
    assert db_session.get(SystemState, f"meta.instagram.oauth.{state}") is None
    assert "test-app-secret" not in caplog.text
    assert "page-access-token-secret" not in caplog.text


def test_oauth_fails_safely_on_token_exchange_error_and_consumes_state(db_session) -> None:
    account = _account(db_session)
    state = _state_from(begin_facebook_login(db_session, _settings(), account))

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            json={"error": {"code": 190, "message": "provider diagnostic with secret"}},
        )

    with pytest.raises(InstagramIntegrationError) as error:
        complete_facebook_login(
            db_session,
            _settings(),
            state=state,
            code="authorization-code",
            transport=httpx.MockTransport(handler),
        )

    assert error.value.code == "token_expired"
    assert "provider diagnostic" not in str(error.value)
    assert db_session.get(SystemState, f"meta.instagram.oauth.{state}") is None


def test_multiple_linked_accounts_require_explicit_selection(db_session) -> None:
    account = _account(db_session)
    state = _state_from(begin_facebook_login(db_session, _settings(), account))
    pages = [
        {
            "id": "456",
            "name": "First Page",
            "access_token": "page-token-one",
            "instagram_business_account": {"id": "123", "username": "first"},
        },
        {
            "id": "789",
            "name": "Second Page",
            "access_token": "page-token-two",
            "instagram_business_account": {"id": "321", "username": "second"},
        },
    ]

    with pytest.raises(InstagramIntegrationError, match="META_INSTAGRAM_ACCOUNT_ID"):
        complete_facebook_login(
            db_session,
            _settings(),
            state=state,
            code="authorization-code",
            transport=_oauth_transport(pages),
        )

    assert db_session.scalars(select(IntegrationConnection)).all() == []


def test_graph_client_reads_profile_paginated_media_and_account_insights() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path.endswith("/123"):
            return httpx.Response(200, json={"id": "123", "username": "misa_business"})
        if request.url.path.endswith("/123/media"):
            if request.url.params.get("after") == "cursor-1":
                return httpx.Response(
                    200,
                    json={
                        "data": [{"id": "post-2", "media_type": "IMAGE"}],
                        "paging": {},
                    },
                )
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "post-1",
                            "media_type": "IMAGE",
                            "permalink": "https://www.instagram.com/p/one/",
                        }
                    ],
                    "paging": {"cursors": {"after": "cursor-1"}},
                },
            )
        if request.url.path.endswith("/123/insights"):
            return httpx.Response(
                200,
                json={
                    "data": [
                        {"name": "reach", "total_value": {"value": 20}},
                        {"name": "accounts_engaged", "total_value": {"value": 4}},
                    ]
                },
            )
        return httpx.Response(404, json={})

    with InstagramGraphClient(
        _settings(),
        "private-page-token",
        transport=httpx.MockTransport(handler),
    ) as graph:
        profile = graph.get_profile("123")
        media = graph.get_media("123", limit=2)
        insights = graph.get_insights("123")

    assert profile["username"] == "misa_business"
    assert [item["id"] for item in media] == ["post-1", "post-2"]
    assert insights == {"reach": 20, "accounts_engaged": 4}
    assert requests[2].url.params["after"] == "cursor-1"
    assert all(request.url.host == "graph.facebook.com" for request in requests)


def test_graph_permission_error_does_not_expose_token_or_provider_message(caplog) -> None:
    caplog.set_level(logging.INFO)
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            403,
            json={"error": {"code": 200, "message": "token=private-page-token"}},
        )

    with InstagramGraphClient(
        _settings(),
        "private-page-token",
        transport=httpx.MockTransport(handler),
    ) as graph:
        with pytest.raises(InstagramIntegrationError) as error:
            graph.get_profile("123")

    assert error.value.code == "permission_denied"
    assert "private-page-token" not in str(error.value)
    assert "token=private-page-token" not in str(error.value)
    assert "private-page-token" not in caplog.text


def test_expired_connection_token_stops_before_network_access() -> None:
    connection = IntegrationConnection(
        config={
            "instagram_user_id": "123",
            "token_expires_at": (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(),
        },
        credential_ciphertext="not-decrypted",
    )
    requests: list[httpx.Request] = []

    with pytest.raises(InstagramIntegrationError, match="expired"):
        fetch_instagram_snapshot(
            connection,
            _settings(),
            transport=httpx.MockTransport(lambda request: requests.append(request)),
        )

    assert requests == []


def test_account_selection_uses_configured_id_when_multiple_accounts_exist() -> None:
    from app.modules.integrations.instagram import InstagramAccount

    accounts = [
        InstagramAccount("123", "456", "Page A", "a", "BUSINESS", "token-a", None),
        InstagramAccount("321", "789", "Page B", "b", "CREATOR", "token-b", None),
    ]

    assert _select_professional_account(_settings(account_id="321"), accounts).username == "b"


def test_admin_live_connection_test_verifies_connection_without_returning_token(
    client,
    db_session,
    monkeypatch,
) -> None:
    from app.api.v1 import admin as admin_api

    root = _account(db_session)
    connection = IntegrationConnection(
        integration_type="instagram_facebook_login",
        name="Instagram @misa_business",
        config={"instagram_user_id": "123", "username": "misa_business"},
        credential_ciphertext="ciphertext-containing-no-readable-token",
        status="UNVERIFIED",
        is_enabled=True,
        is_default=False,
        created_by_user_id=root.id,
        created_at=utc_now(),
        updated_at=utc_now(),
    )
    db_session.add(connection)
    db_session.commit()
    monkeypatch.setattr(admin_api, "get_settings", lambda: _settings())
    monkeypatch.setattr(
        admin_api,
        "fetch_instagram_snapshot",
        lambda *_args, **_kwargs: InstagramSnapshot(
            profile={"id": "123", "username": "misa_business"},
            media=[{"id": "post-1"}],
            insights={"reach": 20},
        ),
    )
    headers = _headers(root)

    response = client.post(
        f"/api/v1/admin/integrations/{connection.id}/test",
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json()["outcome"] == "SUCCEEDED"
    assert "misa_business" in response.json()["summary"]
    db_session.refresh(connection)
    assert db_session.get(IntegrationConnection, connection.id).status == "VERIFIED"
    assert db_session.query(IntegrationConnectionTest).filter_by(
        connection_id=connection.id
    ).one().outcome == "SUCCEEDED"
    listing = client.get("/api/v1/admin/integrations", headers=headers)
    assert listing.status_code == 200
    assert "ciphertext-containing-no-readable-token" not in listing.text
    assert listing.json()[0]["credential_configured"] is True
    assert client.post(
        f"/api/v1/admin/integrations/{connection.id}/default",
        headers=headers,
    ).status_code == 200


def test_super_admin_can_start_facebook_login_but_regular_user_cannot(
    client,
    db_session,
    monkeypatch,
) -> None:
    from app.api.v1 import admin as admin_api

    root = _account(db_session)
    regular = _account(db_session, "USER", "misa-user")
    monkeypatch.setattr(admin_api, "get_settings", lambda: _settings())

    response = client.post(
        "/api/v1/admin/integrations/instagram/facebook-login/start",
        headers=_headers(root),
    )
    denied = client.post(
        "/api/v1/admin/integrations/instagram/facebook-login/start",
        headers=_headers(regular),
    )

    assert response.status_code == 200
    assert "test-app-secret" not in response.text
    assert response.json()["authorization_url"].startswith(
        "https://www.facebook.com/v27.0/dialog/oauth?"
    )
    assert denied.status_code == 403


def test_research_agent_uses_only_the_verified_shared_account(
    client,
    db_session,
    monkeypatch,
    tmp_path,
) -> None:
    root = _account(db_session)
    owner = _account(db_session, "USER", "research-user")
    context = CompanyContext(owner_user_id=owner.id, name="MISA Context", version=1)
    connection = IntegrationConnection(
        integration_type="instagram_facebook_login",
        name="Instagram @misa_business",
        config={
            "instagram_user_id": "123",
            "facebook_page_id": "456",
            "username": "misa_business",
        },
        credential_ciphertext="encrypted-token",
        status="VERIFIED",
        is_enabled=True,
        is_default=True,
        created_by_user_id=root.id,
        created_at=utc_now(),
        updated_at=utc_now(),
    )
    db_session.add_all([context, connection])
    db_session.commit()
    settings = Settings(
        DATABASE_URL="sqlite:///:memory:",
        APP_SIGNING_SECRET="research-test-signing-secret-long-enough",
        RESEARCH_CHECKPOINT_URL=str(tmp_path / "instagram-checkpoints.sqlite3"),
        RESEARCH_TASK_MODE="background",
    )
    monkeypatch.setattr(research_service, "get_settings", lambda: settings)
    monkeypatch.setattr(research_execution, "get_settings", lambda: settings)
    monkeypatch.setattr(
        research_agents,
        "fetch_instagram_snapshot",
        lambda *_args, **_kwargs: InstagramSnapshot(
            profile={
                "id": "123",
                "username": "misa_business",
                "account_type": "BUSINESS",
                "followers_count": 40,
                "media_count": 1,
            },
            media=[
                {
                    "id": "post-1",
                    "media_type": "IMAGE",
                    "timestamp": "2026-01-01T10:00:00+0000",
                    "caption": "A product update",
                    "like_count": 5,
                    "comments_count": 2,
                    "permalink": "https://www.instagram.com/p/post-1/",
                }
            ],
            insights={"reach": 25},
        ),
    )

    created = client.post(
        "/api/v1/research/jobs",
        headers=_headers(owner),
        json={
            "objective": "Analyze our Instagram account performance",
            "company_context_id": str(context.id),
            "research_focus": ["Social media strategy"],
        },
    )

    assert created.status_code == 201, created.text
    plan = created.json()["current_iteration_detail"]["plan"]["tasks"]
    instagram_task = next(task for task in plan if task["selected_agent"] == "instagram")
    assert instagram_task["availability_status"] == "AVAILABLE"
    assert instagram_task["permitted_source_refs"] == ["instagram:shared-account"]
    job_id = created.json()["id"]
    started = client.post(f"/api/v1/research/jobs/{job_id}/start", headers=_headers(owner))

    assert started.status_code == 200, started.text
    detail = client.get(f"/api/v1/research/jobs/{job_id}", headers=_headers(owner)).json()
    tasks = detail["current_iteration_detail"]["tasks"]
    assert detail["status"] == "COMPLETED", [
        {"agent": task["agent"], "status": task["status"], "error": task["error_message"]}
        for task in tasks
    ]
    evidence = db_session.query(ResearchEvidence).filter_by(
        research_job_id=uuid.UUID(job_id),
        agent_name="instagram",
    ).all()
    assert {item.source_type for item in evidence} == {"instagram_account"}, detail["current_iteration_detail"]
    assert all(item.is_simulated is False for item in evidence)
    assert any(item.original_post_permalink == "https://www.instagram.com/p/post-1/" for item in evidence)
