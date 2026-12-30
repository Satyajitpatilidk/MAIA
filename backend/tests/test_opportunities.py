"""Standalone discovery tests using isolated databases and synthetic provider responses."""
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.v1 import opportunities as api
from app.api.v1.deps import get_current_account
from app.db.revision13.base import Revision13Base
from app.db.revision13.models import CompanyContext, CompanyOffering, OpportunityLead, UserAccount
from app.db.session import get_db
from app.modules.opportunities import connectors
from app.modules.opportunities.discovery import Configuration, Window, evaluate, plan

NOW = datetime(2026, 12, 15, 9, tzinfo=UTC)
WINDOW = Window(start=NOW-timedelta(hours=12), end=NOW, revision=1)
SETTINGS = SimpleNamespace(OPPORTUNITY_REDDIT_TOKEN=SecretStr("fixture"), OPPORTUNITY_REDDIT_AGENT="test",
                           OPPORTUNITY_REDDIT_ENABLED=True, OPPORTUNITY_X_TOKEN=SecretStr("fixture"),
                           OPPORTUNITY_X_ENABLED=True, OPPORTUNITY_X_ARCHIVE=False)


def conversation():
    return dict(key="x:42", text="Need inventory management help urgently", author="@example",
                kind="Reply", source="#inventory", published=NOW-timedelta(hours=1))


@pytest.mark.parametrize("method", ["Entire source", "Query based", "Both"])
@pytest.mark.parametrize("mode", ["Manual", "AI", "Hybrid"])
def test_matrix(mode, method):
    config = Configuration(sources=[{"value": "r/shop"}, {"value": "#shop", "origin": "AI"}],
                           queries=[{"value": "need"}], method=method, mode=mode)
    sources, queries = plan(config, WINDOW)
    assert sources == {"Manual": ["r/shop"], "AI": ["#shop"], "Hybrid": ["r/shop", "#shop"]}[mode]
    assert queries == ([] if method == "Entire source" else ["need"])


def test_sources_and_filtering():
    with pytest.raises(ValidationError):
        Configuration(sources=[{"value": "r/shop"}, {"value": "https://reddit.com/r/Shop/"}])
    with pytest.raises(ValidationError):
        Configuration(sources=[{"value": "#tag OR from:other"}])
    with pytest.raises(ValidationError):
        Window(start=NOW, end=NOW, revision=0)
    rows = [conversation(), dict(conversation(), source="#supply"),
            dict(conversation(), key="x:1", published=NOW-timedelta(days=5)),
            dict(conversation(), key="x:2", published=NOW),
            dict(conversation(), key="x:3", text="Already fixed our inventory management issues"),
            dict(conversation(), key="x:4", text="Looking for tax advice")]
    result = evaluate(rows, Configuration(), WINDOW, [SimpleNamespace(name="Inventory management",
                      description=None)], ["need"], NOW)
    assert list(result) == ["x:42"]
    assert result["x:42"]["sources"] == ["#inventory", "#supply"]
    assert result["x:42"]["methods"] == ["Entire source", "Query based"]


