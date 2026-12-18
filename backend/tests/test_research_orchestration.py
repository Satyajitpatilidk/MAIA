"""Phase 5 dynamic planning, execution, ownership and approval integration."""

import uuid
from threading import Event, Thread
from types import SimpleNamespace

import pytest

from sqlalchemy import select

from app.core.config import Settings
from app.core.security import hash_password
from app.modules.identity.sessions import start
from app.modules.competitors.discovery_provider import (
    ProviderUnavailableError,
    company_website_reference,
    exa_evidence_reference,
)
from app.db.revision13.base import utc_now
from app.db.revision13.models import (
    CompanyContext,
    Competitor,
    ResearchAgentAvailability,
    ResearchAgentRun,
    ResearchEvidence,
    ResearchFinding,
    ResearchJob,
    ResearchResult,
    ResearchTask,
    ResearchToolExecution,
    UserAccount,
)
from app.modules.research import execution as research_execution
from app.modules.research import agents as research_agents
from app.modules.research import graph as research_graph
from app.modules.research import service as research_service
from app.modules.research.schemas import CompanySnapshot
from app.modules.research.tools import ResearchScope, ResearchToolRegistry, ToolFailure


def test_company_snapshot_adds_https_to_bare_public_domain() -> None:
    snapshot = CompanySnapshot(
        name="Acme Systems",
        website="compservtech.com",
        products=["Inventory ERP"],
    )

    assert snapshot.website == "https://compservtech.com/"


def _user(db, login: str):
    user = UserAccount(
        id=uuid.uuid4(),
        username=login,
        user_role="USER",
        login_id=login,
        password_hash=hash_password("research-test-password"),
        is_active=1,
        datecreated=utc_now(),
        datetimepc=utc_now(),
    )
    db.add(user)
    db.commit()
    token=start(db,user,"login","Test")
    db.commit()
    return user, {"Authorization": f"Bearer {token}"}


def _configure_research(monkeypatch, tmp_path, *, max_retries=1):
    settings = Settings(
        DATABASE_URL="sqlite:///:memory:",
        APP_SIGNING_SECRET="research-test-signing-secret-long-enough",
        RESEARCH_CHECKPOINT_URL=str(tmp_path / "research-checkpoints.sqlite3"),
        RESEARCH_TASK_MODE="background",
        RESEARCH_MAX_AGENT_RETRIES=max_retries,
    )
    monkeypatch.setattr(research_service, "get_settings", lambda: settings)
    monkeypatch.setattr(research_execution, "get_settings", lambda: settings)


def test_discover_agent_uses_live_provider_and_marks_results_unverified(monkeypatch) -> None:
    company_context_id = uuid.uuid4()
    result_url = "https://competitor.example.com/products"
    candidate = SimpleNamespace(
        name="Northwind Competitor",
        classification_reason="Suggested by Exa public company search.",
        uncertainty="Competitor overlap and location have not been verified.",
        confidence=0.0,
        evidence=[
            SimpleNamespace(
                source_reference=result_url,
                source_url=result_url,
                title="Northwind Competitor",
                excerpt="Search result highlight.",
                provider_mode="EXA",
            )
        ],
    )
    discovery_result = SimpleNamespace(
        is_simulated=False,
        candidates=[candidate],
    )

    class LiveProvider:
        is_simulated = False

        def discover_tier(self, request):
            self.request = request
            return discovery_result

    provider = LiveProvider()
    monkeypatch.setattr(research_agents, "resolve_discovery_provider", lambda: provider)

    class Tools:
        def execute(self, *, name, arguments, scope):
            assert name == "read_selected_context"
            return {
                "data": {
                    "name": "Northwind Analytics",
                    "website": "https://northwind.example.com",
                    "industry": "Analytics",
                    "description": "Analytics platform",
                    "products": [],
                }
            }

    task = SimpleNamespace(
        agent_name="discover",
        permitted_sources=[f"context:{company_context_id}"],
    )
    job = SimpleNamespace(
        company_context_id=company_context_id,
        context_snapshot=None,
        geographic_scope={"tier": "CITY", "country": "US", "city": "Seattle"},
        research_focus=["Market positioning"],
    )
    context = SimpleNamespace(job=job, task=task, tools=Tools(), scope=None)

    output = research_agents._discover(context, None)

    assert provider.request.permitted_sources == {
        "categories": ["websites"],
        "approved_urls": [],
    }
    assert output.is_simulated is False
    assert output.findings[0].source_refs == [exa_evidence_reference(result_url)]
    assert output.findings[0].evidence[0]["url"] == result_url
    assert output.findings[0].evidence[0]["access_status"] == "NOT_CHECKED"
    assert any("verify competitor relevance" in item for item in output.limitations)
    research_graph._validate_agent_output(task, output)


