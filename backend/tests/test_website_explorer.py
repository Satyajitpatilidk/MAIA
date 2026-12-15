import pytest
from fastapi import HTTPException
from app.modules.competitors import explorer
from app.api.v1 import explorer as api
from app.db.revision13.models import SourceUrlApproval
from tests.test_competitor_discovery import _user

HOME = "https://northstar.example/"


@pytest.fixture
def site(client, db_session, monkeypatch, tmp_path):
    monkeypatch.setattr(explorer, "storage_root", lambda: tmp_path)
    _, headers = _user(db_session, "explorer")
    res = client.post("/api/v1/competitors", headers=headers, json={"name": "Northstar", "website": HOME})
    assert res.status_code == 201
    path = "/api/v1/competitors/" + res.json()["id"] + "/website-intelligence"
    calls = []

    def fetch(url, navigation, **kwargs):
        calls.append(url)
        if url.endswith("broken"):
            return "ACCESS_ISSUE", "SAFE_HTTP", None, "HTTP_403"
        navigation["html"] = ('<header><a href="/pricing#top">Pricing</a></header><a href="/pricing?utm_source=test">More</a>'
                              '<a href="/broken">Broken</a><a href="https://elsewhere.example">Bad</a><h1>Hello</h1>'
                              if url == HOME else '<a href="plans">Plans</a><a href="/">Back</a>')
        return "HEALTHY", "SAFE_HTTP", "Page", "Manufacturing software for factories."

    monkeypatch.setattr(explorer, "check_approved_website", fetch)
    return headers, path, calls


def test_recursive_approval_history_and_ownership(site, client, db_session):
    headers, path, calls = site

    def start(*urls, **options):
        return client.post(path+"/batches", headers=headers, json=dict(urls=urls, approve=True, **options))

    assert start(HOME, HOME+"pricing").status_code == 422
    assert start("https://other.example/").status_code == 422
    assert client.post(path+"/batches", headers=headers, json=dict(urls=[HOME])).status_code == 422
    assert not calls
    assert start(HOME).status_code == 202
    state = client.get(path, headers=headers).json()
    assert calls == [HOME], state
    assert len(state["pages"]) == 3
    v = state["pages"][0]["versions"][0]
    assert v["headings"] == ["Hello"]
    assert start(HOME).status_code == 409
    assert start(HOME+"pricing", HOME+"broken").status_code == 202
    state = client.get(path, headers=headers).json()
    assert state["pages"][-1]["depth"] == 2
    assert state["pages"][2]["error"] == "HTTP_403"
    assert len(state["history"]) == 3 and not state["active"]
    assert start(HOME, refresh=True).status_code == 202
    assert len(client.get(path, headers=headers).json()["pages"][0]["versions"]) == 2
    version = path+"/versions/"+v["id"]
    assert "software" in client.get(version, headers=headers).json()["content"]
    _, other = _user(db_session, "different")
    assert client.get(path, headers=other).status_code == 404
    assert client.get(version, headers=other).status_code == 404


def test_revocation_before_worker(site, client, db_session, monkeypatch):
    headers, path, calls = site
    args = []
    worker = api.run_batch
    monkeypatch.setattr(api, "run_batch", lambda *a: args.extend(a))
    assert client.post(path+"/batches", headers=headers, json=dict(approve=True, urls=[HOME])).status_code == 202
    approval = db_session.query(SourceUrlApproval).one()
    approval.status = "REVOKED"
    db_session.commit()
    worker(*args)
    assert not calls
    assert client.get(path, headers=headers).json()["pages"][0]["status"] == "Failed"


def test_profile_evidence_and_no_overwrite(site, client, monkeypatch):
    headers, path, _ = site
    client.post(path+"/batches", headers=headers, json=dict(approve=True, urls=[HOME]))
    monkeypatch.setattr(api, "gemini", lambda *_: [
        dict(url=HOME, field="mission", quote="Invented text"),
        dict(url=HOME, field="mission", quote="Manufacturing software")])
    result = client.post(path+"/research", headers=headers, json=dict(mode="analyze", urls=[HOME], goal="Describe")).json()
    assert len(result["items"]) == 1
    apply = path+"/apply/"+result["id"]+"/0"
    assert client.post(apply, headers=headers).status_code == 200
    assert client.post(apply, headers=headers).status_code == 409
    profile = client.get(path.rsplit("/",1)[0]+"/profile", headers=headers).json()
    assert profile["competitor"]["profile"]["mission"] == "Manufacturing software"
    assert profile["website_analysis"]["pages"] == [HOME]