def test_owner_and_review(monkeypatch):
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Revision13Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as db:
        users = [UserAccount(username=n, login_id=n, password_hash="unused", user_role="USER")
                 for n in ("one", "two")]
        db.add_all(users)
        db.flush()
        context = CompanyContext(name="Warehouse", owner_user_id=users[0].id)
        db.add(context)
        db.flush()
        db.add(CompanyOffering(name="Inventory management", offering_type="SERVICE",
                               owner_user_id=users[0].id, company_context_id=context.id))
        db.commit()
        app = FastAPI()
        app.include_router(api.router)
        app.dependency_overrides[get_db] = lambda: db
        app.dependency_overrides[get_current_account] = lambda: users[0]
        monkeypatch.setattr(api, "get_settings", lambda: SETTINGS)
        monkeypatch.setattr(api, "utc_now", lambda: NOW)
        monkeypatch.setattr(api, "collect", lambda *a: ([conversation()], []))
        path = "/api/v1/opportunities/" + str(context.id)
        with TestClient(app) as client:
            assert client.get(path).json()["config"]["revision"] == 0
            config = {"sources": [{"value": "#inventory"}], "queries": [{"value": "need"}]}
            assert client.put(path, json=config).json()["revision"] == 1
            assert client.put(path, json=config).status_code == 409
            run = client.post(path+"/run", json=WINDOW.model_dump(mode="json"))
            lead = run.json()["leads"][0]
            url = path + "/leads/" + lead["id"]
            assert client.patch(url, json={"status":"Saved","notes":"Call later"}).status_code == 200
            again = client.post(path+"/run", json=WINDOW.model_dump(mode="json"))
            assert again.json()["leads"][0]["notes"] == "Call later"
            assert len(db.scalars(select(OpportunityLead)).all()) == 1
            app.dependency_overrides[get_current_account] = lambda: users[1]
            assert client.get(path).status_code == 404
            assert client.put(path, json=config).status_code == 404
            assert client.patch(url, json={"status":"Dismissed"}).status_code == 404
            users[1].user_role = "ADMIN"
            # Admin can use Opportunities but cannot discover another owner?s context.
            assert client.get(path).status_code == 404


def test_provider_contracts_and_archive():
    import httpx

    def handler(request):
        assert request.headers["Authorization"] == "Bearer fixture"
        if request.url.host == "api.x.com":
            return httpx.Response(200, json={"includes":{"users":[{"id":"9","username":"shop"}]},
                "data":[{"id":"42","author_id":"9","created_at":NOW.isoformat(),"text":"#retail",
                         "referenced_tweets":[{"type":"replied_to"}]}]})
        return httpx.Response(200, json={"data":{"children":[{"data":{"name":"t1_demo",
            "author":"shop","subreddit":"shop","created_utc":NOW.timestamp(),"body":"question",
            "permalink":"/r/shop/post/answer","parent_id":"t1_parent"}}]}})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        cfg = Configuration(kinds=["Reply"])
        warnings = []
        reddit = next(connectors.reddit(client, SETTINGS, "r/shop", cfg, warnings))
        assert reddit["kind"] == "Reply"
        x = next(connectors.x_posts(client, SETTINGS, "#retail", cfg, WINDOW, NOW, warnings))
        assert x["url"] == "https://x.com/shop/status/42"
        assert x["kind"] == "Reply"
        assert not list(connectors.x_posts(client, SETTINGS, "#retail", cfg, WINDOW,
                                           NOW+timedelta(days=9), warnings))
        assert "archive" in warnings[0]


def test_ai_output_is_validated_and_scoped(monkeypatch):
    from app.modules.opportunities import discovery
    from app.modules.chat.providers import ChatProviderEvent

    class Provider:
        def stream_chat(self, request):
            assert request.available_tools == ()
            assert "Logistics" in request.messages[-1]["content"]
            assert "Freight forwarding" in request.messages[-1]["content"]
            assert "Australia" in request.messages[-1]["content"]
            yield ChatProviderEvent(event_type="delta", text=(
                '{"ideas":[{"source":"#freight","query":"shipping delays","pain":"late shipment"}]}'
            ))

    monkeypatch.setattr(discovery, "chat_provider_configuration", lambda settings: ("gemini","test",SecretStr("fake")))
    monkeypatch.setattr(discovery, "resolve_chat_provider", lambda *args: Provider())
    result = discovery.suggest(SimpleNamespace(ENVIRONMENT="test"),
        SimpleNamespace(industry="Logistics", description="Shipping"),
        [SimpleNamespace(name="Freight forwarding", description=None)], [], ["Australia"])
    assert result.ideas[0].source == "#freight"
    with pytest.raises(ValidationError):
        discovery.Idea(source="https://example.org", query="shipping delays", pain="late shipment")