def test_exa_discover_results_persist_as_live_web_evidence(
    client, db_session, monkeypatch, tmp_path
) -> None:
    _configure_research(monkeypatch, tmp_path)
    owner, headers = _user(db_session, "research-exa-owner")
    context = CompanyContext(
        owner_user_id=owner.id,
        name="Northwind Analytics",
        website="https://northwind.example.com",
        industry="Analytics",
        description="Business analytics software.",
        version=1,
    )
    db_session.add(context)
    db_session.commit()
    result_url = "https://contoso-analytics.example.com/products"
    candidate = SimpleNamespace(
        name="Contoso Analytics",
        classification_reason="Suggested by Exa public company search.",
        uncertainty="Competitor overlap and location have not been verified.",
        confidence=0.0,
        evidence=[
            SimpleNamespace(
                source_reference=result_url,
                source_url=result_url,
                title="Contoso Analytics",
                excerpt="Search result highlight.",
                provider_mode="EXA",
            )
        ],
    )

    class LiveProvider:
        is_simulated = False

        def discover_tier(self, _request):
            return SimpleNamespace(is_simulated=False, candidates=[candidate])

    monkeypatch.setattr(
        research_agents,
        "resolve_discovery_provider",
        lambda: LiveProvider(),
    )
    created = _create_job(
        client,
        headers,
        None,
        objective="Find competitors for a market map",
        context_id=context.id,
        geographic_scope={"tier": "CITY", "country": "US", "city": "Seattle"},
    )
    assert created.status_code == 201, created.text
    job_id = uuid.UUID(created.json()["id"])

    started = client.post(
        f"/api/v1/research/jobs/{job_id}/start",
        headers=headers,
    )
    assert started.status_code == 200, started.text

    evidence = db_session.scalar(
        select(ResearchEvidence).where(
            ResearchEvidence.research_job_id == job_id,
            ResearchEvidence.agent_name == "discover",
        )
    )
    assert evidence is not None
    assert evidence.source_type == "public_web_search"
    assert evidence.original_url == result_url
    assert evidence.is_simulated is False
    assert evidence.access_status == "NOT_CHECKED"
    finding = db_session.scalar(
        select(ResearchFinding).where(
            ResearchFinding.research_job_id == job_id,
            ResearchFinding.title == "Discovery candidate: Contoso Analytics",
        )
    )
    assert finding is not None and finding.is_simulated is False


def test_standalone_discover_fetches_company_site_and_runs_without_saved_context(
    client, db_session, monkeypatch, tmp_path
) -> None:
    _configure_research(monkeypatch, tmp_path)
    monkeypatch.setenv("DISCOVERY_PROVIDER", "exa")
    monkeypatch.setenv("EXA_API_KEY", "test-exa-key")
    monkeypatch.setenv("WEBSITE_FETCH_PROVIDER", "safe_http")
    owner, headers = _user(db_session, "standalone-discover-owner")
    result_url = "https://contoso-erp.example.com/products"
    candidate = SimpleNamespace(
        name="Contoso ERP",
        classification_reason="Suggested by Exa public company search.",
        uncertainty="Product overlap and location need review.",
        confidence=0.0,
        evidence=[
            SimpleNamespace(
                source_reference=result_url,
                source_url=result_url,
                title="Contoso ERP",
                excerpt="ERP software for growing manufacturers.",
                provider_mode="EXA",
            )
        ],
    )

    class LiveProvider:
        is_simulated = False

        def discover_tier(self, request):
            self.request = request
            return SimpleNamespace(is_simulated=False, candidates=[candidate])

    provider = LiveProvider()
    monkeypatch.setattr(research_agents, "resolve_discovery_provider", lambda: provider)
    monkeypatch.setattr(
        research_agents,
        "check_approved_website",
        lambda _url: (
            "HEALTHY",
            "SAFE_HTTP",
            "Acme Products",
            "Acme provides inventory ERP software for small factories.",
        ),
    )

    response = client.post(
        "/api/v1/research/agents/discover/run",
        headers=headers,
        json={
            "objective": "Find potential product competitors",
            "company_snapshot": {
                "name": "Acme Systems",
                "website": "https://acme.example/products",
                "products": ["Inventory ERP", "Factory analytics"],
            },
            "geographic_scope": {
                "tier": "CITY",
                "country": "India",
                "state": "Maharashtra",
                "city": "Kolhapur",
            },
            "research_focus": ["Company overview", "Products and Services"],
        },
    )

    assert response.status_code == 201, response.text
    job = client.get(
        f"/api/v1/research/jobs/{response.json()['id']}",
        headers=headers,
    ).json()
    assert job["company_context_id"] is None
    assert job["context_snapshot"]["name"] == "Acme Systems"
    assert job["context_snapshot"]["products"] == [
        {"name": "Inventory ERP"},
        {"name": "Factory analytics"},
    ]
    assert job["status"] == "COMPLETED"
    assert provider.request.seed_website == "https://acme.example/products"
    assert provider.request.offerings == ["Inventory ERP", "Factory analytics"]
    assert provider.request.geography == {
        "country": "India",
        "state": "Maharashtra",
        "city": "Kolhapur",
    }

    evidence = db_session.scalars(
        select(ResearchEvidence).where(
            ResearchEvidence.research_job_id == uuid.UUID(response.json()["id"]),
            ResearchEvidence.agent_name == "discover",
        )
    ).all()
    website_evidence = next(item for item in evidence if item.source_type == "user_supplied_company_website")
    search_evidence = next(item for item in evidence if item.source_type == "public_web_search")
    assert website_evidence.source_ref == company_website_reference("https://acme.example/products")
    assert website_evidence.original_url == "https://acme.example/products"
    assert website_evidence.access_status == "AVAILABLE"
    assert search_evidence.original_url == result_url


