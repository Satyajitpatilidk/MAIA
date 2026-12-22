"""Provider-independent Competitor Discovery contract, availability status, and deterministic mock adapter."""
from __future__ import annotations

import hashlib
from ipaddress import ip_address
import re
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol
from urllib.parse import urlsplit

import httpx
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.modules.identity.keyring import runtime_keys
from app.core.config import ROOT_DIR


GEOGRAPHIC_TIERS = ("LOCAL", "CITY", "STATE", "NATIONAL", "GLOBAL")
CLASSIFICATIONS = ("DIRECT", "INDIRECT", "POTENTIAL")

RESEARCH_FOCUS_CATALOG: tuple[dict[str, str], ...] = (
    {"key": "Company overview", "label": "Company overview", "description": "Core identity, leadership, history, and mission."},
    {"key": "Business model", "label": "Business model", "description": "Revenue streams, delivery approach, and customer segments."},
    {"key": "Products and Services", "label": "Products and Services", "description": "Catalog, key features, and service offerings."},
    {"key": "Pricing and Offers", "label": "Pricing and Offers", "description": "Packaging, tiers, promotions, and pricing positioning."},
    {"key": "Market positioning", "label": "Market positioning", "description": "Value proposition, differentiation, and brand stance."},
    {"key": "Marketing strategy", "label": "Marketing strategy", "description": "Acquisition channels, campaigns, and funnel tactics."},
    {"key": "Social media strategy", "label": "Social media strategy", "description": "Channel presence, cadence, and audience engagement."},
    {"key": "Content patterns", "label": "Content patterns", "description": "Messaging themes, formats, and publishing style."},
    {"key": "Target audience", "label": "Target audience", "description": "Buyer personas, verticals, and geographic reach."},
    {"key": "Strengths and weaknesses", "label": "Strengths and weaknesses", "description": "Observed competitive advantages and gaps."},
)


class ProviderNotConfiguredError(RuntimeError):
    """Raised when a live provider adapter is invoked without required credentials."""

    def __init__(self, provider: str, message: str) -> None:
        super().__init__(message)
        self.provider = provider
        self.code = "PROVIDER_NOT_CONFIGURED"


class ProviderUnavailableError(RuntimeError):
    """Raised when an external discovery provider fails transiently."""

    def __init__(self, provider: str, message: str) -> None:
        super().__init__(message)
        self.provider = provider
        self.code = "PROVIDER_UNAVAILABLE"


@dataclass(frozen=True)
class SimulatedEvidenceItem:
    source_reference: str
    source_url: str | None
    title: str
    excerpt: str
    provider_mode: str


@dataclass(frozen=True)
class DiscoveredCandidatePayload:
    name: str
    website: str | None
    location: dict[str, str | None]
    geographic_tier: str
    industry: str | None
    product_service_overlap: list[str]
    classification: str
    classification_reason: str
    confidence: float
    uncertainty: str
    is_simulated: bool
    evidence: list[SimulatedEvidenceItem] = field(default_factory=list)


@dataclass(frozen=True)
class DiscoveryTierRequest:
    seed_company_name: str
    seed_website: str | None
    industry: str | None
    description: str | None
    offerings: list[str]
    geography: dict[str, Any]
    tier: str
    permitted_sources: dict[str, Any]
    selected_research_focus: list[str]
    exa_query_template: str | None = None
    result_limit: int = 5
    offering_details: str = ""
    scope: str = "COMPANY"


@dataclass(frozen=True)
class DiscoveryTierResult:
    tier: str
    provider_mode: str
    is_simulated: bool
    candidates: list[DiscoveredCandidatePayload]
    suggested_focus_areas: list[dict[str, str]]
    usage_metadata: dict[str, Any]


class CompetitorDiscoveryProvider(Protocol):
    """Provider-neutral interface for tier-scoped competitor discovery."""

    provider_mode: str
    is_simulated: bool

    def discover_tier(self, request: DiscoveryTierRequest) -> DiscoveryTierResult: ...


def directory_name(title: str, host: str) -> str:
    """Prefer an explicit matching brand segment and preserve the page title as evidence."""
    parts = re.split(r"\s+[|\-\u2013\u2014]\s+|\s*\|\s*", title.strip())
    labels = {re.sub(r"[^a-z0-9]", "", label.lower()) for label in host.split(".")[:-1]
              if len(label) > 2 and label.lower() != "www"}
    for part in reversed(parts):
        if re.sub(r"[^a-z0-9]", "", part.lower()) in labels:
            return part.strip()
    if len(parts) > 1 or len(title) > 65 or re.search(r"\b(?:case study|product brochure|pricing|homepage)\b", title, re.I):
        return host
    return title.strip() or host


class DiscoverySettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(ROOT_DIR / ".env", ROOT_DIR / ".env.discovery.local"),
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,
    )

    DISCOVERY_PROVIDER: Literal["mock", "exa"] = "mock"
    WEBSITE_FETCH_PROVIDER: Literal["auto", "safe_http", "firecrawl"] = "auto"
    EXA_API_KEY: SecretStr = SecretStr("")
    FIRECRAWL_API_KEY: SecretStr = SecretStr("")
    LLM_PROVIDER_API_KEY: SecretStr = SecretStr("")
    OPENAI_API_KEY: SecretStr = SecretStr("")
    GEMINI_API_KEY: SecretStr = SecretStr("")
    ANTHROPIC_API_KEY: SecretStr = SecretStr("")
    LLM_PROVIDER: str = ""
    LLM_MODEL: str = ""
    DEFAULT_LLM_PROVIDER: str = ""
    DEFAULT_LLM_MODEL: str = ""


def get_provider_availability() -> dict[str, Any]:
    """Report provider readiness without ever returning secret values."""
    settings = runtime_keys(DiscoverySettings())
    exa_configured = bool(settings.EXA_API_KEY.get_secret_value().strip())
    firecrawl_key_set = bool(settings.FIRECRAWL_API_KEY.get_secret_value().strip())
    firecrawl_selected = settings.WEBSITE_FETCH_PROVIDER != "safe_http"
    firecrawl_ready = firecrawl_key_set and firecrawl_selected
    llm_provider = (
        settings.DEFAULT_LLM_PROVIDER.strip()
        or settings.LLM_PROVIDER.strip()
        or None
    )
    llm_model = (
        settings.DEFAULT_LLM_MODEL.strip()
        or settings.LLM_MODEL.strip()
        or None
    )
    llm_key_set = any(
        key.get_secret_value().strip()
        for key in (settings.LLM_PROVIDER_API_KEY, settings.GEMINI_API_KEY)
    )
    llm_ready = bool(llm_provider and llm_key_set and _is_gemini_provider_name(llm_provider))
    live = settings.DISCOVERY_PROVIDER == "exa"
    notice = "Simulated discovery is selected."
    if live:
        notice = (
            "Exa is configured for public company searches. Results require review."
            if exa_configured else "Exa is selected. Configure its API key before running discovery."
        )

    return {
        "active_discovery_mode": "LIVE" if live else "MOCK",
        "is_simulated_default": not live,
        "notice": notice,

        "providers": {
            "mock_discovery": {"status": "AVAILABLE", "configured": True, "is_simulated": True},
            "exa": {"status": "CONFIGURED" if exa_configured else "NOT_CONFIGURED", "configured": exa_configured},
            "firecrawl": {
                "status": "CONFIGURED" if firecrawl_ready else (
                    "NOT_CONFIGURED" if not firecrawl_key_set else "DISABLED"
                ),
                "configured": firecrawl_ready,
            },
            "meta_instagram": {"status": "NOT_CONFIGURED", "configured": False},
            "llm": {
                "status": "CONFIGURED" if llm_ready else (
                    "NOT_CONFIGURED" if not llm_provider or not llm_key_set else "UNAVAILABLE"
                ),
                "configured": llm_ready,
                "default_provider": llm_provider,
                "default_model": llm_model,
            },
        },
    }


def _is_gemini_provider_name(value: str) -> bool:
    normalized = value.strip().casefold()
    return normalized == "gemini" or normalized.startswith(("gemini ", "gemini-"))


def discovery_market(tier: str, geography: dict[str, Any]) -> tuple[str, str]:
    fields = {
        "LOCAL": ("city", "state", "country"),
        "CITY": ("city", "state", "country"),
        "STATE": ("state", "country"),
        "NATIONAL": ("country",),
        "GLOBAL": (),
    }[tier]
    if not fields:
        return "international markets", ""
    values = [str(geography.get(field) or "").strip()[:100] for field in fields]
    return ", ".join(filter(None, values)), values[0]