def test_fresh_opportunity_schema(tmp_path):
    cfg = Config(str(Path(__file__).resolve().parents[1]/"alembic_revision13.ini"))
    cfg.attributes["url"] = "sqlite:///" + (tmp_path/"oi.db").as_posix()
    command.upgrade(cfg, "head")
    engine = create_engine(cfg.attributes["url"])
    assert {"misa_opportunity_workspaces","misa_opportunity_leads"} <= set(inspect(engine).get_table_names())
    command.downgrade(cfg, "r13_0013")
    assert "misa_opportunity_leads" not in inspect(engine).get_table_names()
    # Exercise the repository's upgrade preflight on a disposable verified copy.
    import shutil
    import sqlite3
    backup = tmp_path/"backup.db"
    restored = tmp_path/"restored.db"
    engine.dispose()
    shutil.copyfile(tmp_path/"oi.db", backup)
    shutil.copyfile(backup, restored)
    with sqlite3.connect(restored) as conn:
        assert conn.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert conn.execute("SELECT version_num FROM misa_alembic_version").fetchone() == ("r13_0013",)
    conn.close()
    cfg.attributes["backup_verification"] = {
        "backup_reference": backup.name, "restore_test_reference": restored.name,
        "verified_by": "pytest", "verified_at": datetime.now(UTC).isoformat(),
    }
    command.upgrade(cfg, "head")
    command.upgrade(cfg, "head")
    assert "misa_opportunity_leads" in inspect(engine).get_table_names()
    engine.dispose()

@pytest.fixture()
def flow(monkeypatch):
    from sqlalchemy.orm import sessionmaker
    from app.modules.opportunities import execution
    from app.db.session import use_sessionmaker
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread":False})
    Revision13Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine,expire_on_commit=False,autoflush=False)
    use_sessionmaker(factory)
    settings = SimpleNamespace(**vars(SETTINGS),OPPORTUNITY_SENDERS=SecretStr(""),
        OPPORTUNITY_PUBLISH_ENABLED=False,OPPORTUNITY_DAILY_CENTS=500,OPPORTUNITY_MONTHLY_CENTS=1000,
        OPPORTUNITY_AI_ANALYSIS=False, OPPORTUNITY_RETENTION_DAYS=30)
    monkeypatch.setattr(api,"get_settings",lambda:settings)
    monkeypatch.setattr(api,"utc_now",lambda:NOW)
    monkeypatch.setattr(execution,"get_settings",lambda:settings)
    monkeypatch.setattr(execution,"utc_now",lambda:NOW)
    monkeypatch.setattr(api,"collect",lambda *a:([conversation()],[]))
    with factory() as db:
        owner=UserAccount(username="Org",login_id="org",password_hash="unused",user_role="USER")
        db.add(owner)
        db.flush()
        ctx=CompanyContext(name="Example",owner_user_id=owner.id)
        db.add(ctx)
        db.flush()
        db.add(CompanyOffering(name="Inventory management",offering_type="PRODUCT",
                               owner_user_id=owner.id,company_context_id=ctx.id))
        db.commit()
        path="/api/v1/opportunities/"+str(ctx.id)
        app=FastAPI()
        app.include_router(api.router)
        app.dependency_overrides[get_current_account]=lambda:owner
        try:
            with TestClient(app) as client:
                r=client.put(path,json={"sources":[{"value":"#inventory"}],"queries":[{"value":"need"}]})
                assert r.status_code==200,r.text
                yield SimpleNamespace(client=client,path=path,db=db,owner=owner,ctx=ctx,
                                      settings=settings,factory=factory)
        finally:
            use_sessionmaker(None)
    engine.dispose()


