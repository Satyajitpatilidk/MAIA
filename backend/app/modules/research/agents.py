"""Registered research agent implementations and evidence-bound execution."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
import uuid
import json

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.db.revision13.models import ResearchFinding, ResearchJob, ResearchTask
from app.db.session import session_scope
from app.modules.integrations.instagram import (
    SOURCE_REF as INSTAGRAM_SOURCE_REF,
    InstagramIntegrationError,
    fetch_instagram_snapshot,
    get_default_instagram_connection,
)
from app.core.config import get_settings
from app.modules.companies.reader import DeterministicFakeReaderProvider
from app.modules.companies.sources import check_approved_website
from app.modules.competitors.discovery_provider import (
    DiscoveryTierRequest,
    company_website_reference,
    exa_evidence_reference,
    resolve_discovery_provider,
)
from app.modules.research.registry import AgentRegistry
from app.modules.research.tools import ResearchScope, ResearchToolRegistry, ToolFailure


class FindingDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=500)
    summary: str = Field(min_length=1, max_length=5000)
    explanation: str | None = Field(default=None, max_length=5000)
    category: str | None = Field(default=None, max_length=80)
    finding_type: str | None = Field(
        default=None,
        pattern=r"^(OBSERVED_FACT|ANALYSIS|INFERENCE|UNCERTAIN|CONFLICTING)$",
    )
    claim_key: str | None = Field(default=None, max_length=320)
    evidence: list[dict[str, Any]] = Field(default_factory=list, max_length=20)
    source_refs: list[str] = Field(default_factory=list, max_length=50)
    confidence: float | None = Field(default=None, ge=0, le=1)


class AgentResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    findings: list[FindingDraft] = Field(default_factory=list, max_length=50)
    limitations: list[str] = Field(default_factory=list, max_length=30)
    is_simulated: bool


@dataclass(frozen=True)
class AgentExecutionContext:
    owner_user_id: uuid.UUID
    job: ResearchJob
    task: ResearchTask
    scope: ResearchScope
    tools: ResearchToolRegistry


class AgentUnavailable(RuntimeError):
    pass


def execute_registered_agent(
    *,
    name: str,
    context: AgentExecutionContext,
    db_sessionmaker,
) -> AgentResult:
    handlers = {
        "reader": _reader,
        "crawler": _crawler,
        "discover": _discover,
        "instagram": _instagram,
        "synthesizer": _synthesize,
    }
    definition = AgentRegistry().get(name)
    if definition is None:
        raise AgentUnavailable("The requested agent is not registered.")
    definition.input_schema.model_validate(
        {
            "job_id": str(context.job.id),
            "iteration_id": str(context.task.iteration_id),
            "task_id": str(context.task.id),
            "objective": context.task.objective,
            "source_refs": context.task.permitted_sources or [],
            "focus_areas": context.task.focus_areas or [],
        }
    )
    handler = handlers.get(name)
    if handler is None:
        raise AgentUnavailable(f"The {name} agent adapter is not configured.")
    result = handler(context, db_sessionmaker)
    validated = definition.output_schema.model_validate(result.model_dump())
    return AgentResult.model_validate(validated.model_dump())


def _reader(context: AgentExecutionContext, db_sessionmaker) -> AgentResult:
    findings: list[FindingDraft] = []
    limitations: list[str] = []
    reader = DeterministicFakeReaderProvider()
    for source_ref in context.task.permitted_sources:
        source_type, separator, identifier = source_ref.partition(":")
        if not separator:
            raise ToolFailure("TOOL_SCOPE_DENIED", "The planned source reference is malformed.")
        if source_type == "context":
            context_data = context.tools.execute(
                name="read_selected_context",
                arguments={},
                scope=context.scope,
            )["data"]
            lines = [
                f"Company Name: {context_data['name']}",
                f"Website: {context_data['website'] or ''}",
                f"Industry: {context_data['industry'] or ''}",
                f"Description: {context_data['description'] or ''}",
            ]
            profile = context_data.get("profile") or {}
            for label, key in (
                ("Business Description", "business_description"),
                ("Mission", "mission"),
                ("Vision", "vision"),
                ("Market Positioning", "market_positioning"),
            ):
                if profile.get(key):
                    lines.append(f"{label}: {profile[key]}")
            extracted = reader.extract("\n".join(lines))
            for item in extracted:
                findings.append(
                    FindingDraft(
                        title=f"Company Context: {item.field_path}",
                        summary=str(item.proposed_value),
                        evidence=[{"source_ref": source_ref, "excerpt": item.evidence}],
                        source_refs=[source_ref],
                        confidence=item.confidence,
                    )
                )
            continue
        if source_type == "website":
            source_data = context.tools.execute(
                name="read_approved_source",
                arguments={"source_id": identifier},
                scope=context.scope,
            )["data"]
            content = source_data.get("content_text") or ""
            if not content:
                limitations.append(
                    f"Approved source {source_data['url']} has no cached content; no external fetch was performed."
                )
                continue
            extracted = reader.extract(content)
            for item in extracted:
                findings.append(
                    FindingDraft(
                        title=f"Approved source: {item.field_path}",
                        summary=str(item.proposed_value),
                        evidence=[
                            {
                                "source_ref": source_ref,
                                "url": source_data["url"],
                                "excerpt": item.evidence,
                            }
                        ],
                        source_refs=[source_ref],
                        confidence=item.confidence,
                    )
                )
            if not extracted:
                limitations.append(
                    f"No explicitly labeled facts were extracted from {source_data['url']}."
                )
            continue
        if source_type == "competitor":
            competitor_data = context.tools.execute(
                name="read_selected_competitor",
                arguments={"competitor_id": identifier},
                scope=context.scope,
            )["data"]
            details = [
                f"{key}: {value}"
                for key, value in (
                    ("Industry", competitor_data.get("industry")),
                    ("Description", competitor_data.get("description")),
                    ("Classification", competitor_data.get("classification")),
                )
                if value
            ]
            if details or competitor_data.get("profile"):
                profile_text = "; ".join(details)
                if competitor_data.get("profile"):
                    profile_text = (
                        f"{profile_text}; saved profile: "
                        f"{json.dumps(competitor_data['profile'], sort_keys=True)[:1500]}"
                    ).strip("; ")
                findings.append(
                    FindingDraft(
                        title=f"Selected competitor profile: {competitor_data['name']}",
                        summary=profile_text or "A selected competitor profile is available.",
                        evidence=[
                            {
                                "source_ref": source_ref,
                                "excerpt": "; ".join(details) or "Owner-saved competitor profile.",
                            }
                        ],
                        source_refs=[source_ref],
                        confidence=1.0,
                    )
                )
            else:
                limitations.append(
                    f"The selected competitor {competitor_data['name']} has no saved profile evidence."
                )
            continue
        raise ToolFailure("TOOL_SCOPE_DENIED", "The planned source type is not allowed.")

    if not findings and not limitations:
        limitations.append("No selected source contained readable facts for the Reader.")
    return AgentResult(findings=findings, limitations=limitations, is_simulated=True)


def _crawler(context: AgentExecutionContext, _db_sessionmaker) -> AgentResult:
    findings: list[FindingDraft] = []
    limitations: list[str] = []
    for source_ref in context.task.permitted_sources:
        source_type, separator, identifier = source_ref.partition(":")
        if not separator or source_type != "website":
            raise ToolFailure(
                "TOOL_SCOPE_DENIED",
                "The Crawler may fetch only explicitly approved website sources.",
            )
        source_data = context.tools.execute(
            name="read_approved_source",
            arguments={"source_id": identifier},
            scope=context.scope,
        )["data"]
        status, provider_mode, title, content, error = check_approved_website(
            source_data["url"]
        )
        if status not in {"HEALTHY", "PARTIAL"} or not content:
            limitations.append(
                f"Approved source {source_data['url']} could not be crawled"
                + (f" ({error})." if error else ".")
            )
            continue
        excerpt = content[:4000]
        findings.append(
            FindingDraft(
                title=f"Approved website source: {title or source_data['url']}"[:500],
                summary=content[:5000],
                finding_type="OBSERVED_FACT",
                evidence=[
                    {
                        "source_ref": source_ref,
                        "url": source_data["url"],
                        "title": title or source_data["url"],
                        "excerpt": excerpt,
                        "provider_mode": provider_mode,
                    }
                ],
                source_refs=[source_ref],
            )
        )
    if not findings and not limitations:
        limitations.append("No approved website sources were selected for crawling.")
    return AgentResult(
        findings=findings,
        limitations=limitations,
        is_simulated=False,
    )


def _discover(context: AgentExecutionContext, _db_sessionmaker) -> AgentResult:
    job_snapshot = context.job.context_snapshot or {}
    if context.job.company_context_id is not None:
        context_data = context.tools.execute(
            name="read_selected_context",
            arguments={},
            scope=context.scope,
        )["data"]
    else:
        if job_snapshot.get("entry_mode") != "standalone":
            return AgentResult(
                findings=[],
                limitations=["Discover requires a selected Company Context or standalone company details."],
                is_simulated=True,
            )
        context_data = {
            **job_snapshot,
            "products": job_snapshot.get("products") or [],
        }
    if not context_data.get("name") or not context_data.get("website"):
        return AgentResult(
            findings=[],
            limitations=["Discover requires a company name and website."],
            is_simulated=True,
        )
    scope = context.job.geographic_scope or {}
    tier = scope.get("tier")
    if not tier:
        return AgentResult(
            findings=[],
            limitations=["Competitor discovery was skipped because no geographic tier was approved."],
            is_simulated=True,
        )
    provider = resolve_discovery_provider()
    company_site_content: str | None = None
    company_site_title: str | None = None
    company_site_mode: str | None = None
    company_site_status: str | None = None
    company_site_ref: str | None = None
    if job_snapshot.get("entry_mode") == "standalone" and not provider.is_simulated:
        company_site_status, company_site_mode, company_site_title, company_site_content = (
            check_approved_website(context_data["website"])
        )
        if company_site_status == "HEALTHY" and company_site_content:
            company_site_ref = company_website_reference(context_data["website"])
    source_urls = []
    for source_ref in context.task.permitted_sources:
        source_type, _, source_id = source_ref.partition(":")
        if source_type == "website":
            source_urls.append(
                context.tools.execute(
                    name="read_approved_source",
                    arguments={"source_id": source_id},
                    scope=context.scope,
                )["data"]["url"]
            )
    website_description = (
        company_site_content[:1200]
        if company_site_content
        else context_data.get("description")
    )
    discovery = provider.discover_tier(
        DiscoveryTierRequest(
            seed_company_name=context_data["name"],
            seed_website=context_data["website"],
            industry=context_data["industry"],
            description=website_description,
            offerings=[item["name"] for item in context_data["products"]],
            geography={
                "country": scope.get("country"),
                "state": scope.get("state"),
                "city": scope.get("city"),
            },
            tier=tier,
            permitted_sources={
                "categories": [] if provider.is_simulated else ["websites"],
                "approved_urls": source_urls,
            },
            selected_research_focus=context.job.research_focus or [],
        )
    )
    findings = []
    limitations = []
    if company_site_status and company_site_status != "HEALTHY":
        limitations.append(
            f"The submitted company website could not be fetched ({company_site_status}); discovery continued using the supplied products."
        )
    if company_site_ref and company_site_content:
        findings.append(
            FindingDraft(
                title=f"Company website information: {company_site_title or context_data['name']}",
                summary=company_site_content[:5000],
                finding_type="OBSERVED_FACT",
                evidence=[
                    {
                        "source_ref": company_site_ref,
                        "url": context_data["website"],
                        "title": company_site_title or context_data["name"],
                        "excerpt": company_site_content[:4000],
                        "provider_mode": company_site_mode,
                        "access_status": "AVAILABLE",
                    }
                ],
                source_refs=[company_site_ref],
            )
        )
    for candidate in discovery.candidates:
        evidence = []
        source_refs = []
        for item in candidate.evidence:
            if discovery.is_simulated:
                source_ref = item.source_reference
            elif item.source_url:
                source_ref = exa_evidence_reference(item.source_url)
            else:
                continue
            source_refs.append(source_ref)
            evidence_item = {
                "source_ref": source_ref,
                "title": item.title,
                "excerpt": item.excerpt,
                "provider_mode": item.provider_mode,
            }
            if not discovery.is_simulated:
                evidence_item.update(
                    {
                        "url": item.source_url,
                        "access_status": "NOT_CHECKED",
                        "access_limitation": (
                            "Suggested by Exa; the source page was not fetched or independently verified."
                        ),
                    }
                )
            evidence.append(evidence_item)
        title_prefix = "[MOCK / SIMULATED] " if discovery.is_simulated else ""
        findings.append(
            FindingDraft(
                title=f"{title_prefix}Discovery candidate: {candidate.name}",
                summary=candidate.classification_reason,
                explanation=candidate.uncertainty,
                finding_type="UNCERTAIN",
                evidence=evidence,
                source_refs=source_refs,
                confidence=candidate.confidence,
            )
        )
    return AgentResult(
        findings=findings,
        limitations=limitations + (
            [
                "Competitor Discovery ran in deterministic mock mode; candidate names and evidence are synthetic."
            ]
            if discovery.is_simulated
            else [
                "Exa results are public-web suggestions; verify competitor relevance and source pages before relying on them."
            ]
        ),
        is_simulated=discovery.is_simulated,
    )


def _instagram(context: AgentExecutionContext, db_sessionmaker) -> AgentResult:
    if context.task.permitted_sources != [INSTAGRAM_SOURCE_REF]:
        raise ToolFailure(
            "TOOL_SCOPE_DENIED",
            "Instagram execution requires the approved shared-account source.",
        )
    with session_scope(db_sessionmaker) as db:
        connection = get_default_instagram_connection(db)
    if connection is None:
        raise AgentUnavailable("No enabled, verified shared Instagram connection is selected.")
    try:
        snapshot = fetch_instagram_snapshot(connection, get_settings(), media_limit=12)
    except InstagramIntegrationError as exc:
        raise AgentUnavailable(str(exc)) from None

    username = str(snapshot.profile.get("username") or connection.config.get("username") or "connected account")
    profile_facts = [
        f"{label}: {snapshot.profile[key]}"
        for label, key in (
            ("account type", "account_type"),
            ("followers", "followers_count"),
            ("following", "follows_count"),
            ("published media", "media_count"),
        )
        if snapshot.profile.get(key) is not None
    ]
    findings: list[FindingDraft] = []
    if profile_facts:
        excerpt = f"Instagram profile @{username}; " + "; ".join(profile_facts)
        findings.append(
            FindingDraft(
                title=f"Instagram profile: @{username}",
                summary=excerpt,
                category="social_media_strategy",
                finding_type="OBSERVED_FACT",
                evidence=[{"source_ref": INSTAGRAM_SOURCE_REF, "title": f"Instagram profile @{username}", "excerpt": excerpt}],
                source_refs=[INSTAGRAM_SOURCE_REF],
                confidence=1.0,
            )
        )

    for item in snapshot.media:
        media_id = str(item.get("id") or "")
        media_type = str(item.get("media_type") or "unknown")
        timestamp = str(item.get("timestamp") or "date not provided")
        counters = [
            f"{label}={item[key]}"
            for label, key in (("likes", "like_count"), ("comments", "comments_count"))
            if item.get(key) is not None
        ]
        caption = str(item.get("caption") or "").strip()
        excerpt_parts = [f"Media {media_id} ({media_type}) published {timestamp}"]
        if counters:
            excerpt_parts.append(", ".join(counters))
        if caption:
            excerpt_parts.append(f"Caption: {caption[:800]}")
        excerpt = "; ".join(excerpt_parts)[:4000]
        evidence: dict[str, Any] = {
            "source_ref": INSTAGRAM_SOURCE_REF,
            "title": f"Instagram media {media_id}"[:500],
            "excerpt": excerpt,
        }
        permalink = item.get("permalink")
        if isinstance(permalink, str) and permalink.startswith("https://www.instagram.com/"):
            evidence["permalink"] = permalink[:2000]
        findings.append(
            FindingDraft(
                title=f"Recent Instagram {media_type.lower()} post",
                summary=excerpt,
                category="content_strategy",
                finding_type="OBSERVED_FACT",
                evidence=[evidence],
                source_refs=[INSTAGRAM_SOURCE_REF],
                confidence=1.0,
            )
        )

    for metric, value in snapshot.insights.items():
        excerpt = f"Instagram account insight {metric}: {value}"
        findings.append(
            FindingDraft(
                title=f"Instagram account insight: {metric}",
                summary=excerpt,
                category="social_media_strategy",
                finding_type="OBSERVED_FACT",
                evidence=[{"source_ref": INSTAGRAM_SOURCE_REF, "title": metric, "excerpt": excerpt}],
                source_refs=[INSTAGRAM_SOURCE_REF],
                confidence=1.0,
            )
        )

    limitations = [
        "Only the 12 most recent media items and account-level insights were read; no Instagram content was changed."
    ]
    if not snapshot.insights:
        limitations.append("Meta returned no account insight metrics for the connected account and current reporting period.")
    if not findings:
        limitations.append("The connected account returned no profile, media, or insight facts.")
    return AgentResult(findings=findings, limitations=limitations, is_simulated=False)


def _synthesize(context: AgentExecutionContext, db_sessionmaker) -> AgentResult:
    with session_scope(db_sessionmaker) as db:
        findings = db.scalars(
            select(ResearchFinding)
            .where(
                ResearchFinding.owner_user_id == context.owner_user_id,
                ResearchFinding.research_job_id == context.job.id,
                ResearchFinding.iteration_id == context.task.iteration_id,
                ResearchFinding.task_id != context.task.id,
            )
            .order_by(ResearchFinding.created_at, ResearchFinding.id)
            .limit(100)
        ).all()
        if not findings:
            return AgentResult(
                findings=[
                    FindingDraft(
                        title="Research synthesis",
                        summary=(
                            "No source-backed findings were produced. Check that selected approved sources "
                            "have readable content, or adjust the research scope."
                        ),
                        evidence=[],
                        source_refs=[],
                    )
                ],
                limitations=["No findings were available to synthesize."],
                is_simulated=True,
            )

        summaries = [item.summary for item in findings]
        source_refs = list(
            dict.fromkeys(source_ref for item in findings for source_ref in item.source_refs)
        )
        simulated = any(item.is_simulated for item in findings)
        heading = "[DETERMINISTIC MOCK SYNTHESIS] " if simulated else "[SYNTHESIS] "
        summary = heading + f"{len(findings)} finding(s) are available for review. " + " ".join(summaries)
        evidence = [
            evidence_item
            for item in findings
            for evidence_item in (item.evidence or [])
        ][:20]
    return AgentResult(
        findings=[
            FindingDraft(
                title="Research synthesis",
                summary=summary[:5000],
                evidence=evidence,
                source_refs=source_refs,
            )
        ],
        limitations=[],
        is_simulated=simulated,
    )