def test_limits_and_recovery(tmp_path, monkeypatch):
    monkeypatch.setattr(explorer, "storage_root", lambda: tmp_path)
    with explorer.store("a", True) as (state, _):
        explorer.queue(state, [HOME], False)
        state["active"]["heartbeat"] = 0
    with explorer.store("a") as (state, _):
        assert not state["active"]
        assert state["pages"][HOME]["status"] == "Failed"
        state["pages"][HOME]["depth"] = 5
        with pytest.raises(HTTPException):
            explorer.queue(state,[HOME],False)
    for u in ["http://127.0.0.1/", "/login", "/checkout", "javascript:void(0)", "//evil.example", "/file.zip"]:
        assert not explorer.canonical(u, HOME)


def test_monitor_changes_and_revocation(site, client, db_session, monkeypatch):
    headers, path, calls = site
    client.post(path+"/batches", headers=headers, json=dict(approve=True, urls=[HOME]))
    assert client.post(path+"/schedule", headers=headers, json=dict(url=HOME, days=1)).status_code == 200
    clock = explorer.time.time()
    monkeypatch.setattr(explorer.time, "time", lambda: clock + 86401)
    monkeypatch.setattr(explorer, "check_approved_website", lambda *a, **kw: ("HEALTHY", "SAFE_HTTP", "New", "New pricing"))
    api.run_due()
    api.run_due()
    state = client.get(path, headers=headers).json()
    assert len(state["history"]) == 2
    assert state["history"][0]["changed"] and state["history"][0]["scheduled"]
    assert state["pages"][0]["versions"][0]["delta"]["added"] == ["New pricing"]
    db_session.query(SourceUrlApproval).one().status = "REVOKED"
    db_session.commit()
    monkeypatch.setattr(explorer.time, "time", lambda: clock + 172803)
    api.run_due()
    state = client.get(path, headers=headers).json()
    assert not state["pages"][0].get("monitor")
    assert state["history"][0]["status"] == "Failed"


def test_products_and_pricing(site, client, monkeypatch):
    headers, path, _ = site
    client.post(path+"/batches", headers=headers, json=dict(approve=True, urls=[HOME]))
    monkeypatch.setattr(api, "gemini", lambda *_: [
        dict(url=HOME, field="product", quote="Manufacturing software", name="Manufacturing"),
        dict(url=HOME, field="pricing", quote="software for factories")])
    report = client.post(path+"/research", headers=headers, json=dict(mode="analyze", urls=[HOME], goal="Pricing")).json()
    for i in range(2):
        url = path+"/apply/"+report["id"]+"/"+str(i)
        assert client.post(url, headers=headers).status_code == 200
        assert client.post(url, headers=headers).status_code == 409
    profile = client.get(path.rsplit("/",1)[0]+"/profile", headers=headers).json()
    assert profile["products_services"][0]["name"] == "Manufacturing"
    assert profile["website_quotes"]["pricing"][0]["source_url"] == HOME


def test_pdf_content():
    from app.modules.companies.sources import _read_pdf
    from pypdf import PdfWriter
    from pypdf.generic import NameObject, DictionaryObject, DecodedStreamObject
    from io import BytesIO

    assert explorer.canonical("brochure.pdf", HOME) == HOME+"brochure.pdf"
    assert _read_pdf(b"bad", "bad.pdf")[0] == "PARTIAL"
    pdf = PdfWriter()
    page = pdf.add_blank_page(width=400, height=400)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica")})
    page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 14 Tf 10 300 Td (Manufacturing) Tj ET")
    page[NameObject("/Contents")] = pdf._add_object(stream)
    data = BytesIO()
    pdf.write(data)
    assert "Manufacturing" in _read_pdf(data.getvalue(), "brochure.pdf")[3]


