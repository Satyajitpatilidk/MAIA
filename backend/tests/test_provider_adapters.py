import json
import socket
import uuid
from types import SimpleNamespace

import httpx
import pytest
from pydantic import SecretStr

from app.modules.chat import providers as chat_providers
from app.modules.chat.providers import (
    ChatProviderRequest,
    GeminiChatProvider,
    ProviderUnavailableError,
    chat_provider_configuration,
)
from app.modules.companies import sources
from app.modules.competitors.discovery_provider import (
    DiscoveredCandidatePayload,
    DiscoveryTierRequest,
    ExaDiscoveryAdapter,
    SimulatedEvidenceItem,
    get_provider_availability,
    search_instagram_accounts,
)
from app.modules.competitors.service import _gemini_evaluate_candidates
from app.modules.research import agents
from app.modules.research.agents import AgentExecutionContext, execute_registered_agent
from app.modules.research.planner import _provider_plan
from app.modules.research.schemas import CreateResearchRequest


def _mock_client(monkeypatch, handler):
    client = httpx.Client

    def create_client(**kwargs):
        return client(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(chat_providers.httpx, "Client", create_client)
    monkeypatch.setattr(sources.httpx, "Client", create_client)


def test_exa_query_uses_company_website_products_and_selected_indian_location(monkeypatch):
    seen = {}

    def post(url, *, headers, json, timeout):
        seen.update(url=url, headers=headers, payload=json, timeout=timeout)
        return httpx.Response(200, json={"results": []})

    monkeypatch.setattr("app.modules.competitors.discovery_provider.httpx.post", post)
    adapter = ExaDiscoveryAdapter(SecretStr("test-exa-key"))

    adapter.discover_tier(
        DiscoveryTierRequest(
            seed_company_name="Acme Systems",
            seed_website="https://acme.example/products",
            industry="Enterprise Software",
            description="Inventory and analytics software for factories.",
            offerings=["Inventory ERP", "Factory analytics"],
            geography={"country": "India", "state": "Maharashtra", "city": "Kolhapur"},
            tier="CITY",
            permitted_sources={"categories": ["websites"], "approved_urls": []},
            selected_research_focus=["Products and Services"],
        )
    )

    query = seen["payload"]["query"]
    assert "Acme Systems" in query
    assert "Inventory ERP" in query
    assert "Factory analytics" in query
    assert "acme.example" in query
    assert "Kolhapur, Maharashtra, India" in query


def test_exa_instagram_search_returns_only_unique_profile_urls(monkeypatch):
    monkeypatch.setenv("EXA_API_KEY", "test-exa-key")
    seen = {}

    def post(url, *, headers, json, timeout):
        seen.update(url=url, headers=headers, payload=json)
        return httpx.Response(200, json={"results": [
            {"url": "https://www.instagram.com/acme_official/?igsh=abc", "title": "Acme", "highlights": ["Official account"]},
            {"url": "https://instagram.com/acme_official/", "title": "Duplicate", "highlights": []},
            {"url": "https://www.instagram.com/p/abc123/", "title": "Post", "highlights": []},
            {"url": "https://example.com/acme", "title": "Other site", "highlights": []},
            {"url": "https://instagram.com/acme_fanpage/", "title": "Fan page", "highlights": []},
        ]})

    monkeypatch.setattr("app.modules.competitors.discovery_provider.httpx.post", post)
    suggestions = search_instagram_accounts(
        company_name="Acme Systems",
        website="https://acme.example",
        location={"city": "Pune", "country": "India"},
    )

    assert seen["url"] == "https://api.exa.ai/search"
    assert seen["headers"] == {"x-api-key": "test-exa-key"}
    assert "Acme Systems" in seen["payload"]["query"]
    assert "acme.example" in seen["payload"]["query"]
    assert "Pune, India" in seen["payload"]["query"]
    assert suggestions == [{
        "username": "acme_official",
        "profile_url": "https://www.instagram.com/acme_official/",
        "title": "Acme",
        "evidence": "Official account",
    }, {
        "username": "acme_fanpage",
        "profile_url": "https://www.instagram.com/acme_fanpage/",
        "title": "Fan page",
        "evidence": "",
    }]


def test_exa_custom_query_template_preserves_api_key_header(monkeypatch):
    seen = {}

    def post(url, *, headers, json, timeout):
        seen.update(headers=headers, payload=json)
        return httpx.Response(200, json={"results": []})

    monkeypatch.setattr("app.modules.competitors.discovery_provider.httpx.post", post)
    adapter = ExaDiscoveryAdapter(SecretStr("test-exa-key"))
    adapter.discover_tier(
        DiscoveryTierRequest(
            seed_company_name="Acme Systems",
            seed_website=None,
            industry="Consulting",
            description=None,
            offerings=["Strategy"],
            geography={"city": "Pune", "state": "Maharashtra", "country": "India"},
            tier="CITY",
            permitted_sources={"categories": ["websites"]},
            selected_research_focus=[],
            exa_query_template="{{company_name}} competitors in {{geography}} with {{products}} ({{tier}})",
        )
    )

    assert seen["headers"]["x-api-key"] == "test-exa-key"
    assert "same specific buyers, use cases and workflows" in seen["payload"]["query"]
    assert seen["payload"]["query"].endswith("Acme Systems competitors in Pune, Maharashtra, India with Strategy (CITY)")


def test_exa_global_tier_searches_international_markets(monkeypatch):
    seen = {}

    def post(url, *, headers, json, timeout):
        seen.update(payload=json)
        return httpx.Response(200, json={"results": []})

    monkeypatch.setattr("app.modules.competitors.discovery_provider.httpx.post", post)
    ExaDiscoveryAdapter(SecretStr("test-exa-key")).discover_tier(
        DiscoveryTierRequest(
            seed_company_name="Acme Systems", seed_website=None, industry="Software",
            description=None, offerings=["ERP"], geography={"country": "India"}, tier="GLOBAL",
            permitted_sources={"categories": ["websites"]}, selected_research_focus=[],
        )
    )

    assert "serving international markets" in seen["payload"]["query"]


@pytest.mark.parametrize(("tier", "market_quote", "expected"), [
    ("LOCAL", "On-site delivery in Pune", "DIRECT"),
    ("CITY", "On-site delivery in Pune", "DIRECT"),
    ("STATE", "Serving customers across Maharashtra", "DIRECT"),
    ("NATIONAL", "Serving customers across India", "DIRECT"),
    ("GLOBAL", "Available internationally across countries", "DIRECT"),
    ("CITY", "Serving customers across India", "POTENTIAL"),
    ("GLOBAL", "", "POTENTIAL"),
])
def test_discovery_gemini_evaluation_requires_market_evidence(monkeypatch, tier, market_quote, expected):
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setenv("DEFAULT_LLM_MODEL", "Gemini 3.1 Flash Lite")
    seen = {}

    evaluation = json.dumps({
            "classification": "DIRECT", "confidence": 0.9, "reason": "Evidence overlaps.",
            "offering_quote": "Foundry ERP suite", "buyer_quote": "For small foundries",
            "workflow_quote": "Track each casting heat", "target_workflow_quote": "Track each casting heat",
            "market_quote": market_quote,
    })

    def post(url, *, headers, json, timeout):
        seen.update(url=url, headers=headers, payload=json)
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": evaluation}]}}]},
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr("app.modules.competitors.service.httpx.post", post)
    candidate = DiscoveredCandidatePayload(
        name="Example Competitor",
        website="https://example.com",
        location={"scope_label": "City"},
        geographic_tier=tier,
        industry="Software",
        product_service_overlap=["ERP"],
        classification="POTENTIAL",
        classification_reason="Suggested by search.",
        confidence=0.0,
        uncertainty="Unverified.",
        is_simulated=False,
        evidence=[SimulatedEvidenceItem(
            "https://example.com", "https://example.com", "Example",
            f"Foundry ERP suite. For small foundries. Track each casting heat. {market_quote}", "EXA",
        )],
    )

    result = _gemini_evaluate_candidates(
        [candidate], prompt_template=None, company_name="Acme", industry="Software",
        description="Track each casting heat", offerings=["Foundry ERP"], scope="PRODUCT",
        geography={"city": "Pune", "state": "Maharashtra", "country": "India"},
    )[0]

    assert seen["url"].endswith("/models/gemini-3.1-flash-lite:generateContent")
    assert "test-gemini-key" not in seen["url"]
    assert seen["headers"]["x-goog-api-key"] == "test-gemini-key"
    assert result.classification == expected
    assert result.confidence == (0.9 if expected == "DIRECT" else 0.0)


def test_chat_configuration_uses_configured_gemini_default(monkeypatch):
    monkeypatch.setenv("DEFAULT_LLM_PROVIDER", "Gemini 3.1 Flash Lite")
    monkeypatch.setenv("DEFAULT_LLM_MODEL", "Gemini 3.1 Flash Lite")
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setenv("LLM_PROVIDER", "")
    monkeypatch.setenv("LLM_PROVIDER_API_KEY", "")

    provider, model, api_key = chat_provider_configuration(
        SimpleNamespace(
            CHAT_PROVIDER="deterministic_fake",
            CHAT_MODEL="deterministic-v1",
        )
    )

    assert provider == "gemini"
    assert model == "gemini-3.1-flash-lite"
    assert api_key.get_secret_value() == "test-gemini-key"


def test_gemini_streams_text_using_sse_and_api_key_header(monkeypatch):
    seen = []

    def respond(request):
        seen.append(request)
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=b'data: {"candidates":[{"content":{"parts":[{"text":"Gemini reply"}]}}]}\n\n',
        )

    _mock_client(monkeypatch, respond)
    provider = GeminiChatProvider(SecretStr("test-gemini-key"))
    events = list(
        provider.stream_chat(
            ChatProviderRequest(
                messages=[
                    {"role": "system", "content": "Follow the system instructions."},
                    {"role": "user", "content": "Reply briefly."},
                ],
                available_tools=(),
                model="Gemini 3.1 Flash Lite",
                timeout_seconds=10,
                max_output_tokens=32,
                response_mime_type="application/json",
            )
        )
    )

    assert [event.text for event in events if event.event_type == "delta"] == ["Gemini reply"]
    assert events[-1].event_type == "done"
    request = seen[0]
    assert request.headers["x-goog-api-key"] == "test-gemini-key"
    assert request.url.path.endswith(
        "/models/gemini-3.1-flash-lite:streamGenerateContent"
    )
    payload = json.loads(request.content)
    assert payload["systemInstruction"]["parts"][0]["text"] == "Follow the system instructions."
    assert payload["generationConfig"]["responseMimeType"] == "application/json"