def test_standalone_discover_persists_provider_failure_instead_of_sticking_running(
    client, db_session, monkeypatch, tmp_path
) -> None:
    _configure_research(monkeypatch, tmp_path)
    monkeypatch.setenv("DISCOVERY_PROVIDER", "exa")
    monkeypatch.setenv("EXA_API_KEY", "test-exa-key")
    owner, headers = _user(db_session, "standalone-discover-provider-error")

    class UnavailableProvider:
        is_simulated = False

        def discover_tier(self, _request):
            raise ProviderUnavailableError("exa", "Could not reach Exa search.")

    monkeypatch.setattr(
        research_agents,
        "resolve_discovery_provider",
        lambda: UnavailableProvider(),
    )
    monkeypatch.setattr(
        research_agents,
        "check_approved_website",
        lambda _url: ("HEALTHY", "SAFE_HTTP", "Acme", "Company details."),
    )

    response = client.post(
        "/api/v1/research/agents/discover/run",
        headers=headers,
        json={
            "objective": "Find potential product competitors",
            "company_snapshot": {
                "name": "Acme Systems",
                "website": "https://acme.example",
                "products": ["Inventory ERP"],
            },
            "geographic_scope": {"tier": "NATIONAL", "country": "India"},
            "research_focus": ["Products and Services"],
        },
    )

    assert response.status_code == 201, response.text
    job = client.get(
        f"/api/v1/research/jobs/{response.json()['id']}",
        headers=headers,
    ).json()
    task = job["current_iteration_detail"]["tasks"][0]
    assert job["status"] == "PARTIAL"
    assert task["status"] == "FAILED"
    assert "Could not reach Exa search." in task["error_message"]


def test_discover_registry_requires_exa_key_for_live_mode(monkeypatch) -> None:
    from app.modules.research import registry as research_registry

    class Secret:
        def get_secret_value(self):
            return ""

    class FakeSettings:
        DISCOVERY_PROVIDER = "exa"
        EXA_API_KEY = Secret()
        FIRECRAWL_API_KEY = Secret()
        WEBSITE_FETCH_PROVIDER = "auto"

    monkeypatch.setattr(research_registry, "DiscoverySettings", FakeSettings)
    definition = research_registry.AgentRegistry().get("discover")

    assert definition is not None
    assert definition.default_available is False
    assert "EXA_API_KEY" in definition.unavailable_reason


def _competitor(db, owner_id):
    competitor = Competitor(
        owner_user_id=owner_id,
        name="Northwind Analytics",
        website="https://northwind.example",
        description="Saved competitor profile for integration testing.",
        profile={"positioning": "Owner-entered analytics platform"},
        approval_status="APPROVED",
        classification="DIRECT",
        normalized_key="northwind-analytics",
        is_simulated=False,
        created_at=utc_now(),
        updated_at=utc_now(),
    )
    db.add(competitor)
    db.commit()
    return competitor


def _create_job(
    client,
    headers,
    competitor,
    *,
    require_approval=False,
    objective="Review the selected competitor profile",
    context_id=None,
    geographic_scope=None,
):
    payload = {
        "objective": objective,
        "competitor_ids": [str(competitor.id)] if competitor else [],
        "research_focus": ["Market positioning"],
        "require_approval": require_approval,
    }
    if context_id:
        payload["company_context_id"] = str(context_id)
    if geographic_scope:
        payload["geographic_scope"] = geographic_scope
    return client.post("/api/v1/research/jobs", headers=headers, json=payload)