def test_company_explorer_review_and_comparison(site, client, db_session, monkeypatch):
    headers, rival, calls = site
    created = client.post("/api/v1/company-contexts", headers=headers,
        json=dict(name="Our Co", website=HOME, description="Private plan"))
    assert created.status_code == 201, created.text
    base = "/api/v1/company-contexts/"+created.json()["id"]
    path = base+"/website-intelligence"

    def send(route, **data):
        return client.post(route, headers=headers, json=data)

    assert send(path+"/batches", urls=[HOME]).status_code == 422
    assert send(path+"/batches", urls=[HOME], approve=True).status_code == 202
    state = client.get(path, headers=headers).json()
    assert calls == [HOME] and state["kind"] == "OWN_COMPANY", state
    assert client.get(rival, headers=headers).json()["pages"] == []
    assert state["approved"] == [HOME]
    assert client.get(base+"/sources", headers=headers).json()[0]["source_url"] == HOME
    _, other = _user(db_session, "unrelated")
    assert client.get(path, headers=other).status_code == 404
    tasks = []

    def respond(task, data):
        tasks.append(task)
        assert "Private plan" not in str(data)
        if "evidence" in data:
            return [dict(own="0", rival="0", insight="wrong", action="wrong"),
                    dict(own="0", rival=str(len(data["evidence"])-1), insight="Overlap", action="Test demo")]
        if "missing" in data:
            return [dict(url=HOME+"pricing", field="pricing", reason="Look for plans"),
                    dict(url=HOME+"invented", field="pricing", reason="wrong")]
        return [dict(url=HOME, field="mission", quote="Manufacturing software"),
                dict(url=HOME, field="product", quote="Manufacturing software", name="Manufacturing"),
                dict(url=HOME, field="unknown", quote="Manufacturing software"),
                dict(url=HOME, field="mission", quote="Invented quote")]
    monkeypatch.setattr(api, "gemini", respond)
    result = send(path+"/research", mode="analyze", urls=[HOME], goal="Positioning").json()
    assert result["prompts"] == ["P2", "P3"] and len(result["items"]) == 2
    assert "Internal business" in tasks[-1]
    assert not client.get(path, headers=headers).json()["coverage"]["percent"]
    apply = path+"/apply/"+result["id"]
    assert send(path+"/review/"+result["id"]+"/0/rejected").status_code == 200
    assert send(apply+"/0").status_code == 409
    assert send(path+"/review/"+result["id"]+"/0/pending").status_code == 200
    for suffix in ["/0", "/1"]:
        assert send(apply+suffix).status_code == 200
        assert send(apply+suffix).status_code == 409
    assert client.get(base, headers=headers).json()["profile"]["mission"] == "Manufacturing software"
    assert client.get(base+"/offerings", headers=headers).json()[0]["name"] == "Manufacturing"
    assert client.get(path, headers=headers).json()["coverage"]["percent"] == 15
    gaps = send(path+"/research", mode="gaps", urls=[HOME+"pricing"], goal="Pricing").json()
    assert len(gaps["items"]) == 1 and calls == [HOME]
    comparison = dict(competitor_ids=[rival.split("/")[4]], goal="Compare")
    assert send(path+"/compare", **comparison).status_code == 422
    assert send(rival+"/batches", urls=[HOME], approve=True).status_code == 202
    report = send(rival+"/research", mode="analyze", urls=[HOME], goal="Review").json()
    assert report["prompts"] == ["P2", "P4"] and "Independent competitor" in tasks[-1]
    assert send(rival+"/review/"+report["id"]+"/0/accepted").status_code == 200
    compared = send(path+"/compare", **comparison).json()
    assert len(compared["items"]) == 1 and compared["items"][0]["action"] == "Test demo"
    assert calls == [HOME, HOME]
    monkeypatch.setattr(explorer, "check_approved_website", lambda *_a, **_kw:
                        ("HEALTHY", "SAFE_HTTP", "Changed", "Brand new pricing page."))
    assert send(path+"/batches", urls=[HOME], approve=True, refresh=True).status_code == 202
    assert client.get(path, headers=headers).json()["coverage"]["percent"] == 0
    monkeypatch.setattr(api, "gemini", lambda *_: [
        dict(url=HOME, direction="removed", quote="Brand new pricing", insight="wrong"),
        dict(url=HOME, direction="added", quote="Brand new pricing", insight="Check prices")])
    changes = send(path+"/research", mode="changes", urls=[HOME], goal="Updates").json()
    assert len(changes["items"]) == 1 and changes["prompts"] == ["P7"]