def test_discussion_search_is_ephemeral_and_scoped(flow, monkeypatch):
    import httpx
    from app.modules.opportunities import previews

    f = flow
    f.settings.OPPORTUNITY_BROWSER_ONLY = True
    endpoint = f.path + "/reddit-search"
    settings = SimpleNamespace(DISCOVERY_PROVIDER="exa", EXA_API_KEY=SecretStr("fixture"))
    monkeypatch.setattr(previews, "DiscoverySettings", lambda: settings)
    calls = []
    def row(path, age=1):
        return {"url": "https://www.reddit.com/r/" + path, "title": "Example",
                "publishedDate": (NOW - timedelta(hours=age)).isoformat(),
                "highlights": ["<b>Looking</b> for help " + "x"*300]}

    def search(url, **kwargs):
        calls.append(kwargs["json"])
        return httpx.Response(200, request=httpx.Request("POST", url), json={"results": [
            row("ERP/comments/a/title", 3), row("erp/comments/a/title?foo=1"),
            row("erp/comments/b/title"), row("other/comments/c/title"),
            row("erp/comments/d/title", 48), row("erp/comments/e/title/f"),
            {"url": "https://evil.example/comments/g/"}, {"url": "https://reddit.com/r/ERP/comments/h/"},
            None, row("erp/comments/i/title", -1),
        ]})
    monkeypatch.setattr(previews.httpx, "post", search)
    body = {"phrase": "need help", "community": "ERP", "period": "day"}
    assert f.client.post(endpoint, json={}).status_code == 422
    assert f.client.post(endpoint, json={**body, "community": "../bad"}).status_code == 422
    assert f.client.post("/api/v1/opportunities/00000000-0000-0000-0000-000000000000/reddit-search",
                         json=body).status_code == 404
    assert not calls
    response = f.client.post(endpoint, json=body)
    assert response.status_code == 200, response.text
    assert "no-store" in response.headers["cache-control"]
    cards = response.json()["results"]
    assert len(cards) == 2 and cards[0]["url"].endswith("/comments/b/")
    assert cards[0]["snippet"].startswith("Looking for") and len(cards[0]["snippet"]) == 240
    assert calls[0]["query"] == body["phrase"] and calls[0]["numResults"] == 10
    assert "reddit.com/r/ERP/comments/" in calls[0]["includeDomains"]
    for hours in (6, 12):
        resp = f.client.post(endpoint, json={**body, "period": f"{hours}h"})
        assert resp.status_code == 200
        assert calls[-1]["startPublishedDate"] == (NOW - timedelta(hours=hours)).isoformat()
        assert calls[-1]["endPublishedDate"] == NOW.isoformat()
    comments = f.client.post(endpoint, json={**body, "kind": "comments"}).json()["results"]
    assert len(comments) == 1 and comments[0]["url"].endswith("/comments/e/_/f/")
    page = f.client.get(f.path).json()
    assert not page["bookmarks"] and not page["leads"] and not page["runs"]
    assert "Looking for help" not in str(page)
    monkeypatch.setattr(previews.httpx, "post", lambda *a, **kw: httpx.Response(402, text="private"))
    failed = f.client.post(endpoint, json=body)
    assert failed.status_code == 429 and "private" not in failed.text
    settings.DISCOVERY_PROVIDER = "mock"
    assert f.client.post(endpoint, json=body).status_code == 503


def test_browser_search_and_link_only_bookmarks(flow):
    f = flow
    f.settings.OPPORTUNITY_BROWSER_ONLY = True
    page = f.client.get(f.path).json()
    assert page["browser_only"] and not any(page["providers"].values())
    assert page["google_cx"] == ""
    f.settings.OPPORTUNITY_GOOGLE_CX = "demo-engine"
    assert f.client.get(f.path).json()["google_cx"] == "demo-engine"
    assert f.client.post(f.path + "/run", json=WINDOW.model_dump(mode="json")).status_code == 409
    path = f.path + "/bookmarks"
    body = {"action": "save", "revision": 1, "url": "https://www.reddit.com/r/ERP/comments/abc/title/def/?utm_source=app"}
    for invalid in ("https://reddit.com.evil.org/comments/abc/", "https://reddit.com/user/example", "javascript:alert(1)"):
        assert f.client.post(path, json={**body, "url": invalid}).status_code == 422
    saved = f.client.post(path, json=body)
    assert saved.status_code == 200, saved.text
    assert saved.json()["bookmarks"] == ["https://www.reddit.com/r/ERP/comments/abc/_/def/"]
    assert f.client.post(path, json=body).status_code == 409
    body["revision"] = saved.json()["revision"]
    assert f.client.post(path, json=body).json() == saved.json()
    config = f.client.get(f.path).json()["config"]
    assert "_reddit_links" not in config
    config["queries"] = [{"value": "new phrase"}]
    config = f.client.put(f.path, json=config).json()
    page = f.client.get(f.path).json()
    assert page["bookmarks"] == saved.json()["bookmarks"] and not page["leads"]
    body.update(action="remove", revision=config["revision"], url=page["bookmarks"][0])
    assert f.client.post(path, json=body).json()["bookmarks"] == []