def test_research_job_executes_registered_agents_and_is_owner_private(
    client, db_session, monkeypatch, tmp_path
):
    _configure_research(monkeypatch, tmp_path)
    owner, owner_headers = _user(db_session, "research-owner")
    other, other_headers = _user(db_session, "research-other")
    competitor = _competitor(db_session, owner.id)

    created = _create_job(client, owner_headers, competitor)
    assert created.status_code == 201, created.text
    job_id = created.json()["id"]
    plan = created.json()["current_iteration_detail"]["plan"]["tasks"]
    assert [task["selected_agent"] for task in plan] == ["reader", "synthesizer"]

    started = client.post(f"/api/v1/research/jobs/{job_id}/start", headers=owner_headers)
    assert started.status_code == 200, started.text
    detail = client.get(f"/api/v1/research/jobs/{job_id}", headers=owner_headers)
    assert detail.status_code == 200
    current = detail.json()["current_iteration_detail"]
    assert detail.json()["status"] == "COMPLETED", {
        "tasks": current["tasks"],
        "runs": current["agent_runs"],
        "events": current["events"],
    }
    assert {task["status"] for task in current["tasks"]} == {"COMPLETED"}
    assert len(current["agent_runs"]) == 2
    assert current["result"]["is_simulated"] is True
    assert "[DETERMINISTIC MOCK SYNTHESIS]" in current["result"]["summary"]
    assert db_session.query(ResearchFinding).filter_by(research_job_id=uuid.UUID(job_id)).count() >= 2
    assert db_session.query(ResearchResult).filter_by(research_job_id=uuid.UUID(job_id)).count() == 1
    assert db_session.query(ResearchAgentRun).filter_by(owner_user_id=owner.id).count() == 2
    assert db_session.query(ResearchTask).filter_by(iteration_id=uuid.UUID(current["id"])).count() == 2

    reviewed = client.patch(
        f"/api/v1/research/jobs/{job_id}/results/{current['result']['id']}/review",
        headers=owner_headers,
        json={"decision": "ACCEPTED", "note": "Evidence reviewed"},
    )
    assert reviewed.status_code == 200
    assert reviewed.json()["review_status"] == "ACCEPTED"

    hidden = client.get(f"/api/v1/research/jobs/{job_id}", headers=other_headers)
    assert hidden.status_code == 404
    assert client.get("/api/v1/research/jobs", headers=other_headers).json() == []


def test_independent_agent_run_creates_an_owner_scoped_single_agent_job(
    client, db_session, monkeypatch, tmp_path
):
    _configure_research(monkeypatch, tmp_path)
    owner, headers = _user(db_session, "independent-agent-owner")
    competitor = _competitor(db_session, owner.id)
    saved_handle = client.patch(
        f"/api/v1/competitors/{competitor.id}",
        headers=headers,
        json={"profile": {"instagram_username": "@northwind_co"}},
    )
    assert saved_handle.status_code == 200
    options = client.get("/api/v1/research/options", headers=headers)
    assert options.status_code == 200
    option = next(item for item in options.json()["competitors"] if item["id"] == str(competitor.id))
    assert option["instagram_username"] == "northwind_co"
    monkeypatch.setattr(
        research_service,
        "plan_research",
        lambda **_kwargs: pytest.fail("Independent runs must not invoke the research planner."),
    )

    response = client.post(
        "/api/v1/research/agents/reader/run",
        headers=headers,
        json={
            "objective": "Review this approved competitor",
            "competitor_ids": [str(competitor.id)],
            "research_focus": ["Market positioning"],
        },
    )

    assert response.status_code == 201, response.text
    job_id = response.json()["id"]
    assert response.json()["provider_mode"] == "DIRECT_AGENT"
    completed = client.get(f"/api/v1/research/jobs/{job_id}", headers=headers)
    assert completed.status_code == 200
    job = completed.json()
    iteration = job["current_iteration_detail"]
    assert job["status"] == "COMPLETED"
    assert len(iteration["tasks"]) == 1
    assert iteration["tasks"][0]["agent"] == "reader"
    assert iteration["tasks"][0]["status"] == "COMPLETED"
    assert iteration["findings"]

    agent_status = client.get("/api/v1/research/agents", headers=headers)
    assert agent_status.status_code == 200
    status_by_name = {item["name"]: item for item in agent_status.json()}
    assert status_by_name["reader"]["independent_run_supported"] is True
    assert status_by_name["synthesizer"]["independent_run_supported"] is False

    approval = client.post(
        "/api/v1/source-url-approvals",
        headers=headers,
        json={"competitor_id": str(competitor.id), "url": "https://northwind.example/about"},
    )
    assert approval.status_code == 201, approval.text
    options = client.get("/api/v1/research/options", headers=headers)
    assert options.status_code == 200, options.text
    competitor_options = next(item for item in options.json()["competitors"] if item["id"] == str(competitor.id))
    assert competitor_options["approved_crawl_urls"] == [{
        "id": approval.json()["id"],
        "url": "https://northwind.example/about",
    }]
    crawler_context = CompanyContext(
        owner_user_id=owner.id,
        name="Research Context",
        website="https://our-company.example",
        version=1,
    )
    db_session.add(crawler_context)
    db_session.commit()
    monkeypatch.setenv("FIRECRAWL_API_KEY", "test-firecrawl-key")
    monkeypatch.setenv("WEBSITE_FETCH_PROVIDER", "auto")
    monkeypatch.setattr(
        research_agents,
        "check_approved_website",
        lambda _url: ("HEALTHY", "MOCK", "Northwind", "Approved competitor content."),
    )
    crawler = client.post(
        "/api/v1/research/agents/crawler/run",
        headers=headers,
        json={
            "objective": "Review this competitor website",
            "company_context_id": str(crawler_context.id),
            "competitor_ids": [str(competitor.id)],
            "research_focus": ["Market positioning"],
        },
    )
    assert crawler.status_code == 201, crawler.text
    crawler_job = client.get(f"/api/v1/research/jobs/{crawler.json()['id']}", headers=headers).json()
    assert crawler_job["status"] == "COMPLETED", crawler_job["current_iteration_detail"]["tasks"]
    assert crawler_job["current_iteration_detail"]["tasks"][0]["agent"] == "crawler"
    assert crawler_job["current_iteration_detail"]["findings"][0]["evidence"][0]["url"] == "https://northwind.example/about"

    client.post(f"/api/v1/source-url-approvals/{approval.json()['id']}/revoke", headers=headers)
    blocked_crawler = client.post(
        "/api/v1/research/agents/crawler/run",
        headers=headers,
        json={
            "objective": "Review this competitor website",
            "competitor_ids": [str(competitor.id)],
            "research_focus": ["Market positioning"],
        },
    )
    assert blocked_crawler.status_code == 422
    assert "Approve at least one crawl URL" in blocked_crawler.json()["detail"]

    unsupported = client.post(
        "/api/v1/research/agents/synthesizer/run",
        headers=headers,
        json={
            "objective": "Synthesize approved findings",
            "competitor_ids": [str(competitor.id)],
            "research_focus": ["Market positioning"],
        },
    )
    assert unsupported.status_code == 422