@pytest.mark.parametrize("wrapped", [False, True])
def test_gemini_response_shapes(monkeypatch, wrapped):
    import json
    from types import SimpleNamespace

    rows = [{"url": HOME, "reason": "Company information"}]
    payload = json.dumps({"items": rows} if wrapped else rows)
    response = SimpleNamespace(raise_for_status=lambda: None,
        json=lambda: {"candidates": [{"content": {"parts": [{"text": payload}]}}]})
    monkeypatch.setattr(explorer, "DiscoverySettings", lambda: SimpleNamespace(
        GEMINI_API_KEY=SimpleNamespace(get_secret_value=lambda: "test"), DEFAULT_LLM_MODEL="gemini-test"))
    monkeypatch.setattr(explorer.httpx, "post", lambda *args, **kwargs: response)
    assert explorer.gemini("rank", {}) == rows


def simulated_review(prompt, data, *, schema):
    rows = []
    for key, draft in data["drafts"].items():
        checks = []
        for line_id, line in draft["sentences"].items():
            proof = next((k for k,v in data["sources"].items() if line["text"] in v["text"]), "")
            checks.append(dict(id=line_id, status="VERIFIED" if proof else "OPINION", source_id=proof,
                               quote=line["text"] if proof else "", reason="Test review", replacement=""))
        rows.append(dict(id=key, checks=checks))
    return rows


