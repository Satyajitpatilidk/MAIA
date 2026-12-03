"""Phase 3A: Private Competitor Directory, Profile, Offerings, Duplicates, and Ownership tests."""
import uuid

from app.core.security import create_access_token, hash_password
from app.db.revision13.base import utc_now
from app.db.revision13.models import (
    AuditEvent,
    CompanyContext,
    Competitor,
    DiscoveryCandidate,
    DiscoveryCandidateDecision,
    DiscoverySession,
    DiscoveryTierRun,
    UserAccount,
)


def _user(db, login: str, role: str = "USER"):
    user = UserAccount(
        id=uuid.uuid4(),
        username=login,
        user_role=role,
        login_id=login,
        password_hash=hash_password("directory-test-password"),
        is_active=1,
        datecreated=utc_now(),
        datetimepc=utc_now(),
    )
    db.add(user)
    db.commit()
    return user, {"Authorization": f"Bearer {create_access_token(user.id, user.password_hash)}"}


def test_competitor_directory_crud_is_owner_private_and_audited(client, db_session):
    owner, owner_headers = _user(db_session, "competitor-owner")
    other, other_headers = _user(db_session, "competitor-other")
    context = CompanyContext(owner_user_id=owner.id, name="Asteria", version=1)
    db_session.add(context)
    db_session.commit()

    created = client.post(
        "/api/v1/competitors",
        headers=owner_headers,
        json={
            "name": "  Northstar  ",
            "website": "https://northstar.example",
            "company_context_id": str(context.id),
        },
    )
    assert created.status_code == 201, created.text
    competitor = created.json()
    assert competitor["name"] == "Northstar" and competitor["status"] == "candidate"
    assert competitor["approval_status"] == "APPROVED"
    assert client.get("/api/v1/competitors?search=north", headers=owner_headers).json()[0]["id"] == competitor["id"]
    assert client.get(f"/api/v1/competitors/{competitor['id']}", headers=other_headers).status_code == 404
    assert client.get("/api/v1/competitors", headers=other_headers).json() == []
    assert (
        client.post(
            "/api/v1/competitors",
            headers=other_headers,
            json={"name": "Intrusion", "company_context_id": str(context.id)},
        ).status_code
        == 404
    )

    updated = client.patch(
        f"/api/v1/competitors/{competitor['id']}",
        headers=owner_headers,
        json={"name": "Northstar Analytics", "status": "confirmed"},
    )
    assert updated.status_code == 200 and updated.json()["status"] == "confirmed"
    assert (
        db_session.query(AuditEvent)
        .filter(
            AuditEvent.entity_type == "competitor",
            AuditEvent.action.in_(["competitor.created", "competitor.updated"]),
        )
        .count()
        == 2
    )
    assert client.delete(f"/api/v1/competitors/{competitor['id']}", headers=owner_headers).status_code == 204
    assert client.get(f"/api/v1/competitors/{competitor['id']}", headers=owner_headers).status_code == 404


def test_delete_competitor_preserves_discovery_history_without_competitor_links(client, db_session):
    owner, owner_headers = _user(db_session, "competitor-history-owner")
    competitor = Competitor(
        owner_user_id=owner.id,
        name="History competitor",
        status="candidate",
        approval_status="APPROVED",
    )
    db_session.add(competitor)
    db_session.flush()

    session_id = uuid.uuid4()
    tier_run_id = uuid.uuid4()
    candidate_id = uuid.uuid4()
    candidate = DiscoveryCandidate(
        id=candidate_id,
        owner_user_id=owner.id,
        session_id=session_id,
        tier_run_id=tier_run_id,
        competitor_id=competitor.id,
        name="Discovered competitor",
        geographic_tier="LOCAL",
        product_service_overlap=[],
        classification="DIRECT",
        dedupe_key="history-competitor",
        review_status="APPROVED",
        is_simulated=True,
    )
    db_session.add_all(
        [
            DiscoverySession(
                id=session_id,
                owner_user_id=owner.id,
                seed_company_name="Owner company",
            ),
            DiscoveryTierRun(
                id=tier_run_id,
                owner_user_id=owner.id,
                session_id=session_id,
                tier="LOCAL",
                status="COMPLETED",
                provider_mode="MOCK",
            ),
            candidate,
            DiscoveryCandidateDecision(
                owner_user_id=owner.id,
                candidate_id=candidate_id,
                competitor_id=competitor.id,
                actor_user_id=owner.id,
                decision="APPROVED",
            ),
        ]
    )
    db_session.commit()

    response = client.delete(
        f"/api/v1/competitors/{competitor.id}",
        headers=owner_headers,
    )

    assert response.status_code == 204
    db_session.expire_all()
    assert db_session.get(DiscoveryCandidate, candidate_id).competitor_id is None
    decision = db_session.query(DiscoveryCandidateDecision).one()
    assert decision.competitor_id is None