class ExaDiscoveryAdapter:
    """Find candidate company sites through Exa's public search API."""

    provider_mode = "EXA"
    is_simulated = False
    _SEARCH_URL = "https://api.exa.ai/search"
    _MAX_RESULTS = 8

    def __init__(self, api_key: SecretStr):
        self._api_key = api_key

    def discover_tier(self, request: DiscoveryTierRequest) -> DiscoveryTierResult:
        key = self._api_key.get_secret_value().strip()
        if not key:
            raise ProviderNotConfiguredError(
                "exa", "EXA_API_KEY is required for live discovery.",
            )
        if "websites" not in (request.permitted_sources.get("categories") or []):
            raise ValueError("Select websites as a permitted source to run public Exa discovery.")

        area, _ = discovery_market(request.tier, request.geography)
        query = f"Compare offerings with {request.seed_company_name}"
        if request.industry:
            query += f" in the {request.industry} industry"
        if area:
            query += f" serving {area}"
        if request.offerings:
            products = ", ".join(item.strip()[:80] for item in request.offerings[:4] if item.strip())
            if products:
                query += f"; similar products or services: {products}"
        website_host = public_hostname(request.seed_website)
        if website_host:
            query += f"; company website {website_host}"
        if request.description:
            query += f"; company overview {request.description[:240]}"
        if request.exa_query_template:
            substitutions = {
                "company_name": request.seed_company_name, "industry": request.industry or "",
                "geography": area or request.tier, "products": ", ".join(request.offerings),
                "website": website_host or "", "description": request.description or "",
                "tier": request.tier,
            }
            query = request.exa_query_template
            for placeholder, value in substitutions.items():
                query = query.replace("{{" + placeholder + "}}", value)
        target = request.offering_details[:460]
        if not target:
            target = " | ".join(filter(None, [", ".join(request.offerings)[:140], (request.description or "")[:320]]))
        scope = "selected products" if request.scope == "PRODUCT" else "company offerings"
        query = (
            f"Find named competing offerings serving {area or request.tier} ({request.tier}). "
            f"Compare {scope}: {target}. "
            "Prioritize the same specific buyers, use cases and workflows. "
            "Return official product pages or customer cases that show the offering and where buyers can get it. "
            "Exclude generic industry matches and service-only firms when comparing a product. "
            f"{query}"
        )[:1200]

        try:
            response = httpx.post(
                self._SEARCH_URL,
                headers={"x-api-key": key},
                json={"query": query, "type": "auto",
                      "numResults": min(25, max(self._MAX_RESULTS, request.result_limit)), "contents": {"highlights": True}},
                timeout=15,
            )
        except httpx.RequestError:
            raise ProviderUnavailableError("exa", "Could not reach Exa search.") from None
        if response.status_code in {401, 403}:
            raise ProviderUnavailableError("exa", "Exa rejected the configured API key.")
        if not response.is_success:
            raise ProviderUnavailableError("exa", f"Exa search failed (HTTP {response.status_code}).")
        try:
            payload = response.json()
            results = payload["results"]
            if not isinstance(results, list):
                raise TypeError
        except (ValueError, KeyError, TypeError):
            raise ProviderUnavailableError("exa", "Exa returned an invalid search response.") from None

        seen = {public_hostname(request.seed_website)}
        candidates = []
        for result in results[:min(25, max(self._MAX_RESULTS, request.result_limit))]:
            if not isinstance(result, dict):
                continue
            url = result.get("url")
            host = public_hostname(url)
            if not host or host in seen:
                continue
            seen.add(host)
            title = result.get("title")
            page_title = title.strip() if isinstance(title, str) else ""
            name = directory_name(page_title, host)
            highlights = result.get("highlights")
            excerpt = "\n".join(
                item.strip() for item in highlights if isinstance(item, str) and item.strip()
            ) if isinstance(highlights, list) else ""
            candidates.append(DiscoveredCandidatePayload(
                name=name[:240], website=url, location={"scope_label": request.tier.title()},
                geographic_tier=request.tier, industry=request.industry,
                product_service_overlap=[],
                classification="POTENTIAL", classification_reason="Suggested by Exa public company search.",
                confidence=0.0, uncertainty="Competitor overlap and location have not been verified.",
                is_simulated=False, evidence=[SimulatedEvidenceItem(
                    source_reference=url, source_url=url, title=(page_title or name)[:500], excerpt=excerpt[:2000],
                    provider_mode=self.provider_mode,
                )],
            ))
        return DiscoveryTierResult(
            tier=request.tier, provider_mode=self.provider_mode, is_simulated=False,
            candidates=candidates, suggested_focus_areas=[],
            usage_metadata={"provider_mode": self.provider_mode, "is_simulated": False, "api_calls": 1},
        )