def test_post_recommendations_isolated_selected_inputs_and_history(site, client, db_session, monkeypatch):
    monkeypatch.setattr(api.evidence.linkedin_store, "temporary", lambda: False)
    headers, unrelated, calls = site
    company = client.post("/api/v1/company-contexts", headers=headers, json={
        "name": "Our Co", "industry": "Manufacturing", "description": "Private plan", "website": HOME}).json()
    url = "/api/v1/company-contexts/"+company["id"]+"/website-intelligence"
    path = url+"/posts"
    assert client.get(unrelated+"/posts", headers=headers).status_code == 404
    _, other = _user(db_session, "separate_workspace")
    assert client.get(path, headers=other).status_code == 404
    rival = client.post("/api/v1/competitors", headers=headers, json={
        "company_context_id": company["id"], "name":"Industry tools", "website":"https://industry.example/"}).json()
    for route, link in ((url, HOME), (unrelated, HOME), ("/api/v1/competitors/"+rival["id"]+
            "/website-intelligence", "https://industry.example/")):
        assert client.post(route+"/batches", headers=headers, json=dict(approve=True, urls=[link])).status_code == 202
    from types import SimpleNamespace
    from uuid import UUID
    from app.db.revision13.models import Competitor, CompetitorLinkedInAnalysis
    owner = db_session.get(Competitor, UUID(rival["id"])).owner_user_id
    for status in ("COMPLETED", "FAILED"):
        db_session.add(CompetitorLinkedInAnalysis(owner_user_id=owner, competitor_id=UUID(rival["id"]),
            status=status, model_provider="gemini", model_name="test", prompt="private prompt",
            images=[{"storage_key":"hidden.png"}], result="Review "+status))
    db_session.commit()
    with monkeypatch.context() as patch:
        patch.setattr(api.evidence.linkedin_store, "inspect", lambda _: SimpleNamespace(has_table=lambda table: False))
        fallback = client.get(path, headers=headers).json()
        assert fallback["notes"] and fallback["sources"]
    preview = client.get(path, headers=headers).json()
    assert "Review COMPLETED" in str(preview) and "Review FAILED" not in str(preview)
    assert "private prompt" not in str(preview) and "hidden.png" not in str(preview)
    sources = preview["sources"]
    assert not preview["runs"]
    assert all("Northstar" not in s["label"] for s in sources.values())
    industry = next(i for i,s in sources.items() if s["text"]=="Manufacturing")
    assert sources[industry]["private"]
    competitor = next(i for i,s in sources.items() if s["group"]=="Competitor pages")
    sent = []

    def generate(prompt, data, *, schema):
        fields = schema["properties"]["items"]["items"]["properties"]
        assert fields["source_ids"]["items"]["enum"] == ["S1", "S2"]
        sent.append(data)
        assert "Private plan" not in str(data)
        idea = {k:k for k in ("title","format","audience","hook","caption","visual","cta","rationale","metric")}
        return [dict(idea, source_ids=["invented"]),dict(idea, source_ids=["S2"]),
                dict(idea, source_ids=["S1","S2"]),dict(idea, source_ids=["S1"])]

    monkeypatch.setattr(api.claim_review, "gemini", simulated_review)
    monkeypatch.setattr(api, "gemini", generate)
    def create(ids):
        return client.post(path, headers=headers, json=dict(platform="LinkedIn",goal="Educate",source_ids=ids))
    assert create(["bad"]).status_code == 409
    assert create([competitor]).status_code == 422
    assert not sent
    result = create([industry,competitor])
    assert result.status_code == 200, result.text
    assert len(sent) == 1 and len(result.json()["items"]) == 1
    assert result.json()["items"][0]["source_ids"] == [industry,competitor]
    assert client.get(path, headers=headers).json()["runs"] == [result.json()]
    body = dict(platform="LinkedIn", goal="Educate", source_ids=[industry,competitor], request_id=result.json()["id"])
    assert client.post(path, headers=headers, json=body).json() == result.json()
    assert client.post(path, headers=headers, json=dict(body, goal="Other")).status_code == 409
    assert len(sent) == 1
    assert create([industry,competitor]).status_code == 422
    assert len(client.get(path, headers=headers).json()["runs"]) == 1
    assert result.json()["items"][0]["quality"]["score"] == 100
    feedback = path + "/" + result.json()["id"] + "/items/0/feedback"
    assert client.post(feedback, headers=other, json={"verdict":"revise"}).status_code == 404
    assert client.post(feedback, headers=headers, json={"verdict":"revise"}).status_code == 200
    assert client.get(path, headers=headers).json()["runs"][0]["items"][0]["feedback"] == "revise"
    copy = path + "/" + result.json()["id"] + "/items/0/copy"
    assert client.post(copy, headers=other).status_code == 404
    assert client.post(copy, headers=headers).status_code == 422
    assert client.post(copy, headers=headers, json={"approve":True}).json()["approved_at"]
    assert client.post(copy, headers=headers).json()["text"] == "hook\n\ncaption\n\ncta"
    assert not client.get(url, headers=headers).json()["reports"]
    db_session.query(SourceUrlApproval).filter_by(competitor_id=UUID(rival["id"])).one().status = "REVOKED"
    db_session.commit()
    assert competitor not in client.get(path, headers=headers).json()["sources"]
    assert client.post(copy, headers=headers).status_code == 409
    assert len(calls)==3


def test_public_post_guardrails():
    from app.modules.companies.post_recommendations import validate_posts
    sources = {"S1": {"own": True, "text": "We provide inventory software."}}
    idea = dict(title="Reconciliation", format="Checklist", audience="Operations", hook="Where is your stock?",
                caption="Count the items first.", visual="Show the checklist", cta="Share a tip.",
                metric="Comments", rationale="A simple lesson", source_ids=["S1"])
    rows = [dict(idea, cta="Click the link in our bio."),
            dict(idea, caption="We have found that errors are common."),
            dict(idea, caption="We\u2019ve found this problem."),
            dict(idea, caption="We often see this happen."),
            dict(idea, caption="We saved 50% of the cost."),
            idea, dict(idea, caption="Count   the items first.")]
    assert validate_posts(rows, sources) == [idea]


