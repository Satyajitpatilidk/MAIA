import io
from datetime import timedelta
import pytest
from tests.test_brand import setup, approve, draft, make_user
from app.db.revision13.models import BrandProfile
from app.db.revision13.base import utc_now
from app.modules.brand_intelligence.survey import render
from app.modules.brand_intelligence.profiles import parse
from uuid import UUID


@pytest.fixture
def workspace(setup, db_session):
    url, _, _ = setup
    pid = url.split("/")[-1]
    company = db_session.get(BrandProfile, UUID(pid)).company_context_id
    return url, "/api/v1/companies/"+str(company)+"/our-posts", pid


def check(r):
    assert r.status_code == 200, r.text[:350]
    return r.json()


def test_survey():
    for md in ("", draft()):
        form = render(md, None)
        assert len(form["sections"]) == 23
        form.update(name="Test", industry="Publishing", pillars="Ideas",
                    core="team, desk, day", colors="#222211", linkedin=0, instagram=1)
        form["sections"][1] = "Book sellers"
        result = render(md, form)["markdown"]
        _, s, parts = parse(result)
        assert "Book sellers" in parts[2] and s.hashtags["core"] == ["#team", "#desk", "#day"]
        assert render(result, None)["name"] == "Test"


def test_guide_management(client, workspace):
    url, root, pid = workspace
    vid = approve(client, url)
    base = root.replace("our-posts", "brand-profiles")
    assert client.post(base, json={"name": " lunar desk "}).status_code == 409
    r = check(client.post(url+"/manage", json=dict(action="duplicate",
              name="Second", expected_version=2, version_id=vid)))
    assert not r["approved"] and r["version"] == 1
    two = "/api/v1/brand-profiles/"+r["id"]
    check(client.post(two+"/default"))
    check(client.post(url+"/manage", json=dict(action="archive", expected_version=2)))
    assert client.post(
        url+"/versions", json={"markdown": draft(), "expected_version": 2}).status_code == 409
    check(client.post(url+"/manage", json=dict(action="restore", expected_version=2)))
    assert check(client.get(url))["approved"] == vid
    check(client.post(two+"/manage", json=dict(action="delete", expected_version=1)))
    assert len(check(client.get(base))) == 1


def entry(**kw):
    return dict(dict(platform="instagram", account="sample", external_id="one", format="static", published_at="2025-01-01T10:00:00Z", caption="Planning"), **kw)


def test_library(client, workspace, db_session):
    url, root, pid = workspace
    vid = approve(client, url)
    assert check(client.get(root+"/styles"))[0]["id"] == vid
    assert check(client.get(root+"/samples"))["rows"] == []
    key = check(client.post(root, json=entry(version_id=vid)))["id"]
    assert client.post(root, json=entry()).status_code == 409
    item = root+"/"+key
    snap = dict(observed_at="2025-01-02T10:00:00Z", scope="organic", metrics={"reach": 0})
    assert check(client.post(item+"/snapshots", json=snap))["added"]
    assert not check(client.post(item+"/snapshots", json=snap))["added"]
    p = check(client.get(root))[0]
    assert p["snapshots"][0]["metrics"] == {"reach": 0} and p["version"] == 2
    snap["metrics"]["reach"] = 10
    assert client.post(item+"/snapshots", json=snap).status_code == 409
    check(client.post(item+"/snapshots?correct="+p["snapshots"][0]["id"], json=snap))
    check(client.put(item+"?revision=1", json=entry(caption="Updated")))
    assert client.put(item+"?revision=1", json=entry()).status_code == 409
    assert check(client.get(item+"/history"))[0]["details"]["caption"] == "Planning"
    from PIL import Image
    raw = io.BytesIO()
    Image.new("RGB", (20, 20)).save(raw, "PNG")
    check(client.post(item+"/media", files={"files": ("photo.png", raw.getvalue(), "image/png")}))
    aid = check(client.get(root))[0]["assets"][0]["id"]
    assert client.get(root+"/media/"+aid).content == raw.getvalue()
    result = check(client.post(root+"/research",
                   json=dict(post_ids=[key], guide_id=pid, include_media=True)))
    assert len(result["source_ids"]) == 2
    check(client.post(item+"/archive?archived=true"))
    assert check(client.get(root)) == []
    headers, _ = make_user(db_session, "outsider")
    assert client.get(root+"/media/"+aid, headers=headers).status_code == 404