def search_instagram_accounts(
    *, company_name: str, website: str | None = None, location: dict[str, Any] | None = None,
    result_limit: int = 5,
) -> list[dict[str, str]]:
    """Suggest public Instagram profile URLs from Exa results; suggestions are never auto-approved."""
    settings = runtime_keys(DiscoverySettings())
    key = settings.EXA_API_KEY.get_secret_value().strip()
    if not key:
        raise ProviderNotConfiguredError("exa", "EXA_API_KEY is required to search for Instagram accounts.")

    location_text = ", ".join(
        str((location or {}).get(field) or "").strip()
        for field in ("city", "state", "country")
        if (location or {}).get(field)
    )
    host = public_hostname(website)
    query = f'Find the official Instagram profile for the company "{company_name.strip()}"'
    if host:
        query += f" whose website is {host}"
    if location_text:
        query += f" located in {location_text}"
    query += ". Return Instagram profile pages, not posts, reels, or fan accounts."

    try:
        response = httpx.post(
            ExaDiscoveryAdapter._SEARCH_URL,
            headers={"x-api-key": key},
            json={"query": query[:1000], "type": "auto", "numResults": min(max(result_limit, 1), 10), "contents": {"highlights": True}},
            timeout=15,
        )
    except httpx.RequestError:
        raise ProviderUnavailableError("exa", "Could not reach public Instagram account search.") from None
    if response.status_code in {401, 403}:
        raise ProviderUnavailableError("exa", "Exa rejected the configured API key.")
    if not response.is_success:
        raise ProviderUnavailableError("exa", f"Public Instagram account search failed (HTTP {response.status_code}).")
    try:
        results = response.json()["results"]
        if not isinstance(results, list):
            raise TypeError
    except (ValueError, KeyError, TypeError):
        raise ProviderUnavailableError("exa", "Exa returned an invalid Instagram account search response.") from None

    blocked_paths = {"accounts", "explore", "p", "reel", "reels", "stories", "direct", "challenge", "about"}
    suggestions: list[dict[str, str]] = []
    seen: set[str] = set()
    for result in results:
        if not isinstance(result, dict):
            continue
        url = result.get("url")
        if not isinstance(url, str):
            continue
        try:
            parsed = urlsplit(url)
        except ValueError:
            continue
        if parsed.scheme not in {"https", "http"} or parsed.hostname not in {"instagram.com", "www.instagram.com"}:
            continue
        path_parts = [part for part in parsed.path.split("/") if part]
        if len(path_parts) != 1:
            continue
        username = path_parts[0].removeprefix("@").strip()
        if username.casefold() in blocked_paths or not re.fullmatch(r"[A-Za-z0-9._]{1,30}", username):
            continue
        if username.casefold() in seen:
            continue
        seen.add(username.casefold())
        highlights = result.get("highlights")
        excerpt = " ".join(
            item.strip() for item in highlights if isinstance(item, str) and item.strip()
        ) if isinstance(highlights, list) else ""
        suggestions.append({
            "username": username,
            "profile_url": f"https://www.instagram.com/{username}/",
            "title": str(result.get("title") or username)[:240],
            "evidence": excerpt[:1200],
        })
        if len(suggestions) >= min(max(result_limit, 1), 10):
            break
    return suggestions


def public_hostname(url: object) -> str | None:
    if not isinstance(url, str) or len(url) > 1000:
        return None
    try:
        parsed = urlsplit(url)
        host = (parsed.hostname or "").rstrip(".").removeprefix("www.")
    except ValueError:
        return None
    if parsed.scheme not in {"http", "https"} or parsed.username or parsed.password:
        return None
    if "." not in host or host.endswith((".localhost", ".local", ".test", ".invalid")):
        return None
    try:
        ip_address(host)
    except ValueError:
        return host
    return None


def resolve_discovery_provider(mode: str | None = None) -> CompetitorDiscoveryProvider:
    settings = runtime_keys(DiscoverySettings())
    if (mode or settings.DISCOVERY_PROVIDER).casefold() == "exa":
        return ExaDiscoveryAdapter(settings.EXA_API_KEY)
    return DeterministicMockDiscoveryProvider()


