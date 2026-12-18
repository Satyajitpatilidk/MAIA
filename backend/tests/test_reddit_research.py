"""No network, real credentials, Redis instance or customer database required."""
from contextlib import nullcontext
import json
from types import SimpleNamespace

import httpx
import pytest
from pydantic import SecretStr

from app.api.v1 import research
from app.db.revision13.models import CompanyContext
from app.modules.research import reddit, registry, service, execution
from app.modules.research.schemas import RedditSelection
from tests.test_research_orchestration import _configure_research, _user


class Memory:
    def __init__(self):
        self.data = {}
        self.allowed = 1
        self.expiry = {}

    def set(self, key, value, ex):
        self.data[key] = value
        self.expiry[key] = ex

    def get(self, key):
        return self.data.get(key)

    def exists(self, key):
        return key in self.data

    def delete(self, key):
        self.data.pop(key, None)

    def lock(self, *args, **kwargs):
        return nullcontext()

    def eval(self, script, count, key, *args):
        if count == 1:
            if "TTL" in script:
                self.set(key, "1", ex=args[0])
            else:
                self.delete(key)
        return self.allowed


@pytest.fixture
def setup(db_session, monkeypatch, tmp_path):
    _configure_research(monkeypatch, tmp_path)
    settings = service.get_settings()
    settings.RESEARCH_REDDIT_ENABLED = True
    settings.RESEARCH_REDDIT_EXA_AUTHORIZED = False
    settings.RESEARCH_REDDIT_NATIVE_AUTHORIZED = True
    settings.OPPORTUNITY_REDDIT_AGENT = "mock-misa"
    settings.RESEARCH_REDDIT_CLIENT_ID = "test-client"
    settings.RESEARCH_REDDIT_CLIENT_SECRET = SecretStr("fake-secret")
    settings.RESEARCH_REDDIT_VOLATILE_URL = SecretStr("mock")
    settings.RESEARCH_REDDIT_QPM = 5
    for module in (reddit, registry, research):
        monkeypatch.setattr(module, "get_settings", lambda: settings)
    cache = Memory()
    monkeypatch.setattr(reddit, "volatile", lambda _: cache)
    owner, headers = _user(db_session, "sample-owner")
    _, other = _user(db_session, "sample-other")
    company = CompanyContext(owner_user_id=owner.id, name="Company", version=1)
    db_session.add(company)
    db_session.commit()
    payload = dict(company_context_id=str(company.id), objective="Compare pricing concerns",
                   research_focus=["Market positioning"],
                   reddit=dict(provider="native", subreddit="ERP", query="Acme", only=True))
    calls = []
    responses = []

    def respond(request):
        calls.append(request)
        assert responses, f"Unexpected request {request.url.path}"
        status, body = responses.pop(0)
        return httpx.Response(status, json=body)
    original = httpx.Client
    monkeypatch.setattr(reddit, "httpx", SimpleNamespace(
        Client=lambda **kwargs: original(transport=httpx.MockTransport(respond), **kwargs),
        HTTPError=httpx.HTTPError, TimeoutException=httpx.TimeoutException))
    return SimpleNamespace(settings=settings, cache=cache, headers=headers, other=other,
                           payload=payload, responses=responses, calls=calls)


def listing(*rows):
    return {"data": {"children": list(rows)}}


def row(name="t3_ab", **kwargs):
    return dict(kind=name[:2], data=dict(name=name, subreddit="ERP", subreddit_type="public",
        author="never-keep", created_utc=1700000000, score=3, permalink="/r/ERP/comments/ab/some_slug/",
        **kwargs))


def auth():
    return 200, dict(access_token="test-access", token_type="bearer", expires_in=600)


def execute(client, s):
    response = client.post("/api/v1/research/jobs", headers=s.headers, json=s.payload)
    assert response.status_code == 201, response.text
    path = "/api/v1/research/jobs/" + response.json()["id"]
    started = client.post(path + "/start", headers=s.headers)
    assert started.status_code == 200, started.text
    detail = client.get(path, headers=s.headers).json()
    iteration = detail["current_iteration_detail"]
    assert detail["status"] in ("COMPLETED", "PARTIAL"), iteration["tasks"]
    return path + "/iterations/" + iteration["id"] + "/reddit", iteration


