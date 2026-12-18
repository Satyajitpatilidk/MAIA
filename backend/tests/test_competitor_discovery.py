"""Phase 3B: Competitor Discovery, Mock Provider, Approval Lifecycle, Duplicate Protection, Crawl URL Approval, and Cross-User Isolation tests."""
import hashlib
import uuid

from app.core.security import hash_password
from tests.identity_session import create_access_token
from app.db.revision13.base import utc_now
from app.db.revision13.models import (
    CompanyContext,
    CompanyOffering,
    CompanyWebsiteSource,
    Competitor,
    DiscoverySession,
    UserAccount,
)


def _user(db, login: str, role: str = "USER"):
    user = UserAccount(
        id=uuid.uuid4(),
        username=login,
        user_role=role,
        login_id=login,
        password_hash=hash_password("discovery-test-password"),
        is_active=1,
        datecreated=utc_now(),
        datetimepc=utc_now(),
    )
    db.add(user)
    db.commit()
    return user, {"Authorization": f"Bearer {create_access_token(user.id, user.password_hash)}"}


def test_discovery_provider_status_exposes_no_secrets(client, db_session, monkeypatch):
    _, headers = _user(db_session, "disc-status-user")
    monkeypatch.setenv("EXA_API_KEY", "")
    monkeypatch.setenv("FIRECRAWL_API_KEY", "")
    resp = client.get("/api/v1/competitor-discovery/providers/status", headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["active_discovery_mode"] == "MOCK"
    assert body["is_simulated_default"] is True
    assert body["providers"]["exa"]["configured"] is False
    assert body["providers"]["firecrawl"]["configured"] is False
    assert "api_key" not in str(body).lower()
    assert len(body["research_focus_options"]) == 10

    monkeypatch.setenv("EXA_API_KEY", "configured-test-value")
    monkeypatch.setenv("DEFAULT_LLM_PROVIDER", "example-provider")
    monkeypatch.setenv("LLM_PROVIDER_API_KEY", "configured-test-value")
    configured = client.get("/api/v1/competitor-discovery/providers/status", headers=headers).json()
    assert configured["active_discovery_mode"] == "MOCK"
    assert configured["providers"]["exa"] == {"configured": True, "status": "CONFIGURED"}
    assert "configured-test-value" not in str(configured)


def test_discovery_ranks_all_selected_tiers_before_applying_session_limit(client, db_session):
    _, headers = _user(db_session, "disc-all-tier-ranking")
    tiers = ["LOCAL", "CITY", "STATE", "NATIONAL", "GLOBAL"]
    response = client.post(
        "/api/v1/competitor-discovery-sessions",
        headers=headers,
        json={
            "seed_company_name": "Example Company",
            "geography": {"city": "Pune", "state": "Maharashtra", "country": "India"},
            "geographic_tiers": tiers,
            "result_limit": 1,
            "run_immediately": True,
        },
    )
    assert response.status_code == 201, response.text
    session = response.json()
    assert session["status"] == "COMPLETED"
    assert {run["tier"] for run in session["tier_runs"] if run["status"] == "COMPLETED"} == set(tiers)
    assert [candidate["geographic_tier"] for candidate in session["candidates"]] == ["NATIONAL"]


def test_independent_discovery_session_mock_execution_and_approval_lifecycle(client, db_session):
    owner, owner_headers = _user(db_session, "disc-owner")
    other, other_headers = _user(db_session, "disc-other")

    # Entry B: Independent company discovery without creating a permanent Company Context
    create_resp = client.post(
        "/api/v1/competitor-discovery-sessions",
        headers=owner_headers,
        json={
            "seed_company_name": "Solstice Coffee",
            "seed_website": "solsticecoffee.example",
            "industry": "Specialty Coffee",
            "geography": {"city": "Pune", "state": "Maharashtra", "country": "India"},
            "geographic_tiers": ["LOCAL", "CITY"],
            "permitted_sources": {
                "categories": ["websites"],
                "approved_urls": ["solsticecoffee.example/menu"],
            },
            "selected_research_focus": ["Company overview", "Market positioning"],
            "run_immediately": False,
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    session_data = create_resp.json()
    session_id = session_data["id"]
    assert session_data["company_context_id"] is None
    assert session_data["status"] == "CONFIGURED"
    saved_session = db_session.get(DiscoverySession, uuid.UUID(session_id))
    assert saved_session.seed_website == "https://solsticecoffee.example"
    assert saved_session.permitted_sources["approved_urls"] == [
        "https://solsticecoffee.example",
        "https://solsticecoffee.example/menu",
    ]
    assert db_session.query(CompanyContext).filter(CompanyContext.owner_user_id == owner.id).count() == 0

    # Run discovery via deterministic mock provider
    run_resp = client.post(
        f"/api/v1/competitor-discovery-sessions/{session_id}/run",
        headers=owner_headers,
        json={"tiers": ["LOCAL", "CITY"], "is_retry": False},
    )
    assert run_resp.status_code == 200, run_resp.text
    ran = run_resp.json()
    assert ran["status"] == "COMPLETED"
    assert ran["provider_mode"] == "MOCK"
    assert ran["is_simulated"] is True
    assert ran["started_at"] is not None
    assert ran["completed_at"] is not None
    assert len(ran["tier_runs"]) == 2
    assert ran["candidate_counts"]["total"] == 4
    assert ran["candidate_counts"]["pending"] == 4

    # Candidates do NOT appear in Competitor Directory before approval
    assert client.get("/api/v1/competitors/directory", headers=owner_headers).json()["total"] == 0

    # AI-suggested focus areas require explicit user approval
    suggestions = ran["suggested_research_focus"]
    assert len(suggestions) >= 1
    assert all(item["status"] == "PENDING" for item in suggestions)
    focus_resp = client.post(
        f"/api/v1/competitor-discovery-sessions/{session_id}/focus-decision",
        headers=owner_headers,
        json={"area": suggestions[0]["area"], "decision": "APPROVED"},
    )
    assert focus_resp.status_code == 200
    assert suggestions[0]["area"] in focus_resp.json()["selected_research_focus"]

    # Cross-user isolation: another user cannot read session, candidate, or approve into their directory
    first_cand = ran["candidates"][0]
    second_cand = ran["candidates"][1]
    third_cand = ran["candidates"][2]
    fourth_cand = ran["candidates"][3]

    assert client.get(f"/api/v1/competitor-discovery-sessions/{session_id}", headers=other_headers).status_code == 404
    assert client.get(f"/api/v1/discovery-candidates/{first_cand['id']}", headers=other_headers).status_code == 404
    assert (
        client.post(
            f"/api/v1/discovery-candidates/{first_cand['id']}/decision",
            headers=other_headers,
            json={"decision": "APPROVED"},
        ).status_code
        == 404
    )

    # Candidate evidence check (must show simulated mock source, never fake live citation)
    ev_resp = client.get(f"/api/v1/discovery-candidates/{first_cand['id']}/evidence", headers=owner_headers)
    assert ev_resp.status_code == 200
    assert ev_resp.json()[0]["provider_mode"] == "MOCK"
    assert ev_resp.json()[0]["source_url"] is None

    # Individual approval moves candidate into Competitor Directory, WITHOUT auto-approving crawl URL
    approve_resp = client.post(
        f"/api/v1/discovery-candidates/{first_cand['id']}/decision",
        headers=owner_headers,
        json={"decision": "APPROVED", "note": "Strong direct local competitor"},
    )
    assert approve_resp.status_code == 200, approve_resp.text
    approved_payload = approve_resp.json()
    assert approved_payload["crawl_url_auto_approved"] is False
    comp_id = approved_payload["competitor"]["id"]
    assert approved_payload["competitor"]["approval_status"] == "APPROVED"
    assert approved_payload["competitor"]["is_simulated"] is True
    assert approved_payload["competitor"]["website"] == first_cand["website"]
    assert approved_payload["competitor"]["industry"] == first_cand["industry"]
    assert approved_payload["competitor"]["location"] == first_cand["location"]
    assert approved_payload["competitor"]["product_service_overlap"] == first_cand["product_service_overlap"]
    assert approved_payload["competitor"]["products_services"] == []

    # Crawl URL approvals remain empty until explicitly approved by user
    assert client.get(f"/api/v1/source-url-approvals?competitor_id={comp_id}", headers=owner_headers).json() == []
    url_approve = client.post(
        "/api/v1/source-url-approvals",
        headers=owner_headers,
        json={"competitor_id": comp_id, "discovery_candidate_id": first_cand["id"], "url": first_cand["website"]},
    )
    assert url_approve.status_code == 201
    assert url_approve.json()["status"] == "APPROVED"
    revoked = client.post(f"/api/v1/source-url-approvals/{url_approve.json()['id']}/revoke", headers=owner_headers)
    assert revoked.status_code == 200 and revoked.json()["status"] == "REVOKED"

    # Individual rejection keeps candidate in Discovery History and out of Directory
    reject_resp = client.post(
        f"/api/v1/discovery-candidates/{second_cand['id']}/decision",
        headers=owner_headers,
        json={"decision": "REJECTED", "note": "Not a real overlap"},
    )
    assert reject_resp.status_code == 200
    assert reject_resp.json()["competitor"] is None

    # Duplicate approval of already reviewed candidate is refused
    assert (
        client.post(
            f"/api/v1/discovery-candidates/{first_cand['id']}/decision",
            headers=owner_headers,
            json={"decision": "APPROVED"},
        ).status_code
        == 409
    )

    # Bulk preview & bulk decision for remaining 2 candidates (approve 3rd, reject 4th)
    bulk_req = {
        "decisions": [
            {"candidate_id": third_cand["id"], "decision": "APPROVED"},
            {"candidate_id": fourth_cand["id"], "decision": "REJECTED"},
        ]
    }
    preview = client.post(
        f"/api/v1/competitor-discovery-sessions/{session_id}/bulk-preview",
        headers=owner_headers,
        json=bulk_req,
    )
    assert preview.status_code == 200
    assert preview.json()["can_apply"] is True
    assert preview.json()["approve_count"] == 1
    assert preview.json()["reject_count"] == 1

    bulk_apply = client.post(
        f"/api/v1/competitor-discovery-sessions/{session_id}/bulk-decision",
        headers=owner_headers,
        json=bulk_req,
    )
    assert bulk_apply.status_code == 200
    assert bulk_apply.json()["approved"] == 1
    assert bulk_apply.json()["rejected"] == 1

    # Directory has ONLY the 2 approved competitors; rejected remain in discovery session history
    directory = client.get("/api/v1/competitors/directory", headers=owner_headers).json()
    assert directory["total"] == 2
    directory_competitor = next(item for item in directory["items"] if item["id"] == comp_id)
    assert directory_competitor["location"]["country"] == "India"
    assert directory_competitor["location"]["state"] == "Maharashtra"
    assert directory_competitor["location"]["city"] == "Pune"
    final_session = client.get(f"/api/v1/competitor-discovery-sessions/{session_id}", headers=owner_headers).json()
    assert final_session["candidate_counts"] == {"total": 4, "pending": 0, "approved": 2, "rejected": 2}


def test_context_scoped_discovery_and_duplicate_competitor_protection(client, db_session):
    owner, owner_headers = _user(db_session, "ctx-disc-owner")
    other, other_headers = _user(db_session, "ctx-disc-other")

    ctx = CompanyContext(owner_user_id=owner.id, name="Aurora Bio", website="https://aurorabio.example", industry="Biotech", version=1)
    db_session.add(ctx)
    db_session.flush()
    ws = CompanyWebsiteSource(
        owner_user_id=owner.id,
        company_context_id=ctx.id,
        source_url="https://aurorabio.example/products",
        source_url_hash=hashlib.sha256(
            b"https://aurorabio.example/products"
        ).hexdigest(),
        approval_user_id=owner.id,
        status="HEALTHY",
    )
    db_session.add(ws)
    existing_comp = Competitor(
        owner_user_id=owner.id,
        company_context_id=ctx.id,
        name="Pre-existing National Rival",
        website="https://aurora-bio-national-1.example",
        status="confirmed",
        approval_status="APPROVED",
        normalized_key="domain:aurora-bio-national-1.example",
        approved_at=utc_now(),
    )
    db_session.add(existing_comp)
    db_session.commit()

    # Cross-owner Company Context reference rejected
    assert (
        client.post(
            "/api/v1/competitor-discovery-sessions",
            headers=other_headers,
            json={"company_context_id": str(ctx.id), "geographic_tiers": ["NATIONAL"]},
        ).status_code
        == 404
    )

    # Available sources returns context websites and approved competitors
    avail = client.get(
        f"/api/v1/competitor-discovery/available-sources?company_context_id={ctx.id}",
        headers=owner_headers,
    )
    assert avail.status_code == 200
    assert len(avail.json()["websites"]) == 1
    assert len(avail.json()["approved_competitors"]) == 1

    # Create and immediately run Entry A session targeting existing approved competitor & source
    sess_resp = client.post(
        "/api/v1/competitor-discovery-sessions",
        headers=owner_headers,
        json={
            "company_context_id": str(ctx.id),
            "geographic_tiers": ["NATIONAL"],
            "permitted_sources": {
                "categories": ["websites"],
                "website_source_ids": [str(ws.id)],
            },
            "selected_target_competitor_ids": [str(existing_comp.id)],
            "selected_research_focus": ["Company overview", "Products and Services"],
            "run_immediately": True,
        },
    )
    assert sess_resp.status_code == 201, sess_resp.text
    sess = sess_resp.json()
    assert sess["status"] == "COMPLETED"
    dup_candidate = next(c for c in sess["candidates"] if c["website"] == "https://aurora-bio-national-1.example")
    assert dup_candidate["duplicate_in_directory"] is True

    # Bulk preview catches the duplicate conflict
    preview = client.post(
        f"/api/v1/competitor-discovery-sessions/{sess['id']}/bulk-preview",
        headers=owner_headers,
        json={"decisions": [{"candidate_id": dup_candidate["id"], "decision": "APPROVED"}]},
    )
    assert preview.status_code == 200
    assert preview.json()["can_apply"] is False
    assert len(preview.json()["conflicts"]) == 1

    # Direct approval also returns 409 Conflict
    assert (
        client.post(
            f"/api/v1/discovery-candidates/{dup_candidate['id']}/decision",
            headers=owner_headers,
            json={"decision": "APPROVED"},
        ).status_code
        == 409
    )


def test_product_wise_discovery_runs_with_registered_context_products(client, db_session):
    owner, headers = _user(db_session, "product-disc-owner")
    context = CompanyContext(
        owner_user_id=owner.id,
        name="Compserv Consultancy",
        website="https://compservtech.com/",
        industry="Enterprise software",
        description="ERP and software products",
        version=1,
    )
    db_session.add(context)
    db_session.flush()
    product = CompanyOffering(
        owner_user_id=owner.id,
        company_context_id=context.id,
        offering_type="PRODUCT",
        name="PatSeva",
        description="Core banking software for cooperative credit societies.",
        attributes={},
    )
    db_session.add(product)
    db_session.commit()

    available = client.get(
        f"/api/v1/competitor-discovery/available-sources?company_context_id={context.id}",
        headers=headers,
    )
    assert available.status_code == 200, available.text
    assert [item["name"] for item in available.json()["products"]] == ["PatSeva"]

    response = client.post(
        "/api/v1/competitor-discovery-sessions",
        headers=headers,
        json={
            "company_context_id": str(context.id),
            "geographic_tiers": ["CITY"],
            "permitted_sources": {
                "categories": ["websites"],
                "approved_urls": ["https://compservtech.com/"],
            },
            "selected_product_ids": [str(product.id)],
            "run_immediately": True,
        },
    )
    assert response.status_code == 201, response.text
    session = response.json()
    assert session["status"] == "COMPLETED"
    assert session["selected_products"] == ["PatSeva"]
    assert session["candidate_counts"]["total"] > 0
    assert all(
        candidate["product_service_overlap"] == ["PatSeva"]
        for candidate in session["candidates"]
    )