def test_gemini_company_context_tool_call_round_trip_preserves_signature():
    initial = GeminiChatProvider._request_payload(
        ChatProviderRequest(
            messages=[{"role": "user", "content": "Read my selected Company Context."}],
            available_tools=("get_company_context",),
        )
    )
    declaration = initial["tools"][0]["functionDeclarations"][0]
    assert declaration["name"] == "get_company_context"
    assert initial["contents"] == [
        {
            "role": "user",
            "parts": [{"text": "Read my selected Company Context."}],
        }
    ]

    follow_up = GeminiChatProvider._request_payload(
        ChatProviderRequest(
            messages=[{"role": "user", "content": "Read my selected Company Context."}],
            available_tools=("get_company_context",),
            tool_results=[
                {
                    "status": "SUCCEEDED",
                    "tool_name": "get_company_context",
                    "tool_input": {},
                    "provider_metadata": {"thought_signature": "test-signature"},
                    "output": {"summary": {"name": "Test Company"}, "citations": []},
                }
            ],
        )
    )
    model_call, tool_response = follow_up["contents"][1:]
    assert model_call["parts"][0]["functionCall"]["name"] == "get_company_context"
    assert model_call["parts"][0]["thoughtSignature"] == "test-signature"
    assert tool_response["parts"][0]["functionResponse"]["response"]["summary"]["name"] == "Test Company"