def test_post_growth_and_permissions(site, client, db_session):
    from app.db.revision13.models import CompanyContext
    import uuid
    headers, _, _ = site
    base = "/api/v1/company-contexts"
    company = client.post(base, headers=headers, json={"name":"Our Company"}).json()
    context = db_session.get(CompanyContext, uuid.UUID(company["id"]))
    context.profile = {"growth":{"brand_voice":"Practical and calm", "customer_problems":["Stock differences"],
        "current_results":{"confidential":"Private metrics"}, "proof":[
            {"title":"Private client","permission_granted":False},
            {"title":"Approved testimonial","permission_granted":True}]}}
    db_session.commit()
    response = client.get(base+"/"+company["id"]+"/website-intelligence/posts", headers=headers)
    assert "Practical and calm" in response.text and "Stock differences" in response.text
    assert "Approved testimonial" in response.text
    assert "Private client" not in response.text and "Private metrics" not in response.text
    assert all(s["private"] for s in response.json()["sources"].values())


def test_monitor_retries_temporary_failure_before_weekly_deadline(site, client, monkeypatch):
    headers, path, calls = site
    client.post(path+"/batches", headers=headers, json=dict(approve=True, urls=[HOME]))
    client.post(path+"/schedule", headers=headers, json=dict(url=HOME, days=7))
    now = explorer.time.time() + 7*86400 + 1
    monkeypatch.setattr(explorer.time, "time", lambda: now)
    replies = iter([("UNAVAILABLE", "SAFE_HTTP", None, "PROVIDER_REQUEST_FAILED"),
                    ("HEALTHY", "SAFE_HTTP", "New", "New content")])
    monkeypatch.setattr(explorer, "check_approved_website", lambda *a, **kw: next(replies))
    api.run_due()
    def monitor():
        return client.get(path,headers=headers).json()["pages"][0]["monitor"]
    assert now < monitor()["next"] <= now + 900
    now = monitor()["next"] + 1
    api.run_due()
    assert monitor()["next"] == now + 7*86400
    assert monitor()["last_success"] == now

@pytest.mark.parametrize("claim", [
    "Acme increased productivity by 20%.", "Acme received a 20% discount in 2025.",
    "OtherCo received a 20% discount in 2026.", "Acme uses our ERP.",
    "Acme received a discount.", "Our platform supports accounting.",
])
def test_posts_reject_mismatched_claims(claim):
    from app.modules.companies.post_recommendations import copy_warning
    cited = [{"own": True, "group": "Approved proof", "label": "Example",
              "text": "Example Acme received a 20% discount in 2026."},
             {"own": False, "group": "Competitor pages", "text": claim}]
    assert copy_warning(dict(hook="Check this.", caption=claim, cta="Discuss."), cited)


def test_posts_proof_revoked_after_generation(site, client, db_session, monkeypatch):
    from app.db.revision13.models import CompanyContext
    from uuid import UUID
    headers, _, _ = site
    base = "/api/v1/company-contexts"
    company = client.post(base, headers=headers, json={"name":"Our Company"}).json()
    path = base+"/"+company["id"]+"/website-intelligence/posts"
    context = db_session.get(CompanyContext, UUID(company["id"]))
    claim = "Acme reduced errors by 20% in 2026."
    proof = dict(title="Case study", detail=claim, permission_granted=True)
    context.profile = {"growth":{"proof":[proof]}}
    context.description = claim
    db_session.commit()
    sources = client.get(path, headers=headers).json()["sources"]
    permitted = next(k for k,v in sources.items() if v["group"] == "Approved proof")
    ordinary = next(k for k,v in sources.items() if v["text"] == claim)
    def generate(*args, **kwargs):
        return [dict({k:k for k in api.posts.FIELDS}, caption=claim, source_ids=["S1"])]
    monkeypatch.setattr(api.claim_review, "gemini", simulated_review)
    monkeypatch.setattr(api, "gemini", generate)
    def create(key):
        return client.post(path, headers=headers, json=dict(platform="LinkedIn",goal="Educate",source_ids=[key]))
    assert create(ordinary).status_code == 422
    result = create(permitted)
    assert result.status_code == 200, result.text
    assert result.json()["items"][0]["matches"] == [dict(field="caption", text=claim, source_id=permitted)]
    copy = path+"/"+result.json()["id"]+"/items/0/copy"
    assert claim in client.post(copy, headers=headers, json={"approve":True}).json()["text"]
    def revoke_during_generation(*args, **kwargs):
        context.profile = {"growth":{"proof":[dict(proof, permission_granted=False)]}}
        db_session.commit()
        return generate()

    monkeypatch.setattr(api, "gemini", revoke_during_generation)
    assert create(permitted).status_code == 409
    assert len(client.get(path, headers=headers).json()["runs"]) == 1
    assert client.post(copy, headers=headers).status_code == 409
    assert create(permitted).status_code == 409
    assert "withdrawn" in client.get(path, headers=headers).json()["runs"][0]["items"][0]["warning"]