def test_research_approval_resumes_the_same_iteration(client, db_session, monkeypatch, tmp_path):
    _configure_research(monkeypatch, tmp_path)
    owner, headers = _user(db_session, "research-approval-owner")
    competitor = _competitor(db_session, owner.id)
    created = _create_job(client, headers, competitor, require_approval=True)
    assert created.status_code == 201, created.text
    job_id = created.json()["id"]

    started = client.post(f"/api/v1/research/jobs/{job_id}/start", headers=headers)
    assert started.status_code == 200, started.text
    waiting = client.get(f"/api/v1/research/jobs/{job_id}", headers=headers).json()
    assert waiting["status"] == "WAITING_APPROVAL"
    current = waiting["current_iteration_detail"]
    pending = next(task for task in current["tasks"] if task["status"] == "WAITING_APPROVAL")

    approved = client.post(
        f"/api/v1/research/jobs/{job_id}/tasks/{pending['id']}/approval",
        headers=headers,
        json={"approved": True, "note": "Scope confirmed"},
    )
    assert approved.status_code == 200, approved.text
    finished = client.get(f"/api/v1/research/jobs/{job_id}", headers=headers).json()
    assert finished["status"] == "COMPLETED", finished["current_iteration_detail"]
    assert finished["current_iteration"] == 1
    assert any(event["event_type"] == "task.approved" for event in finished["current_iteration_detail"]["events"])


def test_planner_selects_agents_dynamically_and_respects_availability(
    client, db_session, monkeypatch, tmp_path
):
    _configure_research(monkeypatch, tmp_path)
    owner, headers = _user(db_session, "research-planner-owner")
    context = CompanyContext(owner_user_id=owner.id, name="Planner Context", version=1)
    db_session.add(context)
    db_session.commit()

    discovery = _create_job(
        client,
        headers,
        None,
        objective="Find competitors for a market map",
        context_id=context.id,
        geographic_scope={"tier": "CITY", "city": "Austin"},
    )
    assert discovery.status_code == 201, discovery.text
    discovery_plan = discovery.json()["current_iteration_detail"]["plan"]["tasks"]
    assert {task["selected_agent"] for task in discovery_plan} == {
        "reader",
        "discover",
        "synthesizer",
    }

    db_session.add(
        ResearchAgentAvailability(
            agent_name="discover",
            is_enabled=False,
            changed_by_user_id=owner.id,
            reason="Discovery temporarily disabled",
        )
    )
    db_session.commit()
    skipped = _create_job(
        client,
        headers,
        None,
        objective="Find competitors for a market map",
        context_id=context.id,
        geographic_scope={"tier": "CITY", "city": "Austin"},
    )
    assert skipped.status_code == 201, skipped.text
    discover_task = next(
        task
        for task in skipped.json()["current_iteration_detail"]["plan"]["tasks"]
        if task["selected_agent"] == "discover"
    )
    assert discover_task["availability_status"] == "SKIPPED"
    assert "Discovery temporarily disabled" in discover_task["availability_reason"]

    db_session.add(
        ResearchAgentAvailability(
            agent_name="reader",
            is_enabled=False,
            changed_by_user_id=owner.id,
            reason="Reader disabled for test",
        )
    )
    db_session.commit()
    essential_disabled = _create_job(
        client,
        headers,
        None,
        objective="Review company positioning",
        context_id=context.id,
        geographic_scope={"tier": "CITY", "city": "Austin"},
    )
    assert essential_disabled.status_code == 503
    assert essential_disabled.json()["detail"]["code"] == "ESSENTIAL_AGENT_UNAVAILABLE"