def discover(f):
    response=f.client.post(f.path+"/run",json=WINDOW.model_dump(mode="json"))
    assert response.status_code==200,response.text
    return response.json()["leads"][0]


def test_outreach_approvals_and_metrics(flow):
    f=flow
    lead=discover(f)
    url=f.path+"/leads/"+lead["id"]
    assert f.client.get(url).json()["score"]==lead["score"]
    draft=f.client.post(url+"/outreach",json={"action":"generate"}).json()["workflow"]["draft"]
    payload={"action":"approve","sender":"Manual","message":draft["message"]}
    assert f.client.post(url+"/outreach",json=payload).status_code==409
    payload["rules_checked"]=True
    r=f.client.post(url+"/outreach",json=payload)
    assert r.json()["workflow"]["draft"]["confirmation"]
    r=f.client.post(url+"/outreach",json=dict(payload,action="edit",message="Changed"))
    assert "confirmation" not in r.json()["workflow"]["draft"]
    assert f.client.post(url+"/outreach",json=dict(payload,action="publish")).status_code==403
    assert f.client.post(url+"/outreach",json={"action":"manual"}).status_code==200
    assert f.client.post(url+"/outreach",json={"action":"manual"}).status_code==409
    assert f.client.patch(url,json={"status":"Converted","tags":"VIP","feedback":"Excellent"}).status_code==200
    stats=f.client.get(f.path+"/analytics?export=true").json()
    assert stats["counts"]["converted"]==1
    assert stats["counts"]["conversion_pct"]==100
    assert "@example" not in str(stats)


def test_contact_restriction_and_stale_review(flow):
    f=flow
    lead=discover(f)
    url=f.path+"/leads/"+lead["id"]
    assert f.client.patch(url,json={"status":"Saved","version_id":lead["version_id"],"blocked":True}).status_code==200
    assert f.client.patch(url,json={"status":"Saved","version_id":lead["version_id"]}).status_code==409
    assert f.client.post(url+"/outreach",json={"action":"generate"}).status_code==409


def test_budget_rejects_before_retrieval(flow):
    flow.settings.OPPORTUNITY_DAILY_CENTS=0
    assert flow.client.post(flow.path+"/run",json=WINDOW.model_dump(mode="json")).status_code==422
    assert not flow.client.get(flow.path).json()["runs"]


def test_scheduled_campaign_and_notifications(flow,monkeypatch):
    from app.modules.opportunities import execution
    from app.db.revision13.models import OpportunityCampaign, Notification
    f=flow
    r=f.client.post(f.path+"/campaigns",json={"name":"Warehouse","enabled":True})
    assert r.status_code==200,r.text
    url=f.path+"/campaigns/"+r.json()["id"]
    assert not f.client.post(url+"/pause").json()["enabled"]
    assert f.client.post(url+"/resume").json()["enabled"]
    copy=f.client.post(url+"/duplicate").json()
    assert not copy["enabled"]
    assert f.client.post(f.path+"/campaigns/"+copy["id"]+"/delete").status_code==200
    c=f.db.scalar(select(OpportunityCampaign))
    c.next_at=NOW-timedelta(minutes=1)
    f.db.commit()
    f.settings.OPPORTUNITY_X_ENABLED=False
    execution.tick(f.factory)
    execution.tick(f.factory)
    runs=f.client.get(f.path).json()["runs"]
    assert len(runs)==1 and runs[0]["status"]=="Partial"
    assert f.db.scalar(select(Notification)).owner_user_id==f.owner.id
    f.settings.OPPORTUNITY_X_ENABLED=True