def test_deeper_company_evidence_is_opt_in(site, client, monkeypatch):
    headers, _, _ = site
    company = client.post("/api/v1/company-contexts", headers=headers, json={
        "name":"Factory","website":HOME}).json()
    url = "/api/v1/company-contexts/"+company["id"]+"/website-intelligence"
    text = "Some introduction. " * 100 + "Reconcile inventory using lot identifiers."
    monkeypatch.setattr(explorer, "check_approved_website", lambda *a,**kw: ("HEALTHY","SAFE_HTTP","Stock",text))
    assert client.post(url+"/batches", headers=headers, json=dict(approve=True, urls=[HOME])).status_code == 202
    sources = client.get(url+"/posts", headers=headers).json()["sources"]
    match = next(s for s in sources.values() if "lot identifiers" in s["text"])
    assert match["group"] == "Deeper company passages" and match["private"] and match["own"]


def test_directory_brand_and_duplicate_check():
    from app.modules.competitors.discovery_provider import directory_name
    assert directory_name("Kinetic ERP | Production Management | Epicor", "www.epicor.com") == "Epicor"
    assert directory_name("Product Brochure", "factory.example") == "factory.example"
    assert directory_name("Blue River", "br.example") == "Blue River"
    a = dict(hook="How accurate is inventory?",caption="Check stock balances before the shift ends.")
    b = dict(hook="A different title",caption="Check stock balances before your shift ends!")
    assert api.posts.similarity(a,b) >= .78


def test_one_broken_schedule_does_not_block_another(site, monkeypatch):
    calls = []
    for key in ["bad","good"]:
        with explorer.store(key, True) as (state, _):
            state["pages"] = {"page":{"monitor":{"next":1}}}
    def process(key):
        calls.append(key)
        if key == "bad":
            raise ValueError("isolated scheduling failure")
    monkeypatch.setattr(api,"run_due_for_workspace",process)
    api.run_due()
    assert sorted(calls) == ["bad","good"]


def test_research_reuses_only_current_approved_version(site, client, db_session, monkeypatch):
    from types import SimpleNamespace
    from app.modules.research import agents, tools
    from uuid import UUID
    headers, path, calls = site
    assert client.post(path+"/batches", headers=headers, json=dict(approve=True, urls=[HOME])).status_code == 202
    approval = db_session.query(SourceUrlApproval).one()
    scope = SimpleNamespace(owner_user_id=approval.owner_user_id,competitor_ids=[approval.competitor_id])
    def lookup(name, arguments, scope):
        return tools._list_approved_competitor_urls({"competitor_id": UUID(arguments["competitor_id"])}, scope)
    ctx = SimpleNamespace(scope=scope, tools=SimpleNamespace(execute=lookup),
                          task=SimpleNamespace(permitted_sources=["competitor:"+str(approval.competitor_id)]))
    monkeypatch.setattr(agents,"check_approved_website",lambda url: pytest.fail("unexpected new fetch"))
    result = agents._crawler(ctx,None)
    assert result.findings[0].evidence[0]["explorer_version"] and len(calls) == 1
    item = lookup("", {"competitor_id":str(approval.competitor_id)},scope)["data"]["urls"][0]
    assert not agents.fresh_page(item["workspace"], item["url"], item["approved_at"],max_age=0)
    assert not agents.fresh_page(item["workspace"], item["url"], item["approved_at"]+999)
    approval.status = "REVOKED"
    db_session.commit()
    assert not agents._crawler(ctx,None).findings