def exa_evidence_reference(url: str) -> str:
    return f"exa:{hashlib.sha256(url.encode('utf-8')).hexdigest()}"


def company_website_reference(url: str) -> str:
    return f"company_site:{hashlib.sha256(url.encode('utf-8')).hexdigest()}"


def is_exa_evidence_reference(value: str) -> bool:
    return re.fullmatch(r"exa:[0-9a-f]{64}", value) is not None


def is_company_website_reference(value: str) -> bool:
    return re.fullmatch(r"company_site:[0-9a-f]{64}", value) is not None


class FirecrawlDiscoveryAdapter:
    """Live Firecrawl source-verification boundary (requires owner-supplied FIRECRAWL_API_KEY)."""

    provider_mode = "FIRECRAWL"
    is_simulated = False

    def verify_configured(self) -> None:
        if not runtime_keys(DiscoverySettings()).FIRECRAWL_API_KEY.get_secret_value().strip():
            raise ProviderNotConfiguredError(
                "firecrawl",
                "FIRECRAWL_API_KEY is not configured. Crawl operations remain disabled until configured and URL-approved.",
            )


def _slug(value: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", value.casefold()).strip("-")
    return cleaned or "company"


class DeterministicMockDiscoveryProvider:
    """Explicit deterministic mock discovery provider for credential-free development and tests.

    Never claims live external sources or invents real-world citations.
    """

    provider_mode = "MOCK"
    is_simulated = True

    _TIER_SPECS: dict[str, list[dict[str, Any]]] = {
        "LOCAL": [
            {
                "suffix": "Local Direct Studio",
                "classification": "DIRECT",
                "confidence": 0.78,
                "overlap_suffix": "Neighborhood delivery & direct service match",
                "uncertainty": "[MOCK/SIMULATED] Confidence reflects synthetic rule matching; live local verification not run.",
            },
            {
                "suffix": "District Advisory Partners",
                "classification": "INDIRECT",
                "confidence": 0.64,
                "overlap_suffix": "Adjacent local consulting",
                "uncertainty": "[MOCK/SIMULATED] Overlap inferred from seed industry only.",
            },
        ],
        "CITY": [
            {
                "suffix": "Metro Solutions Group",
                "classification": "DIRECT",
                "confidence": 0.82,
                "overlap_suffix": "City-wide core product overlap",
                "uncertainty": "[MOCK/SIMULATED] City footprint has not been crawled or verified externally.",
            },
            {
                "suffix": "Civic Digital Collective",
                "classification": "POTENTIAL",
                "confidence": 0.56,
                "overlap_suffix": "Emerging city-level buyer overlap",
                "uncertainty": "[MOCK/SIMULATED] Potential overlap requires user review before directory approval.",
            },
        ],
        "STATE": [
            {
                "suffix": "Regional Benchmark Corp",
                "classification": "DIRECT",
                "confidence": 0.79,
                "overlap_suffix": "State-wide regional market overlap",
                "uncertainty": "[MOCK/SIMULATED] Simulated regional candidate; pricing and coverage unverified.",
            },
            {
                "suffix": "Statewide Commerce Guild",
                "classification": "INDIRECT",
                "confidence": 0.61,
                "overlap_suffix": "Substitutable regional offering",
                "uncertainty": "[MOCK/SIMULATED] Simulated indirect competitor.",
            },
        ],
        "NATIONAL": [
            {
                "suffix": "National Vanguard Labs",
                "classification": "DIRECT",
                "confidence": 0.85,
                "overlap_suffix": "National flagship product overlap",
                "uncertainty": "[MOCK/SIMULATED] Simulated national benchmark; no live Exa/Firecrawl crawl executed.",
            },
            {
                "suffix": "Apex Enterprise Holdings",
                "classification": "INDIRECT",
                "confidence": 0.68,
                "overlap_suffix": "Enterprise adjacent suite",
                "uncertainty": "[MOCK/SIMULATED] Simulated national indirect competitor.",
            },
        ],
        "GLOBAL": [
            {
                "suffix": "Global Horizon Platform",
                "classification": "DIRECT",
                "confidence": 0.81,
                "overlap_suffix": "International category overlap",
                "uncertainty": "[MOCK/SIMULATED] Simulated global candidate; international presence not externally verified.",
            },
            {
                "suffix": "Worldwide Nexus Systems",
                "classification": "POTENTIAL",
                "confidence": 0.54,
                "overlap_suffix": "Cross-border emerging entrant",
                "uncertainty": "[MOCK/SIMULATED] Simulated potential global competitor.",
            },
        ],
    }

    def discover_tier(self, request: DiscoveryTierRequest) -> DiscoveryTierResult:
        tier = request.tier.upper()
        if tier not in self._TIER_SPECS:
            raise ValueError(f"Unsupported geographic tier: {request.tier}")

        base_name = request.seed_company_name.strip()
        base_slug = _slug(base_name)
        industry = request.industry or "General Market"
        city = (request.geography.get("city") or "").strip() or None
        state = (request.geography.get("state") or "").strip() or None
        country = (request.geography.get("country") or "").strip() or None

        permitted_cats = list(request.permitted_sources.get("categories") or [])
        selected_urls = list(request.permitted_sources.get("approved_urls") or [])
        selected_docs = list(request.permitted_sources.get("document_ids") or [])
        selected_ig = list(request.permitted_sources.get("instagram_handles") or [])

        candidates: list[DiscoveredCandidatePayload] = []
        for idx, spec in enumerate(self._TIER_SPECS[tier], start=1):
            candidate_name = f"{base_name.split()[0]} {spec['suffix']} ({tier.title()})"
            candidate_slug = f"{base_slug}-{tier.lower()}-{idx}"
            # RFC 2606 reserved .example domain — clearly synthetic, never a live external website claim.
            website = f"https://{candidate_slug}.example"
            location = {
                "city": city if tier in {"LOCAL", "CITY"} else None,
                "state": state if tier in {"LOCAL", "CITY", "STATE"} else None,
                "country": country if tier != "GLOBAL" else "International",
                "scope_label": tier.title(),
            }
            overlaps = list(request.offerings) if request.offerings else [spec["overlap_suffix"]]

            source_summary_parts = []
            if permitted_cats:
                source_summary_parts.append(f"categories={', '.join(permitted_cats)}")
            if selected_urls:
                source_summary_parts.append(f"approved_urls={len(selected_urls)}")
            if selected_docs:
                source_summary_parts.append(f"documents={len(selected_docs)}")
            if selected_ig:
                source_summary_parts.append(f"instagram={len(selected_ig)}")
            scope_note = "; ".join(source_summary_parts) or "seed company profile only"

            reason = (
                f"[MOCK / SIMULATED] Classified as {spec['classification']} for {base_name} "
                f"in {tier} tier ({industry}) using {scope_note}."
            )
            evidence = [
                SimulatedEvidenceItem(
                    source_reference=f"mock://discovery/{tier.lower()}/{candidate_slug}",
                    source_url=None,
                    title=f"[MOCK / SIMULATED] Tier {tier.title()} Candidate Match #{idx}",
                    excerpt=(
                        f"[SIMULATED] Deterministic mock discovery signal for '{candidate_name}' "
                        f"matching seed '{base_name}' within {tier} geography. No live web crawl was performed."
                    ),
                    provider_mode="MOCK",
                )
            ]
            candidates.append(
                DiscoveredCandidatePayload(
                    name=candidate_name,
                    website=website,
                    location=location,
                    geographic_tier=tier,
                    industry=industry,
                    product_service_overlap=overlaps,
                    classification=spec["classification"],
                    classification_reason=reason,
                    confidence=spec["confidence"],
                    uncertainty=spec["uncertainty"],
                    is_simulated=True,
                    evidence=evidence,
                )
            )

        selected_set = set(request.selected_research_focus)
        suggested_focus: list[dict[str, str]] = []
        for candidate_focus in ("Pricing and Offers", "Content patterns", "Strengths and weaknesses"):
            if candidate_focus not in selected_set:
                suggested_focus.append(
                    {
                        "area": candidate_focus,
                        "status": "PENDING",
                        "reason": (
                            f"[MOCK / SIMULATED] Recommended additional research area for {base_name}; "
                            "user approval is required before expanding scope."
                        ),
                    }
                )

        return DiscoveryTierResult(
            tier=tier,
            provider_mode="MOCK",
            is_simulated=True,
            candidates=candidates,
            suggested_focus_areas=suggested_focus,
            usage_metadata={
                "provider_mode": "MOCK",
                "is_simulated": True,
                "api_calls": 0,
                "note": "Deterministic mock provider; zero external API calls performed.",
            },
        )
