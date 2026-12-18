"""API coverage for private competitor LinkedIn screenshot analysis."""
import base64
import uuid
from pathlib import Path

from app.core.security import hash_password
from tests.identity_session import create_access_token
from app.db.revision13.base import utc_now
from app.db.revision13.models import CompetitorLinkedInAnalysis, UserAccount
from app.modules.competitors.linkedin_analysis import configured_gemini_model, decode_image


def _user(db, login: str):
    user = UserAccount(
        id=uuid.uuid4(), username=login, user_role="USER", login_id=login,
        password_hash=hash_password("linkedin-analysis-test-password"), is_active=1,
        datecreated=utc_now(), datetimepc=utc_now(),
    )
    db.add(user)
    db.commit()
    return user, {"Authorization": f"Bearer {create_access_token(user.id, user.password_hash)}"}


def _competitor(client, headers):
    response = client.post(
        "/api/v1/competitors",
        headers=headers,
        json={"name": "Northstar Analytics", "website": "northstar.example"},
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_linkedin_automatically_uses_configured_gemini_model(monkeypatch):
    class FakeSecret:
        def __init__(self, value):
            self.value = value

        def get_secret_value(self):
            return self.value

    class FakeSettings:
        GEMINI_API_KEY = FakeSecret("configured-test-key")
        LLM_PROVIDER_API_KEY = FakeSecret("")
        OPENAI_API_KEY = FakeSecret("")
        ANTHROPIC_API_KEY = FakeSecret("")
        DEFAULT_LLM_MODEL = "Gemini 3.1 Flash Lite"
        LLM_MODEL = ""
        DEFAULT_LLM_PROVIDER = "Gemini 3.1 Flash Lite"
        LLM_PROVIDER = ""

    monkeypatch.setattr("app.modules.competitors.linkedin_analysis.DiscoverySettings", FakeSettings)

    assert configured_gemini_model() == "gemini-3.1-flash-lite"


def test_linkedin_analysis_is_queued_owner_private_and_history_is_saved(client, db_session, monkeypatch, tmp_path):
    monkeypatch.setattr("app.modules.competitors.linkedin_store.temporary", lambda: False)
    owner, owner_headers = _user(db_session, "linkedin-analysis-owner")
    _, other_headers = _user(db_session, "linkedin-analysis-other")
    competitor_id = _competitor(client, owner_headers)
    queued = []
    model = "gemini-3.1-flash-lite"
    monkeypatch.setattr("app.api.v1.linkedin.configured_gemini_model", lambda: model)
    monkeypatch.setattr(
        "app.api.v1.linkedin.save_analysis_images",
        lambda **kwargs: [{
            "storage_key": f"linkedin-analysis/{owner.id}/sample/0.png",
            "filename": "post.png",
            "content_type": "image/png",
            "size": 12,
        }],
    )
    monkeypatch.setattr("app.api.v1.linkedin.run_analysis_background", lambda analysis_id: queued.append(analysis_id))

    created = client.post(
        f"/api/v1/competitors/{competitor_id}/linkedin-analysis",
        headers=owner_headers,
        json={
            "prompt": "Analyze this visible post and identify its intended audience.",
            "images": [{"filename": "post.png", "content_type": "image/png", "data_base64": "aGVsbG8="}],
        },
    )
    assert created.status_code == 201, created.text
    result = created.json()
    assert result["status"] == "QUEUED"
    assert result["prompt"].startswith("Analyze this visible post")
    assert result["images"][0]["filename"] == "post.png"
    assert queued == [uuid.UUID(result["id"])]
    assert db_session.query(CompetitorLinkedInAnalysis).count() == 1

    history = client.get(f"/api/v1/competitors/{competitor_id}/linkedin-analysis", headers=owner_headers)
    assert history.status_code == 200
    assert history.json()[0]["id"] == result["id"]
    assert client.get(f"/api/v1/competitors/{competitor_id}/linkedin-analysis", headers=other_headers).status_code == 404
    assert client.get(f"/api/v1/competitors/linkedin-analyses/{result['id']}", headers=other_headers).status_code == 404


def test_linkedin_analysis_refuses_unconfigured_model_and_bad_image(client, db_session, monkeypatch):
    _, headers = _user(db_session, "linkedin-analysis-unconfigured")
    competitor_id = _competitor(client, headers)
    monkeypatch.setattr("app.api.v1.linkedin.configured_gemini_model", lambda: None)
    request = {
        "prompt": "Analyze this post and summarize the message shown.",
        "images": [{"filename": "post.png", "content_type": "image/png", "data_base64": "aGVsbG8="}],
    }
    response = client.post(f"/api/v1/competitors/{competitor_id}/linkedin-analysis", headers=headers, json=request)
    assert response.status_code == 409

    try:
        decode_image("image/png", base64.b64encode(b"not an image").decode())
    except ValueError as exc:
        assert "does not match" in str(exc)
    else:
        raise AssertionError("Invalid image signatures must be rejected")


def test_missing_storage_stops_before_image_writes(client, db_session, monkeypatch):
    from app.api.v1 import linkedin
    from types import SimpleNamespace
    _, headers = _user(db_session, "no-storage")
    competitor = _competitor(client, headers)
    path = f"/api/v1/competitors/{competitor}/linkedin-analysis"
    monkeypatch.setattr(linkedin.linkedin_store, "temporary", lambda: False)
    monkeypatch.setattr(linkedin.linkedin_store, "inspect", lambda _: SimpleNamespace(has_table=lambda _: False), raising=False)
    monkeypatch.setattr(linkedin, "configured_gemini_model", lambda: "gemini-test")
    def unexpected(**kwargs):
        raise AssertionError("The request should stop before saving screenshots")
    monkeypatch.setattr(linkedin, "save_analysis_images", unexpected)
    result = client.get(path, headers=headers)
    assert result.status_code == 503 and "storage" in result.json()["detail"]
    result = client.post(path, headers=headers, json={"prompt":"Review this competitor post.",
        "images":[{"filename":"test.png","content_type":"image/png","data_base64":"AAAA"}]})
    assert result.status_code == 503

def test_temporary_history_survives_restart_is_private_and_expires(client, db_session, monkeypatch, tmp_path):
    from datetime import timedelta
    from app.modules.competitors import linkedin_store as local
    from app.modules.competitors import linkedin_analysis as analysis
    from app.modules.files import storage
    monkeypatch.setattr(storage, "storage_root", lambda: tmp_path)
    monkeypatch.setattr(local, "temporary", lambda: True)
    monkeypatch.setattr(analysis, "analyze_screenshots", lambda *args: "Synthetic social insight")
    monkeypatch.setattr("app.api.v1.linkedin.configured_gemini_model", lambda: "gemini-test")
    _, headers = _user(db_session, "temporary-owner")
    _, other = _user(db_session, "temporary-other")
    company = client.post("/api/v1/company-contexts", headers=headers,json={"name":"Test company"}).json()
    rival = client.post("/api/v1/competitors", headers=headers,
        json={"company_context_id":company["id"],"name":"Example","website":"example.com"}).json()
    path = f"/api/v1/competitors/{rival['id']}/linkedin-analysis"
    assert client.get(path+"?include_storage=true",headers=headers).json() == {"items":[],"retention_days":7}
    data = b"\x89PNG\r\n\x1a\nexample"
    img = dict(filename="post.png",content_type="image/png",data_base64=base64.b64encode(data).decode())
    response = client.post(path, headers=headers, json={"prompt":"Analyze these two screenshots together.", "images":[img,img]})
    assert response.status_code == 201, response.text
    link = "/api/v1/competitors/linkedin-analyses/"+response.json()["id"]
    local._engine.cache_clear()
    assert client.get(link, headers=headers).json()["status"] == "COMPLETED"
    assert client.get(link+"/images/1", headers=headers).content == data
    assert client.get(link+"/images/0", headers=other).status_code == 404
    assert client.get(link, headers=other).status_code == 404
    assert db_session.query(CompetitorLinkedInAnalysis).count() == 0
    brief = "/api/v1/company-contexts/"+company["id"]+"/website-intelligence/posts"
    assert "Synthetic social insight" in client.get(brief,headers=headers).text
    future = utc_now()+timedelta(days=8)
    monkeypatch.setattr(local, "utc_now", lambda: future)
    assert client.get(link, headers=headers).status_code == 404
    assert client.get(link+"/images/0", headers=headers).status_code == 404
    assert "Synthetic social insight" not in client.get(brief,headers=headers).text
    local.cleanup()
    assert not list(tmp_path.rglob("*.png"))
    with local.local_session() as history:
        assert history.query(CompetitorLinkedInAnalysis).count() == 0


def test_company_profile_links_and_manual_override(client, db_session):
    from app.modules.competitors.linkedin_profiles import normalize
    _, headers = _user(db_session, "profile-owner")
    _, other = _user(db_session, "profile-other")
    for invalid in ["https://linkedin.com.evil.example/company/sage/", "https://user@linkedin.com/company/sage/",
                    "https://linkedin.com/in/person", "javascript:bad", "https://www.linkedin.com/company/a/../b"]:
        assert normalize(invalid) is None
    for host, slug in [("www.winsoftsc.com","winsoft-software-consultancy"), ("digital.syspro.com","syspro"),
                       ("www.sage.com","sage-software"), ("www.epicor.com","epicor")]:
        created=client.post("/api/v1/competitors", headers=headers, json={"name":host, "website":"https://"+host+"/products/"})
        path="/api/v1/competitors/"+created.json()["id"]
        link=client.get(path+"/profile",headers=headers).json()["social_media"]["linkedin_company"]
        assert link=={"url":"https://www.linkedin.com/company/"+slug+"/","source":"domain"}
    update={"profile":{"linkedin_company_url":"https://in.linkedin.com/company/new-brand/posts/?trk=source"}}
    assert client.patch(path,headers=other,json=update).status_code in (403,404)
    assert client.patch(path,headers=headers,json=update).status_code==200
    assert client.get(path+"/profile",headers=headers).json()["social_media"]["linkedin_company"]=={
        "url":"https://www.linkedin.com/company/new-brand/","source":"saved"}
    assert client.patch(path,headers=headers,json={"profile":{"linkedin_company_url":"https://fake.com/company/a/"}}).status_code==422


def test_linkedin_from_authorized_website_only(client, db_session, monkeypatch, tmp_path):
    from app.modules.competitors import explorer
    from app.db.revision13.models import SourceUrlApproval
    monkeypatch.setattr(explorer, "storage_root", lambda:tmp_path)
    _,headers=_user(db_session,"link-owner")
    path="/api/v1/competitors/"+_competitor(client, headers)
    def read(url,navigation,**kwargs):
        navigation["html"]='<footer><a href="https://linkedin.com/company/northstar/?trk=1">Follow</a></footer>'
        return "HEALTHY","SAFE_HTTP","Home","Product overview"
    monkeypatch.setattr(explorer,"check_approved_website",read)
    def link():
        return client.get(path+"/profile",headers=headers).json()["social_media"]["linkedin_company"]
    assert link() is None
    assert client.post(path+"/website-intelligence/batches",headers=headers,
        json=dict(approve=True,urls=["https://northstar.example/"])).status_code==202
    assert link()=={"url":"https://www.linkedin.com/company/northstar/","source":"website"}
    db_session.query(SourceUrlApproval).one().status="REVOKED"
    db_session.commit()
    assert link() is None