def test_native_graph_is_private_transient_and_read_only(client, setup, monkeypatch, tmp_path):
    s = setup
    assert execution._graph_runtime() is not None
    monkeypatch.setattr(service, "resolve_chat_provider", lambda *args: pytest.fail("AI planner called"))
    post = row(title="private-sample-title", selftext="sample-text", num_comments=8)
    child = row("t1_child", parent_id="t1_top", link_id="t3_ab", body="reply")
    top = row("t1_top", parent_id="t3_ab", link_id="t3_ab", body="opinion", replies=listing(child))
    s.responses.extend([auth(), (200, listing(post, post, row("t3_other", over_18=True))),
                        (200, [listing(post), listing(top)])])
    options = client.get("/api/v1/research/options", headers=s.headers)
    assert "fake-secret" not in options.text
    assert options.json()["reddit_providers"][0]["available"]
    assert client.post("/api/v1/research/jobs", headers=s.other, json=s.payload).status_code == 404
    path, iteration = execute(client, s)
    assert [(t["agent"], t["status"]) for t in iteration["tasks"]] == [("reddit", "COMPLETED")]
    assert "private-sample-title" not in json.dumps(iteration)
    assert "test-access" not in json.dumps(iteration)
    assert "test-access" not in str(s.cache.data)
    assert "private-sample-title" not in str(s.cache.data)
    assert b"private-sample-title" not in (tmp_path / "research-checkpoints.sqlite3").read_bytes()
    assert client.post(path, headers=s.other).status_code == 404
    assert client.delete(path, headers=s.other).status_code == 404
    preview = client.post(path, headers=s.headers)
    assert preview.status_code == 200, preview.text
    assert "no-store" in preview.headers["cache-control"]
    assert "never-keep" not in preview.text
    assert len(preview.json()["items"]) == 1
    assert preview.json()["items"][0]["title"] == "private-sample-title"
    assert client.post(path, json={"post": "t3_other"}, headers=s.headers).status_code == 404
    comments = client.post(path, json={"post": "t3_ab"}, headers=s.headers).json()["items"]
    assert [item["parent"] for item in comments] == ["t3_ab", "t1_top"]
    assert [r.method for r in s.calls] == ["POST", "GET", "GET"]
    assert s.calls[0].url.path == "/api/v1/access_token"
    assert s.calls[1].url.path == "/r/ERP/search"
    assert s.calls[1].url.params["restrict_sr"] == "true"
    assert s.calls[2].url.path == "/comments/ab"
    assert reddit.TTL in s.cache.expiry.values()
    assert client.delete(path, headers=s.headers).status_code == 204
    assert client.post(path, headers=s.headers).status_code == 410
    assert "private-sample-title" not in str(s.cache.data)


@pytest.mark.parametrize("mode", ["mixed", "off", "disabled", "error"])
def test_optional_source_does_not_block_existing_research(client, setup, mode):
    s = setup
    s.payload["reddit"]["only"] = False
    if mode == "off":
        del s.payload["reddit"]
    elif mode == "disabled":
        s.settings.RESEARCH_REDDIT_ENABLED = False
    elif mode == "error":
        s.responses.extend([auth(), (403, {"detail": "sensitive-body"})])
    else:
        s.responses.extend([auth(), (200, listing())])
    _, iteration = execute(client, s)
    status = {t["agent"]: t["status"] for t in iteration["tasks"]}
    assert status["reader"] == status["synthesizer"] == "COMPLETED"
    assert status.get("reddit") == dict(off=None, mixed="COMPLETED", disabled="SKIPPED", error="FAILED")[mode]
    assert "sensitive-body" not in json.dumps(iteration)
    assert len(s.calls) == (2 if mode in ("mixed", "error") else 0)


def test_token_renewal_rate_limit_and_provider_states(setup):
    s = setup
    selection = RedditSelection(provider="native", subreddit="ERP")
    def collect():
        return reddit.collect(selection, s.settings, s.cache, lambda: None)
    s.responses.extend([auth(), (401, {}), auth(), (200, listing())])
    collect()
    assert [r.url.path for r in s.calls] == ["/api/v1/access_token", "/r/ERP/new"] * 2
    assert 570 in s.cache.expiry.values()
    s.cache.allowed = 0
    with pytest.raises(reddit.PreviewError, match="budget"):
        collect()
    assert len(s.calls) == 4
    s.cache.allowed = 1
    s.responses.append((429, {}))
    with pytest.raises(reddit.PreviewError, match="budget"):
        collect()
    assert s.cache.exists(reddit.PREFIX + "native:blocked")
    s.settings.RESEARCH_REDDIT_NATIVE_AUTHORIZED = False
    assert "Awaiting" in reddit.providers(s.settings)[0]["reason"]
    s.settings.RESEARCH_REDDIT_CLIENT_SECRET = SecretStr("")
    assert "not configured" in reddit.providers(s.settings)[0]["reason"]


def test_authorized_indexed_search_stays_separate(client, setup, monkeypatch):
    s = setup
    s.settings.RESEARCH_REDDIT_EXA_AUTHORIZED = True
    s.payload["reddit"]["provider"] = "exa"
    monkeypatch.setattr(reddit, "DiscoverySettings", lambda: SimpleNamespace(
        DISCOVERY_PROVIDER="exa", EXA_API_KEY=SecretStr("mock-only")))
    monkeypatch.setattr(reddit, "search_discussions", lambda search, now: [
        dict(url="https://www.reddit.com/r/ERP/comments/ab/", title="indexed",
             community="r/ERP", published=None, snippet="indexed-only")])
    path, _ = execute(client, s)
    preview = client.post(path, headers=s.headers)
    assert preview.json()["provider"] == "exa"
    assert client.post(path, json={"post": "t3_ab"}, headers=s.headers).status_code == 404
    assert not s.calls