@pytest.mark.parametrize("kind", ["csv", "xlsx"])
def test_import(client, workspace, kind):
    _, root, _ = workspace
    rows = ["platform,account,external_id,format,published_at,observed_at,reach",
            "instagram,shop,11,static,2025-01-01T12:00,2025-01-02T12:00,0", "instagram,shop,12,static,2025-01-01T12:00,2025-01-02T12:00,-5"]
    data = "\n".join(rows).encode()
    if kind == "xlsx":
        from openpyxl import Workbook
        b = Workbook()
        for row in rows:
            b.active.append(row.split(","))
        raw = io.BytesIO()
        b.save(raw)
        data = raw.getvalue()
    result = check(client.post(root+"/preview", files={"file": ("posts."+kind, data)}))
    assert [r["action"] for r in result["rows"]] == ["create", "error"]
    e = result["rows"][0]["entry"]
    def submit(): return check(client.post(root+"/import", json={"entries": [e]}))
    assert submit()["created"] == 1
    assert submit()["created"] == 0
    e["snapshot"]["observed_at"] = "2025-01-03T12:00:00Z"
    batch = submit()
    assert batch["added"] == 1 and len(check(client.get(root))[0]["snapshots"]) == 2
    check(client.post(root+"/imports/"+batch["batch"]+"/reverse"))
    assert len(check(client.get(root))[0]["snapshots"]) == 1


def test_sync_grants(client, workspace, monkeypatch):
    from app.modules.brand_intelligence import social_sync
    from app.api.v1 import publications as api
    url, root, pid = workspace
    assert check(client.get(root+"/connections")) == []
    monkeypatch.setattr(api, "grants", lambda *args: {"ig": dict(
        key="ig", account_id="456", platform="instagram", version="v25.0", token="fixture")})

    def get(url, headers, params):
        if url.endswith("/media"):
            return {"data": [dict(id="123", timestamp="2025-02-01T02:00:00Z", media_type="IMAGE", caption="Local example", like_count=0)]}
        return {"data": [{"name": "reach", "values": [{"value": 23}]}]}
    monkeypatch.setattr(social_sync, "get", get)
    base = root+"/connections/ig/"
    check(client.post(base+"connect"))
    check(client.post(base+"sync"))
    p = check(client.get(root))[0]
    assert p["snapshots"][0]["metrics"] == {"reach": 23, "reactions": 0}
    check(client.post(base+"disconnect"))
    assert client.post(base+"sync").status_code == 422


def test_breakdown(client, workspace, db_session, setup):
    from app.api.v1.publications import performance
    url, root, pid = workspace
    version = approve(client, url)
    body = entry(version_id=version, objective="Brand awareness", snapshot=dict(
        observed_at="2025-01-08T10:00:00Z", scope="organic", metrics={"reach": 8}))
    for n in range(10):
        check(client.post(root, json={**body, "external_id": str(n)}))
    profile = db_session.get(BrandProfile, UUID(pid))
    rows = performance(db_session, profile.company_context_id,
                       setup[2], profile, "instagram", "Brand awareness")
    assert len(rows) == 1 and rows[0]["median"] == 8
    assert not performance(db_session, profile.company_context_id,
                           setup[2], profile, "instagram", "Lead generation")

def test_linkedin_organic_and_grant_scope(monkeypatch):
    from app.modules.brand_intelligence import social_sync
    from cryptography.fernet import Fernet
    import json
    key=Fernet.generate_key()
    grant=dict(key="li",owner="user",company="test",platform="linkedin",version="202609",account_id="42",token="test-only")
    monkeypatch.setenv("MISA_SOCIAL_KEY",key.decode())
    monkeypatch.setenv("MISA_SOCIAL_GRANTS",Fernet(key).encrypt(json.dumps([grant]).encode()).decode())
    assert not social_sync.grants("user","another")
    assert social_sync.grants("user","test")["li"]==grant
    def reply(url,headers,params):
        if url.endswith("/posts"):
            return {"elements":[dict(author="urn:li:organization:42",id="urn:li:share:123",lifecycleState="PUBLISHED",publishedAt=1735689600000,commentary="Test")]}
        assert "shares=List(urn%3Ali%3Ashare%3A123)" in url
        return {"elements":[dict(share="urn:li:share:123",totalShareStatistics={"impressionCount":30,"likeCount":0})]}
    monkeypatch.setattr(social_sync,"get",reply)
    rows,cursor=social_sync.fetch(grant,None,lambda:None)
    assert cursor is None and rows[0]["scope"]=="organic"
    assert rows[0]["metrics"]["reactions"]==0 and rows[0]["metrics"]["comments"] is None

def test_form_api(workspace,client):
    _,root,_=workspace
    url=root.replace("our-posts","style-questionnaire")
    values=check(client.post(url,json=dict(markdown="")))
    values.update(name="Desk",industry="Planning",pillars="Calendars")
    values["sections"][1]="Teams"
    md=check(client.post(url,json=dict(values=values)))["markdown"]
    assert parse(md)[0].status=="draft"
    values["linkedin"]=6
    assert client.post(url,json=dict(values=values)).status_code==422