def test_research_planner_receives_only_selected_company_context(
    client, db_session, monkeypatch, tmp_path
):
    _configure_research(monkeypatch, tmp_path)
    owner, headers = _user(db_session, "research-context-planner-owner")
    context = CompanyContext(
        owner_user_id=owner.id,
        name="Context for Gemini",
        industry="Market research",
        description="A synthetic context used by the planner test.",
        profile={
            "mission": "Help teams compare markets.",
            "vision": "Support evidence-led decisions.",
            "internal_note": "Do not include unapproved profile fields.",
        },
        version=1,
    )
    db_session.add(context)
    db_session.commit()
    captured = {}
    original_plan_research = research_service.plan_research

    def capture_plan_inputs(**kwargs):
        captured["company_context"] = kwargs["company_context"]
        return original_plan_research(**kwargs)

    monkeypatch.setattr(research_service, "plan_research", capture_plan_inputs)
    response = _create_job(
        client,
        headers,
        None,
        objective="Review the selected company market",
        context_id=context.id,
    )

    assert response.status_code == 201, response.text
    assert captured["company_context"] == {
        "name": "Context for Gemini",
        "website": None,
        "industry": "Market research",
        "description": "A synthetic context used by the planner test.",
        "profile": {
            "mission": "Help teams compare markets.",
            "vision": "Support evidence-led decisions.",
        },
        "offerings": [],
    }


def test_local_runner_requires_a_separate_decision_for_each_reader(client, db_session, monkeypatch, tmp_path):
    _configure_research(monkeypatch, tmp_path)
    monkeypatch.setattr(research_execution, "_graph_runtime", lambda: None)
    owner, headers = _user(db_session, "local-approvals")
    context = CompanyContext(owner_user_id=owner.id, name="Company", version=1)
    db_session.add(context)
    db_session.commit()
    competitor = _competitor(db_session, owner.id)
    created = _create_job(client, headers, competitor, context_id=context.id, require_approval=True)
    assert created.status_code == 201, created.text
    path = f"/api/v1/research/jobs/{created.json()['id']}"
    assert client.post(f"{path}/start", headers=headers).status_code == 200
    decisions = set()
    for _ in range(2):
        job = client.get(path, headers=headers).json()
        assert job["status"] == "WAITING_APPROVAL"
        detail = job["current_iteration_detail"]
        waiting = [t["id"] for t in detail["tasks"] if t["status"] == "WAITING_APPROVAL"]
        assert len(waiting) == 1 and waiting[0] not in decisions
        decisions.add(waiting[0])
        response = client.post(f"{path}/tasks/{waiting[0]}/approval", headers=headers, json={"approved": True})
        assert response.status_code == 200, response.text
    finished = client.get(path, headers=headers).json()
    assert finished["status"] == "COMPLETED"
    assert sum(r["agent"] == "reader" for r in finished["current_iteration_detail"]["agent_runs"]) == 2


def test_parallel_readers_and_new_iteration_are_persisted(client, db_session, monkeypatch, tmp_path):
    _configure_research(monkeypatch, tmp_path)
    owner, headers = _user(db_session, "research-parallel-owner")
    first = _competitor(db_session, owner.id)
    second = Competitor(
        owner_user_id=owner.id,
        name="Contoso Insights",
        approval_status="APPROVED",
        profile={"positioning": "Second selected profile"},
        normalized_key="contoso-insights",
        is_simulated=False,
        created_at=utc_now(),
        updated_at=utc_now(),
    )
    db_session.add(second)
    db_session.commit()
    created = client.post(
        "/api/v1/research/jobs",
        headers=headers,
        json={
            "objective": "Compare the selected competitor profiles",
            "competitor_ids": [str(first.id), str(second.id)],
            "research_focus": ["Market positioning"],
        },
    )
    assert created.status_code == 201, created.text
    job_id = created.json()["id"]
    plan_tasks = created.json()["current_iteration_detail"]["plan"]["tasks"]
    readers = [task for task in plan_tasks if task["selected_agent"] == "reader"]
    assert len(readers) == 2
    assert all(task["parallel_execution_possible"] for task in readers)
    assert len(plan_tasks[-1]["dependencies"]) == len(readers)

    started = client.post(f"/api/v1/research/jobs/{job_id}/start", headers=headers)
    assert started.status_code == 200, started.text
    finished = client.get(f"/api/v1/research/jobs/{job_id}", headers=headers).json()
    assert finished["status"] == "COMPLETED"
    assert sum(run["agent"] == "reader" for run in finished["current_iteration_detail"]["agent_runs"]) == 2
    assert finished["current_iteration_detail"]["checkpoints"]

    reanalyzed = client.post(f"/api/v1/research/jobs/{job_id}/iterations", headers=headers)
    assert reanalyzed.status_code == 200, reanalyzed.text
    latest = client.get(f"/api/v1/research/jobs/{job_id}", headers=headers).json()
    assert latest["current_iteration"] == 2
    assert len(latest["iterations"]) == 2
    assert latest["status"] == "COMPLETED"


