"""Registered research agent implementations and evidence-bound execution."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
import uuid
import json
import re

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select

from app.db.revision13.models import ResearchFinding, ResearchJob, ResearchTask
from app.db.session import session_scope
from app.modules.integrations.instagram import (
    SOURCE_REF as INSTAGRAM_SOURCE_REF,
    InstagramIntegrationError,
    fetch_instagram_business_discovery,
    fetch_instagram_snapshot,
    has_static_instagram_credentials,
    instagram_connection_required_message,
)
from app.core.config import get_settings
from app.modules.chat.providers import (
    ChatProviderRequest,
    ProviderNotConfiguredError,
    ProviderUnavailableError,
    chat_provider_configuration,
    resolve_chat_provider,
)
from app.modules.companies.reader import DeterministicFakeReaderProvider
from app.modules.companies.sources import check_approved_website
from app.modules.companies.evidence import fresh_page
from app.modules.competitors.discovery_provider import (
    DiscoveryTierRequest,
    company_website_reference,
    exa_evidence_reference,
    resolve_discovery_provider,
)
from app.modules.research.registry import AgentRegistry
from app.modules.research.social_posts import (
    POST_ANALYST,
    POST_ANALYST_PROMPT,
    POST_SAMPLE_LIMIT,
    InstagramReviewPost,
    InstagramReviewSnapshot,
    PostAnalysis,
    PostAnalysisReport,
    build_post_sample_report,
    classify_instagram_post,
    ground_post_analysis,
    instagram_post_evidence,
    instagram_post_permalink,
    publication_time,
)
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
    instagram_snapshot: InstagramReviewSnapshot | None = None
    post_analysis_report: PostAnalysisReport | None = None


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
    from app.modules.research.reddit import run as reddit_run
    handlers = {
        "reddit": reddit_run,
        "reader": _reader,
        "crawler": _crawler,
        "discover": _discover,
        "instagram": _instagram,
        POST_ANALYST: _social_post_analyst,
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
        if not separator or source_type not in {"website", "competitor"}:
            if separator and source_type == "competitor_url":
                continue
            raise ToolFailure(
                "TOOL_SCOPE_DENIED",
                "The Crawler may fetch only explicitly approved website sources or competitor URLs.",
            )
        if source_type == "website":
            source_data = context.tools.execute(
                name="read_approved_source",
                arguments={"source_id": identifier},
                scope=context.scope,
            )["data"]
            approved_urls = [source_data]
            label = "Approved website source"
        else:
            approved_urls = context.tools.execute(
                name="list_approved_competitor_urls",
                arguments={"competitor_id": identifier},
                scope=context.scope,
            )["data"]["urls"]
            label = "Approved competitor website"
            if not approved_urls:
                limitations.append("No crawl URLs are approved for the selected competitor. Approve a URL in its profile first.")
                continue
        for approved in approved_urls:
            url = approved["url"]
            cached = fresh_page(approved.get("workspace"), url, approved.get("approved_at"))
            if cached:
                status, provider_mode = "HEALTHY", cached["provider"]
                title, content = cached["title"], cached["content"]
            else:
                status, provider_mode, title, content = check_approved_website(url)
            if status not in {"HEALTHY", "PARTIAL"} or not content:
                limitations.append(
                    f"Approved URL {url} could not be crawled" + (f" ({content})." if content else ".")
                )
                continue
            excerpt = content[:4000]
            evidence_ref = f"competitor_url:{approved['id']}" if source_type == "competitor" else source_ref
            findings.append(
                FindingDraft(
                    title=f"{label}: {title or url}"[:500],
                    summary=content[:5000],
                    finding_type="OBSERVED_FACT",
                    evidence=[{
                        **({"explorer_version": cached["version"], "collected_at": cached["collected"]}
                           if cached else {}),
                        "source_ref": evidence_ref,
                        "url": url,
                        "title": title or url,
                        "excerpt": excerpt,
                        "provider_mode": provider_mode,
                    }],
                    source_refs=[evidence_ref],
                )
            )
    if not findings and not limitations:
        limitations.append("No approved website sources or competitor URLs were selected for crawling.")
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
    saved = (context.job.context_snapshot or {}).get("reviewed_instagram")
    if saved is not None:
        return _instagram_findings(InstagramReviewSnapshot.model_validate(saved), reviewed=True)
    with session_scope(db_sessionmaker) as db:
        from app.modules.identity.keyring import instagram_source
        connection, settings, _ = instagram_source(db, get_settings())
    target_username = str((context.job.context_snapshot or {}).get("instagram_username") or "").strip()
    if connection is None and not has_static_instagram_credentials(settings):
        raise AgentUnavailable(
            instagram_connection_required_message(settings)
        )
    try:
        snapshot = (
            fetch_instagram_business_discovery(
                target_username,
                settings,
                connection=connection,
                media_limit=POST_SAMPLE_LIMIT,
            )
            if target_username
            else fetch_instagram_snapshot(connection, settings, media_limit=POST_SAMPLE_LIMIT)
        )
    except InstagramIntegrationError as exc:
        raise AgentUnavailable(str(exc)) from None

    username = str(
        snapshot.profile.get("username")
        or ((connection.config or {}).get("username") if connection is not None else None)
        or target_username
        or "connected account"
    )
    posts = {}
    for item in snapshot.media[:POST_SAMPLE_LIMIT]:
        if not item.get("id"):
            continue
        post_type, tags = classify_instagram_post(item.get("caption"))
        post = InstagramReviewPost.model_validate({**item, "post_type": post_type, "tags": tags})
        posts.setdefault(post.id, post)
    review = InstagramReviewSnapshot(
        account_mode="competitor" if target_username else "company",
        profile={**snapshot.profile, "username": username},
        posts=list(posts.values()),
        insights=snapshot.insights,
    )
    return _instagram_findings(review)


def _instagram_findings(snapshot: InstagramReviewSnapshot, *, reviewed: bool = False) -> AgentResult:
    profile = snapshot.profile.model_dump()
    username = profile["username"]
    target_username = snapshot.account_mode == "competitor"
    profile_facts = [
        f"{label}: {profile[key]}"
        for label, key in (
            ("account type", "account_type"),
            ("followers", "followers_count"),
            ("following", "follows_count"),
            ("published media", "media_count"),
        )
        if profile.get(key) is not None
    ]
    findings: list[FindingDraft] = []
    if profile_facts and not reviewed:
        excerpt = f"Instagram profile @{username}; " + "; ".join(profile_facts)
        findings.append(
            FindingDraft(
                title=f"Instagram {'competitor ' if target_username else ''}profile: @{username}",
                summary=excerpt,
                category="social_media_strategy",
                finding_type="OBSERVED_FACT",
                evidence=[{"source_ref": INSTAGRAM_SOURCE_REF, "title": f"Instagram profile @{username}", "excerpt": excerpt}],
                source_refs=[INSTAGRAM_SOURCE_REF],
                confidence=1.0,
            )
        )

    for post in snapshot.posts:
        item = post.model_dump()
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
            excerpt_parts.append(f"Caption: {caption[:4000]}")
        excerpt = "; ".join(excerpt_parts)[:4800]
        evidence: dict[str, Any] = {
            "source_ref": INSTAGRAM_SOURCE_REF,
            "title": f"Instagram media {media_id}"[:500],
            "excerpt": excerpt,
        }
        permalink = instagram_post_permalink(item.get("permalink"))
        if permalink:
            evidence["permalink"] = permalink
        published_at = publication_time(item.get("timestamp"))
        if published_at:
            evidence["published_at"] = published_at.isoformat()
        findings.append(
            FindingDraft(
                title=f"{'Competitor ' if target_username else ''}Instagram {media_type.lower()} post",
                summary=excerpt,
                category="content_strategy",
                finding_type="OBSERVED_FACT",
                evidence=[evidence],
                source_refs=[INSTAGRAM_SOURCE_REF],
                confidence=1.0,
            )
        )

    for metric, value in (snapshot.insights.items() if not reviewed else []):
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
        (
            "Used only posts selected from the saved collection."
            if reviewed else "Business Discovery returned up to 12 recent public posts for an eligible professional account; stories, private data, and account insights are not included."
            if target_username
            else "Only the 12 most recent media items and account-level insights were read; no Instagram content was changed."
        )
    ]
    if not reviewed and not target_username and not snapshot.insights:
        limitations.append("Meta returned no account insight metrics for the connected account and current reporting period.")
    if not findings:
        limitations.append("The connected account returned no profile, media, or insight facts.")
    return AgentResult(
        findings=findings, limitations=limitations, is_simulated=False,
        instagram_snapshot=None if reviewed else snapshot,
    )


def _social_post_analyst(context: AgentExecutionContext, db_sessionmaker) -> AgentResult:
    task = context.task
    if task.permitted_sources != [INSTAGRAM_SOURCE_REF]:
        raise ToolFailure("TOOL_SCOPE_DENIED", "Post Analyst requires the authorized Instagram source.")

    posts = []
    citations = {}
    seen = set()
    reviewed = (context.job.context_snapshot or {}).get("reviewed_instagram")
    reviewed_by_link = {
        post["permalink"]: post["post_type"] for post in reviewed["posts"]
    } if reviewed else {}
    stmt = instagram_post_evidence(job_id=context.job.id, owner_id=context.owner_user_id, task=task)
    with session_scope(db_sessionmaker) as db:
        for row in db.scalars(stmt).unique():
            permalink = instagram_post_permalink(row.original_post_permalink)
            if not permalink or permalink in seen or not row.relevant_excerpt:
                continue
            seen.add(permalink)
            post_id = len(posts) + 1
            metadata, _, caption = row.relevant_excerpt.partition("; Caption: ")
            counters = {}
            for name, value in re.findall(r"\b(likes|comments)=(\d+)\b", metadata):
                counters[name] = int(value)
            media_type = re.match(r"^Media \S+ \(([^)]+)\) published ", metadata)
            post_format = "REEL" if permalink.startswith("https://www.instagram.com/reel/") else (
                media_type.group(1) if media_type else None
            )
            posts.append({
                "post_id": post_id,
                "format": post_format,
                "published_at": row.published_at.isoformat() if row.published_at else None,
                "caption": caption[:1600],
                "likes": counters.get("likes"),
                "comments": counters.get("comments"),
            })
            if permalink in reviewed_by_link:
                posts[-1]["reviewed_post_type"] = reviewed_by_link[permalink]
            citations[post_id] = {
                "existing_evidence_id": str(row.id),
                "source_ref": INSTAGRAM_SOURCE_REF,
                "excerpt": row.relevant_excerpt,
                "permalink": permalink,
                "title": row.source_label,
            }
            if len(posts) == POST_SAMPLE_LIMIT:
                break

    report = build_post_sample_report(posts)
    limitations = [
        "Recent posts with citable permalinks form a small sample. Analysis uses captions, timestamps, "
        "formats and visible counters. Images, audio, reach and conversions were not measured."
    ]
    findings: list[FindingDraft] = []

    def result() -> AgentResult:
        report.limitations = limitations
        return AgentResult(findings=findings, limitations=limitations, is_simulated=False, post_analysis_report=report)

    if not posts:
        limitations[:] = ["Instagram returned no recent posts with usable evidence links."]
        return result()

    date_range = (
        f" Dated posts span {report.first_post} to {report.last_post} (provider timestamps)."
        if report.first_post else ""
    )
    summary = (
        f"Reviewed {report.sample_size} recent Instagram post(s) with permalinks.{date_range} "
        f"Likes were visible for {report.likes_count} posts and comments for {report.comments_count} posts."
    )
    findings.append(FindingDraft(
        title="Instagram post sample and coverage",
        summary=summary,
        category="content_strategy",
        finding_type="OBSERVED_FACT",
        evidence=list(citations.values()),
        source_refs=[INSTAGRAM_SOURCE_REF],
    ))
    if not report.cohorts:
        limitations.append("No comparison group had at least two posts of the same format and publication week with both counters visible.")

    settings = get_settings()
    provider_name, model, api_key = chat_provider_configuration(settings)
    if provider_name == "deterministic_fake":
        limitations.append("A live language model is required for content themes and proposed experiments.")
        return result()

    context_snapshot = context.job.context_snapshot or {}
    payload = {
        "objective": context.job.objective,
        "focus_areas": task.focus_areas or [],
        "constraints": context.job.user_constraints or [],
        "company_context": {
            key: str(context_snapshot[key])[:800]
            for key in ("name", "industry", "description") if context_snapshot.get(key)
        },
        "target_username": context_snapshot.get("instagram_username"),
        "posts": posts,
    }
    try:
        provider = resolve_chat_provider(provider_name, settings.ENVIRONMENT, api_key)
        response = provider.stream_chat(ChatProviderRequest(
            messages=[
                {"role": "system", "content": POST_ANALYST_PROMPT + json.dumps(PostAnalysis.model_json_schema())},
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
            ],
            available_tools=(),
            model=model,
            timeout_seconds=min(settings.CHAT_REQUEST_TIMEOUT_SECONDS, max(1, task.timeout_seconds - 3)),
            max_output_tokens=settings.CHAT_MAX_OUTPUT_TOKENS,
            response_mime_type="application/json",
        ))
        analysis = PostAnalysis.model_validate_json(
            "".join(event.text or "" for event in response if event.event_type == "delta")
        )
    except (ProviderNotConfiguredError, ProviderUnavailableError, TimeoutError, ValidationError):
        limitations.append("The language model did not return usable post analysis. Sample statistics are available.")
        return result()

    report.insights, report.experiments = ground_post_analysis(analysis, posts, citations)
    evidence_by_insight = {}
    for insight in report.insights:
        post_ids = dict.fromkeys(quote.post_id for quote in insight.evidence)
        evidence = [citations[post_id] for post_id in post_ids]
        evidence_by_insight[insight.id] = evidence
        findings.append(FindingDraft(
            title=insight.title,
            summary=insight.observation,
            explanation=f"Why it may matter to {insight.buyer} ({insight.buyer_basis}): "
                        f"{insight.implication}\nStill unclear: {insight.uncertainty}",
            category="content_strategy",
            finding_type="ANALYSIS",
            evidence=evidence,
            source_refs=[INSTAGRAM_SOURCE_REF],
        ))
    for experiment in report.experiments:
        findings.append(FindingDraft(
            title=f"Proposed content test: {experiment.title}",
            summary=f"Audience: {experiment.audience}\nControl: {experiment.control}\nVariant: {experiment.variant}",
            explanation=f"Keep fixed: {experiment.keep_constant}\nMetric: {experiment.metric}\n"
                        f"Compare: {experiment.comparison_rule}",
            category="content_strategy",
            finding_type="INFERENCE",
            evidence=evidence_by_insight[experiment.insight_id],
            source_refs=[INSTAGRAM_SOURCE_REF],
        ))
    if not report.insights:
        limitations.append("No content insight had enough verified caption evidence for this sample.")
    return result()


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