def test_gemini_http_failure_does_not_expose_provider_body(monkeypatch):
    def respond(_request):
        return httpx.Response(403, json={"error": {"message": "test-gemini-key leaked"}})

    _mock_client(monkeypatch, respond)
    provider = GeminiChatProvider(SecretStr("test-gemini-key"))

    with pytest.raises(ProviderUnavailableError) as error:
        list(
            provider.stream_chat(
                ChatProviderRequest(
                    messages=[{"role": "user", "content": "Reply."}],
                    available_tools=(),
                    model="gemini-3.1-flash-lite",
                )
            )
        )

    assert "test-gemini-key" not in str(error.value)


def test_gemini_planner_request_includes_selected_company_context():
    captured = []

    class PlannerProvider:
        def stream_chat(self, request):
            captured.append(request)
            yield chat_providers.ChatProviderEvent(event_type="delta", text="{}")

    context = {
        "name": "Example Studio",
        "industry": "Software",
        "offerings": [{"type": "PRODUCT", "name": "Signal", "description": "Market data"}],
    }
    request = CreateResearchRequest(
        objective="Review the selected company market",
        company_context_id=uuid.uuid4(),
        research_focus=["Company overview"],
    )
    settings = SimpleNamespace(
        CHAT_PROVIDER="gemini",
        CHAT_MODEL="gemini-3.1-flash-lite",
        CHAT_REQUEST_TIMEOUT_SECONDS=10,
        CHAT_MAX_OUTPUT_TOKENS=64,
    )

    _provider_plan(
        request=request,
        provider=PlannerProvider(),
        settings=settings,
        agents=[],
        allowed_source_refs={f"context:{request.company_context_id}"},
        company_context=context,
    )

    sent = json.loads(captured[0].messages[1]["content"])
    assert sent["company_context"] == context
    assert captured[0].response_mime_type == "application/json"