def test_failed_task_retry_preserves_attempt_history_and_resumes_graph(
    client, db_session, monkeypatch, tmp_path
):
    _configure_research(monkeypatch, tmp_path, max_retries=0)
    owner, headers = _user(db_session, "research-retry-owner")
    competitor = _competitor(db_session, owner.id)
    original_executor = research_graph.execute_registered_agent
    attempts = 0

    def fail_once(**kwargs):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise ToolFailure("TEST_TRANSIENT", "Deterministic first-attempt failure")
        return original_executor(**kwargs)

    monkeypatch.setattr(research_graph, "execute_registered_agent", fail_once)
    created = _create_job(client, headers, competitor)
    job_id = created.json()["id"]
    started = client.post(f"/api/v1/research/jobs/{job_id}/start", headers=headers)
    assert started.status_code == 200, started.text
    failed = client.get(f"/api/v1/research/jobs/{job_id}", headers=headers).json()
    failed_task = next(
        task for task in failed["current_iteration_detail"]["tasks"] if task["status"] == "FAILED"
    )
    assert failed["status"] == "PARTIAL"

    retried = client.post(
        f"/api/v1/research/jobs/{job_id}/tasks/{failed_task['id']}/retry",
        headers=headers,
    )
    assert retried.status_code == 200, retried.text
    completed = client.get(f"/api/v1/research/jobs/{job_id}", headers=headers).json()
    current = completed["current_iteration_detail"]
    assert completed["status"] == "COMPLETED"
    reader_runs = [run for run in current["agent_runs"] if run["agent"] == "reader"]
    assert [run["attempt"] for run in reader_runs] == [1, 2]
    assert [run["status"] for run in reader_runs] == ["FAILED", "COMPLETED"]


def test_research_tool_denies_unselected_competitor_and_persists_attempt(
    client, db_session, monkeypatch, tmp_path
):
    _configure_research(monkeypatch, tmp_path)
    owner, headers = _user(db_session, "research-tool-scope")
    competitor = _competitor(db_session, owner.id)
    created = _create_job(client, headers, competitor)
    job_id = uuid.UUID(created.json()["id"])
    detail = created.json()["current_iteration_detail"]
    scope = ResearchScope(
        owner_user_id=owner.id,
        job_id=job_id,
        iteration_id=uuid.UUID(detail["id"]),
        task_id=uuid.UUID(detail["tasks"][0]["id"]),
        company_context_id=None,
        competitor_ids=(),
        source_ids=(),
    )
    try:
        ResearchToolRegistry().execute(
            name="read_selected_competitor",
            arguments={"competitor_id": str(competitor.id)},
            scope=scope,
        )
    except ToolFailure as exc:
        assert exc.code == "TOOL_SCOPE_DENIED"
    else:
        raise AssertionError("An unselected competitor must not be readable by a research tool")
    records = db_session.query(ResearchToolExecution).filter_by(research_job_id=job_id).all()
    assert len(records) == 1
    assert records[0].status == "FAILED"


def test_pause_and_resume_continue_from_the_saved_checkpoint(
    client, db_session, monkeypatch, tmp_path
):
    _configure_research(monkeypatch, tmp_path)
    owner, headers = _user(db_session, "research-pause-owner")
    competitor = _competitor(db_session, owner.id)
    created = _create_job(client, headers, competitor)
    job_id = uuid.UUID(created.json()["id"])
    iteration_id = uuid.UUID(created.json()["current_iteration_detail"]["id"])

    original_executor = research_graph.execute_registered_agent
    agent_started = Event()
    release_agent = Event()

    def block_reader(**kwargs):
        if kwargs["name"] == "reader" and not agent_started.is_set():
            agent_started.set()
            release_agent.wait(timeout=10)
        return original_executor(**kwargs)

    monkeypatch.setattr(research_graph, "execute_registered_agent", block_reader)
    errors = []
    queued = db_session.get(ResearchJob, job_id)
    research_execution.prepare_research_dispatch(queued)
    db_session.commit()

    def run_graph():
        try:
            research_execution.run_research_graph(str(job_id), str(owner.id), str(iteration_id), str(queued.dispatch_id))
        except Exception as exc:
            errors.append(exc)

    worker = Thread(target=run_graph)
    worker.start()
    assert agent_started.wait(timeout=5)
    paused = client.post(f"/api/v1/research/jobs/{job_id}/pause", headers=headers)
    assert paused.status_code == 200, paused.text
    release_agent.set()
    worker.join(timeout=10)
    assert not worker.is_alive()
    assert not errors, errors
    parked = client.get(f"/api/v1/research/jobs/{job_id}", headers=headers).json()
    assert parked["status"] == "PAUSED"

    resumed = client.post(f"/api/v1/research/jobs/{job_id}/resume", headers=headers)
    assert resumed.status_code == 200, resumed.text
    final = client.get(f"/api/v1/research/jobs/{job_id}", headers=headers).json()
    assert final["status"] == "COMPLETED"
    assert len(final["current_iteration_detail"]["agent_runs"]) == 2
    assert len([event for event in final["current_iteration_detail"]["events"] if event["event_type"] == "agent.started"]) == 2