def test_reject_extra_parameters_and_unrelated_agents(client, setup):
    s = setup
    assert client.post("/api/v1/research/agents/discover/run", headers=s.headers, json=s.payload).status_code == 422
    for forbidden in ({"submit": True}, {"ai": True}, {"subreddit": "../private"}, {"provider": "other"}):
        response = client.post("/api/v1/research/jobs", headers=s.headers,
            json={**s.payload, "reddit": {**s.payload["reddit"], **forbidden}})
        assert response.status_code == 422
    assert not s.calls



def test_celery_dispatch_reloads_scope_and_ignores_repeat_delivery(client, setup, monkeypatch):
    from app.modules.research import worker
    s = setup
    s.settings.RESEARCH_TASK_MODE = "celery"
    deliveries = []
    monkeypatch.setattr(worker, "enqueue_research_task", lambda **kwargs: deliveries.append(kwargs))
    s.responses.extend([auth(), (200, listing(row()))])
    job = client.post("/api/v1/research/jobs", headers=s.headers, json=s.payload).json()
    path = "/api/v1/research/jobs/" + job["id"]
    assert client.post(path + "/start", headers=s.headers).status_code == 200
    assert not s.calls
    assert set(deliveries[0]) == {"owner_user_id", "job_id", "iteration_id", "dispatch_id"}
    for _ in range(2):
        worker.execute_research_task.run(**deliveries[0])
    assert len(s.calls) == 2
    assert client.get(path, headers=s.headers).json()["status"] == "COMPLETED"


def test_removed_post_purges_preview(client, setup):
    s = setup
    s.responses.extend([auth(), (200, listing(row())), (404, {})])
    path, _ = execute(client, s)
    assert client.post(path, json={"post": "t3_ab"}, headers=s.headers).status_code == 410
    assert client.post(path, headers=s.headers).status_code == 410
    assert not any("preview:" in key for key in s.cache.data)


def test_provider_revocation_after_planning(client, setup):
    s = setup
    job = client.post("/api/v1/research/jobs", headers=s.headers, json=s.payload).json()
    path = "/api/v1/research/jobs/" + job["id"]
    s.settings.RESEARCH_REDDIT_NATIVE_AUTHORIZED = False
    assert client.post(path + "/start", headers=s.headers).status_code == 200
    task = client.get(path, headers=s.headers).json()["current_iteration_detail"]["tasks"][0]
    assert task["status"] == "SKIPPED"
    assert not s.calls


def test_reject_persistent_redis_and_write_urls(monkeypatch):
    settings = SimpleNamespace(RESEARCH_REDDIT_VOLATILE_URL=SecretStr("mock"))
    cache = SimpleNamespace(config_get=lambda key: {key: "yes"}, info=lambda _: {})
    monkeypatch.setattr(reddit.Redis, "from_url", lambda *a, **k: cache)
    with pytest.raises(reddit.PreviewError):
        reddit.volatile(settings)
    for url in ["https://oauth.reddit.com/api/comment", "https://example.org/search"]:
        with pytest.raises(ValueError):
            reddit.reddit_read(None, url, {}, "", "")


def test_approval_rejection_never_collects(client, setup):
    s = setup
    s.payload["require_approval"] = True
    job = client.post("/api/v1/research/jobs", headers=s.headers, json=s.payload).json()
    path = "/api/v1/research/jobs/" + job["id"]
    assert client.post(path + "/start", headers=s.headers).status_code == 200
    task = client.get(path, headers=s.headers).json()["current_iteration_detail"]["tasks"][0]
    assert task["status"] == "WAITING_APPROVAL"
    assert client.post(path + "/tasks/" + task["id"] + "/approval",
                       headers=s.headers, json={"approved": False}).status_code == 200
    assert not s.calls


def test_stop_between_oauth_and_listing(setup):
    s = setup
    s.responses.append(auth())

    def active():
        if s.calls:
            raise reddit.PreviewError("Stopped")

    with pytest.raises(reddit.PreviewError, match="Stopped"):
        reddit.collect(RedditSelection(provider="native", query="ERP"), s.settings, s.cache, active)
    assert [r.url.path for r in s.calls] == ["/api/v1/access_token"]


def test_no_findings_from_preview_agent():
    from app.modules.research.graph import _validate_agent_output
    with pytest.raises(ValueError, match="cannot be persisted"):
        _validate_agent_output(SimpleNamespace(agent_name="reddit"), SimpleNamespace(findings=["sample"]))


def test_non_native_scope_and_unapproved_provider_do_not_call_network(client, setup):
    s = setup
    s.settings.RESEARCH_REDDIT_NATIVE_AUTHORIZED = False
    _, iteration = execute(client, s)
    assert iteration["tasks"][0]["status"] == "SKIPPED"
    assert "Awaiting" in iteration["tasks"][0]["error_message"]
    assert not s.calls