def test_cancel_retry_and_no_overlap(flow,monkeypatch):
    from app.modules.opportunities import execution
    from app.modules.opportunities.service import configuration
    f=flow
    config=configuration(f.db,f.ctx.id)
    r=execution.enqueue(f.db,f.owner,f.ctx.id,config,WINDOW,f.settings,NOW)
    assert f.client.post(f.path+"/run",json=WINDOW.model_dump(mode="json")).status_code==409
    url=f.path+"/runs/"+str(r.id)
    assert f.client.post(url+"/cancel").json()["status"]=="Cancelled"
    f.settings.OPPORTUNITY_X_ENABLED=False
    retry=f.client.post(url+"/retry")
    assert retry.status_code==200,retry.text
    assert f.client.get(f.path+"/runs/"+retry.json()["id"]).json()["status"]=="Partial"


def test_ai_evidence_and_negative_filters(monkeypatch):
    from app.modules.opportunities import discovery
    config=Configuration(ai_analysis=True,exclusions="coffee",market="inventory")
    item=conversation()
    o=SimpleNamespace(name="Warehouse automation",description="Reconcile stock")
    j=discovery.Judgment(index=0,offering=0,quote="inventory",problem="Manual stock tracking",
                         intent="Active buyer",urgency="Urgent",confidence="High",open_need=True)
    monkeypatch.setattr(discovery,"classify",lambda *a:{item["key"]:(j,"fixture")})
    result=evaluate([item],config,WINDOW,[o],[],NOW,settings=SimpleNamespace(OPPORTUNITY_AI_ANALYSIS=True))
    assert result["x:42"]["offering"]==o.name
    config.exclusions="inventory"
    assert not evaluate([item],config,WINDOW,[o],[],NOW,settings=SimpleNamespace(OPPORTUNITY_AI_ANALYSIS=True))

def test_removal_suppression_and_followup(flow):
    from app.modules.opportunities import execution
    from app.db.revision13.models import Notification
    f=flow
    lead=discover(f)
    url=f.path+"/leads/"+lead["id"]
    f.client.patch(url,json={"status":"Saved","follow_up":NOW.date().isoformat(),"monitor":True})
    execution.tick(f.factory)
    execution.tick(f.factory)
    assert len(f.db.scalars(select(Notification).where(Notification.related_entity_type=="opportunity_lead")).all())==1
    assert f.client.delete(url).status_code==200
    assert f.client.get(url).status_code==404
    assert not f.client.post(f.path+"/run",json=WINDOW.model_dump(mode="json")).json()["leads"]
    assert not f.client.get(f.path).json()["leads"]