def test_stop_request_stops_at_the_next_task_checkpoint(client, db_session, monkeypatch, tmp_path):
    _configure_research(monkeypatch, tmp_path)
    owner, headers = _user(db_session, "research-stop-owner")
    competitor = _competitor(db_session, owner.id)
    created = _create_job(client, headers, competitor)
    job_id = uuid.UUID(created.json()["id"])
    iteration_id = uuid.UUID(created.json()["current_iteration_detail"]["id"])
    original_executor = research_graph.execute_registered_agent
    agent_started = Event()
    release_agent = Event()

    def block_reader(**kwargs):
        if kwargs["name"] == "reader" and not agent_started.is_set():
            agent_started.set()
            release_agent.wait(timeout=10)
        return original_executor(**kwargs)

    monkeypatch.setattr(research_graph, "execute_registered_agent", block_reader)
    errors = []
    queued = db_session.get(ResearchJob, job_id)
    research_execution.prepare_research_dispatch(queued)
    db_session.commit()

    def run_graph():
        try:
            research_execution.run_research_graph(str(job_id), str(owner.id), str(iteration_id), str(queued.dispatch_id))
        except Exception as exc:
            errors.append(exc)

    worker = Thread(target=run_graph)
    worker.start()
    assert agent_started.wait(timeout=5)
    stopped = client.post(f"/api/v1/research/jobs/{job_id}/stop", headers=headers)
    assert stopped.status_code == 200, stopped.text
    release_agent.set()
    worker.join(timeout=10)
    assert not worker.is_alive()
    assert not errors, errors
    final = client.get(f"/api/v1/research/jobs/{job_id}", headers=headers).json()
    assert final["status"] == "STOPPED"
    assert any(task["status"] == "STOPPED" for task in final["current_iteration_detail"]["tasks"])


def test_research_request_rejects_unscoped_website_sources(client, db_session):
    _, headers = _user(db_session, "research-source-scope")
    response = client.post(
        "/api/v1/research/jobs",
        headers=headers,
        json={
            "objective": "Analyze this source",
            "source_ids": [str(uuid.uuid4())],
            "research_focus": ["Company overview"],
        },
    )
    assert response.status_code == 422


def test_recover_persisted_research_dispatch_after_queue_failure(client, db_session, monkeypatch, tmp_path):
    _configure_research(monkeypatch, tmp_path)
    owner, headers = _user(db_session, "recover-research")
    competitor = _competitor(db_session, owner.id)
    created = _create_job(client, headers, competitor)
    assert created.status_code == 201, created.text
    job_id = uuid.UUID(created.json()["id"])
    iteration_id = uuid.UUID(created.json()["current_iteration_detail"]["id"])

    def fail_delivery(**_kwargs):
        raise RuntimeError("broker unavailable")

    with monkeypatch.context() as patch:
        patch.setattr(research_service, "queue_research_graph", fail_delivery)
        response = client.post(f"/api/v1/research/jobs/{job_id}/start", headers=headers)
        assert response.status_code == 503

    job = db_session.get(ResearchJob, job_id)
    assert job.status == "QUEUED"
    dispatch_id = job.dispatch_id
    assert dispatch_id is not None
    assert research_execution.recover_interrupted_research_job(job_id) == "Processed the persisted research command."
    research_execution.run_research_graph(str(job_id), str(owner.id), str(iteration_id), str(dispatch_id))
    result = client.get(f"/api/v1/research/jobs/{job_id}", headers=headers).json()
    assert result["status"] == "COMPLETED"
    assert len([event for event in result["current_iteration_detail"]["events"]
                if event["event_type"] == "execution.started"]) == 1


def test_recover_running_job_marks_inflight_work_failed(client, db_session, monkeypatch, tmp_path):
    _configure_research(monkeypatch, tmp_path)
    owner, headers = _user(db_session, "recover-running")
    competitor = _competitor(db_session, owner.id)
    created = _create_job(client, headers, competitor)
    assert created.status_code == 201, created.text
    job_id = uuid.UUID(created.json()["id"])
    job = db_session.get(ResearchJob, job_id)
    iteration_id = uuid.UUID(created.json()["current_iteration_detail"]["id"])
    task = db_session.query(ResearchTask).filter_by(iteration_id=iteration_id).first()
    task.status = "RUNNING"
    job.status = "RUNNING"
    db_session.add(ResearchAgentRun(
        owner_user_id=owner.id,
        iteration_id=iteration_id,
        task_id=task.id,
        agent_name=task.agent_name,
        attempt=1,
        status="RUNNING",
    ))
    db_session.commit()

    research_execution.recover_interrupted_research_job(job_id)
    result = client.get(f"/api/v1/research/jobs/{job_id}", headers=headers).json()
    assert result["status"] == "FAILED"
    detail = result["current_iteration_detail"]
    assert detail["agent_runs"][0]["status"] == "FAILED"
    assert next(item for item in detail["tasks"] if item["id"] == str(task.id))["status"] == "FAILED"