def test_competitor_directory_filtering_sorting_pagination_duplicates_and_profile(client, db_session):
    owner, owner_headers = _user(db_session, "dir-owner")
    other, other_headers = _user(db_session, "dir-other")
    ctx = CompanyContext(owner_user_id=owner.id, name="Helios Corp", version=1)
    db_session.add(ctx)
    db_session.commit()

    # Manual creation with metadata
    r1 = client.post(
        "/api/v1/competitors",
        headers=owner_headers,
        json={
            "name": "Alpha Commerce",
            "website": "https://www.alphacommerce.example",
            "company_context_id": str(ctx.id),
            "classification": "DIRECT",
            "geographic_tier": "CITY",
            "industry": "Retail Tech",
            "location": {"city": "Austin", "state": "TX", "country": "USA"},
            "classification_reason": "Direct overlap in retail analytics.",
        },
    )
    assert r1.status_code == 201, r1.text
    c1 = r1.json()

    r2 = client.post(
        "/api/v1/competitors",
        headers=owner_headers,
        json={
            "name": "Beta Logistics",
            "website": "https://betalogistics.example",
            "classification": "INDIRECT",
            "geographic_tier": "NATIONAL",
            "industry": "Supply Chain",
            "location": {"city": "Chicago", "state": "IL", "country": "USA"},
        },
    )
    assert r2.status_code == 201

    # Duplicate website domain blocked for same owner
    dup = client.post(
        "/api/v1/competitors",
        headers=owner_headers,
        json={
            "name": "Alpha Duplicate",
            "website": "https://alphacommerce.example/pricing",
        },
    )
    assert dup.status_code == 409

    # Another owner CAN create the same website domain in their own private directory
    other_create = client.post(
        "/api/v1/competitors",
        headers=other_headers,
        json={"name": "Alpha Commerce", "website": "https://alphacommerce.example"},
    )
    assert other_create.status_code == 201

    # Directory filter, sort, pagination
    dir_resp = client.get(
        "/api/v1/competitors/directory?classification=DIRECT&geographic_tier=CITY&location=Austin&page=1&page_size=10",
        headers=owner_headers,
    )
    assert dir_resp.status_code == 200
    payload = dir_resp.json()
    assert payload["total"] == 1
    assert payload["items"][0]["id"] == c1["id"]

    page_resp = client.get(
        "/api/v1/competitors/directory?sort_by=name&sort_dir=desc&page=1&page_size=1",
        headers=owner_headers,
    )
    assert page_resp.status_code == 200
    assert page_resp.json()["total"] == 2
    assert page_resp.json()["total_pages"] == 2
    assert page_resp.json()["items"][0]["name"] == "Beta Logistics"

    # Profile 8 tabs + honest unresearched boundaries
    prof_resp = client.get(f"/api/v1/competitors/{c1['id']}/profile", headers=owner_headers)
    assert prof_resp.status_code == 200
    prof = prof_resp.json()
    assert prof["tabs"] == [
        "Overview",
        "Company Information",
        "Products & Services",
        "Website Analysis",
        "Social Media",
        "Marketing Insights",
        "Research History",
        "Sources & Evidence",
    ]
    assert prof["overview"]["researched"] is False
    assert prof["website_analysis"]["researched"] is False
    assert prof["website_analysis"]["pages"] == []
    assert prof["social_media"]["researched"] is False
    assert prof["social_media"]["posts"] == []
    assert prof["marketing_insights"]["researched"] is False
    assert prof["research_history"]["jobs"] == []

    # Manual Company Information profile edit + offerings CRUD
    patch_info = client.patch(
        f"/api/v1/competitors/{c1['id']}",
        headers=owner_headers,
        json={
            "description": "Retail telemetry provider.",
            "profile": {
                "mission": "Empower independent retailers",
                "founded_year": 2019,
                "market_positioning": "Mid-market retail",
            },
        },
    )
    assert patch_info.status_code == 200
    assert patch_info.json()["profile"]["_provenance"]["mission"] == "MANUAL"

    prod = client.post(
        f"/api/v1/competitors/{c1['id']}/offerings",
        headers=owner_headers,
        json={"offering_type": "PRODUCT", "name": "ShelfSight POS", "description": "Retail dashboard"},
    )
    assert prod.status_code == 201
    svc = client.post(
        f"/api/v1/competitors/{c1['id']}/offerings",
        headers=owner_headers,
        json={"offering_type": "SERVICE", "name": "Onboarding", "description": "Store rollout"},
    )
    assert svc.status_code == 201

    offerings = client.get(f"/api/v1/competitors/{c1['id']}/offerings", headers=owner_headers).json()
    assert [o["offering_type"] for o in offerings] == ["PRODUCT", "SERVICE"]

    upd_off = client.patch(
        f"/api/v1/competitors/{c1['id']}/offerings/{prod.json()['id']}",
        headers=owner_headers,
        json={"offering_type": "PRODUCT", "name": "ShelfSight Pro", "description": "Updated"},
    )
    assert upd_off.status_code == 200 and upd_off.json()["name"] == "ShelfSight Pro"
    assert client.delete(f"/api/v1/competitors/{c1['id']}/offerings/{svc.json()['id']}", headers=owner_headers).status_code == 204
    assert len(client.get(f"/api/v1/competitors/{c1['id']}/offerings", headers=owner_headers).json()) == 1