def test_mock_publish_binds_account_target_and_message(flow,monkeypatch):
    import json
    from app.modules.opportunities import outreach
    from app.db.revision13.models import UserPermissionOverride
    f=flow
    for action in ("publish","connect"):
        f.db.add(UserPermissionOverride(owner_user_id=f.owner.id,feature="opportunities",action=action,
                                       is_enabled=True,changed_by_user_id=f.owner.id))
    f.db.commit()
    f.settings.OPPORTUNITY_PUBLISH_ENABLED=True
    f.settings.OPPORTUNITY_SENDERS=SecretStr(json.dumps({str(f.ctx.id):{"@official":"fixture-token"}}))
    sent=[]
    class Client:
        def __init__(self,**kwargs): pass
        def __enter__(self): return self
        def __exit__(self,*args): pass
        def get(self,url,headers):
            assert url=="https://api.x.com/2/users/me"
            return SimpleNamespace(raise_for_status=lambda:None,json=lambda:{"data":{"username":"official"}})
        def post(self,url,headers,json):
            assert url=="https://api.x.com/2/tweets"
            sent.append(json)
            return SimpleNamespace(raise_for_status=lambda:None,json=lambda:{"data":{"id":"reply"}})
    monkeypatch.setattr(outreach.httpx,"Client",Client)
    account=f.client.post(f.path+"/accounts",json={"sender":"@official","connected":True})
    assert account.json()=={"@official":True}
    assert "fixture-token" not in f.client.get(f.path).text
    lead=discover(f)
    url=f.path+"/leads/"+lead["id"]+"/outreach"
    body={"sender":"@official","message":"Which warehouse?","rules_checked":True}
    assert f.client.post(url,json=dict(body,action="edit")).status_code==200
    result=f.client.post(url,json=dict(body,action="approve"))
    approval=result.json()["workflow"]["draft"]["confirmation"]
    assert not sent
    body.update(action="publish",confirmation=approval)
    assert f.client.post(url,json=dict(body,message="Changed")).status_code==409
    assert not sent
    assert f.client.post(url,json=body).status_code==200
    assert f.client.post(url,json=body).status_code==409
    assert sent==[{"text":"Which warehouse?","reply":{"in_reply_to_tweet_id":"42"}}]


def test_monitored_thread_alert_is_not_repeated(flow,monkeypatch):
    from app.db.revision13.models import Notification
    f=flow
    f.settings.OPPORTUNITY_DAILY_CENTS=600
    monkeypatch.setattr(api,"collect",lambda *a:([dict(conversation(),thread="t")],[]))
    lead=discover(f)
    url=f.path+"/leads/"+lead["id"]
    f.client.patch(url,json={"status":"Saved","monitor":True})
    monkeypatch.setattr(api,"collect",lambda *a:([dict(conversation(),thread="t",key="x:99",author="@other")],[]))
    discover(f)
    discover(f)
    assert len(f.db.scalars(select(Notification).where(Notification.title=="Monitored conversation updated")).all())==1


def test_restricted_offering_and_custom_query_only():
    from uuid import uuid4
    selected, second=uuid4(),uuid4()
    cfg=Configuration(method="Query based",queries=[{"value":"need","offering":str(selected)}])
    offers=[SimpleNamespace(id=selected,name="Shipping",description=None),
            SimpleNamespace(id=second,name="Inventory Management",description=None)]
    assert not evaluate([conversation()],cfg,WINDOW,offers,["need"],NOW)

def test_missing_schema_returns_actionable_service_error(flow):
    from app.db.revision13.models import OpportunityRun
    OpportunityRun.__table__.drop(flow.db.get_bind())
    response = flow.client.get(flow.path)
    assert response.status_code == 503
    assert "r13_0015" in response.json()["detail"]
    assert flow.client.get("/api/v1/opportunities/access").status_code == 200


def test_paused_platform_account_verification_makes_no_provider_request(flow, monkeypatch):
    from app.modules.opportunities import outreach
    f = flow
    f.settings.OPPORTUNITY_BROWSER_ONLY = True
    monkeypatch.setattr(api, "check", lambda db, actor, cid, action=None: f.ctx)
    f.settings.OPPORTUNITY_SENDERS = SecretStr('{"' + str(f.ctx.id) + '":{"@official":"fixture-token"}}')
    def forbidden(*args, **kwargs):
        raise AssertionError("Paused platform verification attempted an outbound request")
    monkeypatch.setattr(outreach.httpx, "Client", forbidden)
    response = f.client.post(f.path + "/accounts", json={"sender": "@official", "connected": True})
    assert response.status_code == 409
    assert "paused" in response.text.lower()
    assert f.client.get(f.path).json()["senders"].get("@official") is not True
    # Local disconnect remains available while paused.
    assert f.client.post(f.path + "/accounts", json={"sender": "@official", "connected": False}).status_code == 200