def test_firecrawl_fetches_only_after_public_host_validation(monkeypatch):
    requests = []

    def resolve(host, port, *, type):
        assert host == "example.test"
        assert port == 443
        assert type == socket.SOCK_STREAM
        return [(None, None, None, None, ("93.184.216.34", port))]

    def respond(request):
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "success": True,
                "data": {
                    "markdown": "# Public page\nApproved source text.",
                    "metadata": {"title": "Public page"},
                },
            },
        )

    monkeypatch.setattr(sources.socket, "getaddrinfo", resolve)
    monkeypatch.setenv("WEBSITE_FETCH_PROVIDER", "auto")
    monkeypatch.setenv("FIRECRAWL_API_KEY", "test-firecrawl-key")
    _mock_client(monkeypatch, respond)

    result = sources.check_approved_website("https://example.test/about")

    assert result == (
        "HEALTHY",
        "FIRECRAWL",
        "Public page",
        "# Public page\nApproved source text.",
    )
    assert len(requests) == 1
    assert requests[0].url.path == "/v2/scrape"
    assert requests[0].headers["Authorization"] == "Bearer test-firecrawl-key"
    assert json.loads(requests[0].content) == {
        "url": "https://example.test/about",
        "formats": ["markdown"],
    }


def test_firecrawl_failure_is_safe_and_does_not_fall_back(monkeypatch):
    def resolve(_host, port, *, type):
        return [(None, None, None, None, ("93.184.216.34", port))]

    def respond(_request):
        return httpx.Response(401, json={"error": "test-firecrawl-key leaked"})

    monkeypatch.setattr(sources.socket, "getaddrinfo", resolve)
    monkeypatch.setenv("WEBSITE_FETCH_PROVIDER", "auto")
    monkeypatch.setenv("FIRECRAWL_API_KEY", "test-firecrawl-key")
    _mock_client(monkeypatch, respond)

    result = sources.check_approved_website("https://example.test")

    assert result == ("UNAVAILABLE", "FIRECRAWL", None, "FIRECRAWL_AUTH_FAILED")


