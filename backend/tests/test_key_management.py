from datetime import timedelta
import time

from cryptography.fernet import Fernet
import httpx
import pytest
from sqlalchemy import select

from app.api.v1 import keys, key_monitor
from app.core.config import get_settings
from app.db.revision13.models import AccountSession, CredentialSelection, Notification
from app.modules.competitors.discovery_provider import DiscoverySettings
from app.modules.identity.keyring import runtime_keys, instagram_source
from app.modules.integrations.instagram import page_expiry, InstagramIntegrationError, _response_json
from tests.test_revision13_identity import _account, _headers

BASE = "/api/v1/admin/keys"
SECRET = "dummy-key-for-test-only"


@pytest.fixture()
def sa(db_session, monkeypatch):
    monkeypatch.setattr(get_settings(), "CREDENTIAL_ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("GEMINI_API_KEY", "environment-placeholder")
    monkeypatch.setattr(keys, "probe", lambda key, token, *args: {
        "status": "invalid" if token == "invalid-test" else "healthy"
    })
    return _headers(_account(db_session, "SUPER_ADMIN", "root-key"))


@pytest.mark.parametrize("role", ["ADMIN", "USER"])
def test_permissions(role, client, db_session):
    h = _headers(_account(db_session, role, "other"))
    assert client.get(BASE, headers=h).status_code == 403
    assert client.post(BASE+"/gemini", headers=h, json={"revision":0, "action":"disable"}).status_code == 403


def test_rotation_and_disable(client, db_session, sa):
    def post(action, rev, **extra):
        response = client.post(BASE+"/gemini", headers=sa, json=dict(action=action, revision=rev, **extra))
        assert SECRET not in response.text
        return response
    def current():
        return runtime_keys(DiscoverySettings()).GEMINI_API_KEY.get_secret_value()
    assert post("prepare", 0, secret=SECRET).json()["outcome"] == "tested"
    assert current() == "environment-placeholder"
    response = client.get(BASE, headers=sa)
    assert response.headers["cache-control"] == "no-store"
    assert SECRET not in response.text and "environment-placeholder" not in response.text
    assert post("activate", 0).status_code == 409
    assert post("activate", 1).status_code == 200
    assert current() == SECRET
    assert post("prepare", 2, secret="invalid-test").json()["outcome"] == "invalid"
    assert current() == SECRET
    assert post("activate", 3).status_code == 409
    assert post("rollback", 3).json()["outcome"] == "tested"
    assert post("activate", 4).status_code == 200
    assert current() == "environment-placeholder"
    assert post("disable", 5).status_code == 200
    assert current() == ""
    assert not runtime_keys(DiscoverySettings()).LLM_PROVIDER_API_KEY.get_secret_value()
    assert SECRET not in client.get(BASE, headers=sa).text
    assert SECRET not in post("prepare", 6, secret=[SECRET]).text


def test_meta_disabled_has_no_fallback(client, sa):
    assert client.post(BASE+"/instagram", headers=sa, json={"revision":0,"action":"disable"}).is_success
    with keys.Session(bind=key_monitor.get_sessionmaker().kw["bind"]) as db:
        connection, cfg, source = instagram_source(db, get_settings())
        assert source == "disabled" and not connection and not cfg.META_ACCESS_TOKEN.get_secret_value()


def test_legacy_expiry_and_throttle():
    assert page_expiry({"facebook_page_id":"123","token_expires_at":"old"}) is None
    with pytest.raises(InstagramIntegrationError) as error:
        _response_json(httpx.Response(429, json={"error":{"code":4}}))
    assert error.value.code == "rate_limited"


def test_aging_session_requires_reauth(client, db_session, sa):
    session = db_session.scalar(select(AccountSession))
    session.created_at -= timedelta(hours=1)
    db_session.commit()
    response = client.post(BASE+"/gemini", headers=sa, json={"action":"disable","revision":0})
    assert response.status_code == 403 and response.json()["detail"]["code"] == "reauth_required"


def test_expiry_and_alert_deduplication(client, db_session, sa, monkeypatch):
    def post(action, rev, **extra):
        return client.post(BASE+"/gemini", headers=sa, json=dict(action=action, revision=rev, **extra))
    assert post("prepare", 0, secret=SECRET).is_success
    row = db_session.get(CredentialSelection, "gemini")
    row.candidate = dict(row.candidate, until=1)
    db_session.commit()
    assert post("activate", 1).status_code == 409
    assert post("monitor", 1).is_success
    now = int(time.time())
    monkeypatch.setattr(keys, "probe", lambda *args: {"status":"healthy","expires_at":now+80000})
    for _ in range(2):
        db_session.refresh(row)
        row.next_check = 1
        db_session.commit()
        key_monitor.run_checks()
    db_session.refresh(row)
    assert row.next_check > now and not row.candidate
    assert len(db_session.scalars(select(Notification).where(Notification.category=="credentials")).all()) == 1


def test_selected_instagram_test_and_runtime_use_same_token(client, sa, monkeypatch):
    from app.api.v1 import admin
    from app.modules.identity.credentials import decrypt_credential
    from app.modules.integrations.instagram import InstagramSnapshot
    response = client.post(BASE + "/instagram", headers=sa, json={
        "action": "prepare", "revision": 0, "account": "123", "secret": SECRET
    })
    assert response.json()["outcome"] == "tested"
    assert client.post(BASE + "/instagram", headers=sa, json={"action":"activate","revision":1}).is_success
    path = "/api/v1/admin/integrations/instagram/graph-token"
    assert client.get(path, headers=sa).json() == {"active_source":"managed","missing_settings":[]}
    def fetch(connection, settings, **kwargs):
        assert connection.config["instagram_user_id"] == "123"
        assert decrypt_credential(connection.credential_ciphertext) == SECRET
        return InstagramSnapshot(profile={"username":"account"}, media=[], insights={})
    monkeypatch.setattr(admin, "fetch_instagram_snapshot", fetch)
    assert client.post(path+"/test", headers=sa).json()["outcome"] == "SUCCEEDED"


def test_environment_change_invalidates_candidate(client, sa, monkeypatch):
    path = BASE+"/gemini"
    assert client.post(path, headers=sa, json={
        "action":"prepare","source":"environment","revision":0
    }).json()["outcome"] == "tested"
    monkeypatch.setenv("GEMINI_API_KEY", "changed-environment-value")
    assert client.post(path, headers=sa, json={"action":"activate","revision":1}).status_code == 409


def test_diagnostics_exclude_secret_and_use_independent_lifetimes(monkeypatch, caplog):
    import logging
    from app.modules.identity.key_checks import diagnostics
    from tests.test_instagram_integration import _settings
    caplog.set_level(logging.INFO)
    now = int(time.time())
    def respond(request):
        assert request.url.path.endswith("/debug_token")
        return httpx.Response(200, json={"data":{
            "app_id":"test-app-id","is_valid":True,"type":"PAGE","expires_at":0,
            "data_access_expires_at":now+40000,"scopes":["instagram_basic"],"token":SECRET}})
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        info = diagnostics(client, _settings(), SECRET)
    assert info == {"type":"PAGE","scopes":["instagram_basic"],"data_access_expires_at":now+40000}
    assert SECRET not in caplog.text


def test_bounded_meta_probe_and_retry(monkeypatch):
    from app.modules.identity.key_checks import meta_check
    from tests.test_instagram_integration import _settings

    monkeypatch.setattr("app.modules.identity.key_checks.get_settings", lambda: _settings())
    paths = []
    def respond(request):
        paths.append(request.url.path)
        if request.url.path.endswith("/debug_token"):
            return httpx.Response(200, json={"data": {"type": "PAGE", "is_valid": True}})
        assert "access_token" not in request.url.params
        assert request.headers["authorization"] == "Bearer " + SECRET
        return httpx.Response(429, headers={"x-app-usage": '{"call_count":98}'},
                              json={"error": {"code": 4, "error_subcode": 33, "message": SECRET}})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        result = meta_check(client, SECRET, "123", "")
    assert len(paths) == 2
    assert result["status"] == "rate_limited" and result["usage"] == 98
    assert result["code"] == 4 and result["error_subcode"] == 33
    assert SECRET not in str(result)


def test_renewal_requires_eligible_token_and_confirmation(client, monkeypatch, sa):
    def submit(revision, action, **extra):
        return client.post(BASE + "/instagram", headers=sa, json=dict(revision=revision, action=action, **extra))
    assert submit(0, "renew").status_code == 409
    monkeypatch.setattr(keys, "probe", lambda *a: {"status": "healthy", "type":"USER",
                                                "expires_at": int(time.time()) + 3600})
    monkeypatch.setattr(keys, "_exchange_long_lived_token", lambda *a, **kw: ("new-value", None))
    assert submit(0, "prepare", account="123", secret=SECRET).is_success
    assert submit(1, "activate").is_success
    assert submit(2, "renew").json()["outcome"] == "tested"
    inventory = client.get(BASE, headers=sa).json()["entries"][0]
    assert inventory["candidate"]["identifier"] != inventory["identifier"]
    assert submit(3, "activate").is_success
    assert client.get(BASE, headers=sa).json()["entries"][0]["identifier"] == inventory["candidate"]["identifier"]


def test_invalid_user_token_preserves_expiry_and_provider_subcode():
    from app.modules.identity.key_checks import diagnostics
    from tests.test_instagram_integration import _settings

    def respond(request):
        return httpx.Response(200, json={"data": {
            "type": "USER", "is_valid": False, "expires_at": 100,
            "data_access_expires_at": int(time.time()) + 80000,
            "error": {"code": 190, "subcode": 463, "message": SECRET},
        }})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        result = diagnostics(client, _settings(), SECRET)
    assert result["status"] == "expired" and result["type"] == "USER"
    assert result["code"] == 190 and result["error_subcode"] == 463
    assert result["expires_at"] == 100 and SECRET not in str(result)