def test_firecrawl_refuses_private_dns_results_before_provider_call(monkeypatch):
    def resolve(_host, port, *, type):
        return [(None, None, None, None, ("127.0.0.1", port))]

    def forbidden_client(**_kwargs):
        pytest.fail("A private DNS result must be rejected before Firecrawl is called")

    monkeypatch.setattr(sources.socket, "getaddrinfo", resolve)
    monkeypatch.setenv("WEBSITE_FETCH_PROVIDER", "auto")
    monkeypatch.setenv("FIRECRAWL_API_KEY", "test-firecrawl-key")
    monkeypatch.setattr(sources.httpx, "Client", forbidden_client)

    assert sources.check_approved_website("https://example.test") == (
        "ACCESS_ISSUE",
        "FIRECRAWL",
        None,
        "NON_PUBLIC_ADDRESS_BLOCKED",
    )


def test_firecrawl_and_gemini_statuses_reflect_installed_adapters(monkeypatch):
    monkeypatch.setenv("WEBSITE_FETCH_PROVIDER", "auto")
    monkeypatch.setenv("FIRECRAWL_API_KEY", "test-firecrawl-key")
    monkeypatch.setenv("DEFAULT_LLM_PROVIDER", "Gemini 3.1 Flash Lite")
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")

    providers = get_provider_availability()["providers"]

    assert providers["firecrawl"] == {"status": "CONFIGURED", "configured": True}
    assert providers["llm"]["status"] == "CONFIGURED"
    assert providers["llm"]["configured"] is True
    assert "test-gemini-key" not in str(providers)
    assert "test-firecrawl-key" not in str(providers)


def test_research_crawler_reads_only_approved_website_source(monkeypatch):
    source_id = uuid.uuid4()
    job_id = uuid.uuid4()
    iteration_id = uuid.uuid4()
    task_id = uuid.uuid4()
    owner_id = uuid.uuid4()
    calls = []

    class Tools:
        def execute(self, *, name, arguments, scope):
            calls.append((name, arguments))
            assert name == "read_approved_source"
            assert arguments == {"source_id": str(source_id)}
            return {"data": {"url": "https://example.test/approved"}}

    monkeypatch.setenv("FIRECRAWL_API_KEY", "test-firecrawl-key")
    monkeypatch.setenv("WEBSITE_FETCH_PROVIDER", "auto")
    monkeypatch.setattr(
        agents,
        "check_approved_website",
        lambda url: ("HEALTHY", "FIRECRAWL", "Approved title", "Visible source content.", None),
    )
    context = AgentExecutionContext(
        owner_user_id=owner_id,
        job=SimpleNamespace(id=job_id, company_context_id=uuid.uuid4()),
        task=SimpleNamespace(
            id=task_id,
            iteration_id=iteration_id,
            objective="Fetch the approved site.",
            permitted_sources=[f"website:{source_id}"],
            focus_areas=["Company overview"],
        ),
        scope=object(),
        tools=Tools(),
    )

    result = execute_registered_agent(
        name="crawler",
        context=context,
        db_sessionmaker=None,
    )

    assert calls
    assert result.is_simulated is False
    assert result.findings[0].source_refs == [f"website:{source_id}"]
    assert result.findings[0].evidence[0]["provider_mode"] == "FIRECRAWL"
