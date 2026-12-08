"""Structured, provenance-preserving research finding and evidence pipeline."""

from __future__ import annotations

import hashlib
import re
import unicodedata
import uuid
from dataclasses import dataclass
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.revision13.base import utc_now
from app.db.revision13.models import (
    CompanyContext,
    CompanyWebsiteSource,
    Competitor,
    ResearchConflict,
    ResearchConflictMember,
    ResearchEvidence,
    ResearchFinding,
    SourceUrlApproval,
    ResearchFindingEvidence,
    ResearchFindingRelation,
    ResearchIteration,
    ResearchJob,
    ResearchTask,
)
from app.modules.integrations.instagram import SOURCE_REF as INSTAGRAM_SOURCE_REF
from app.modules.competitors.discovery_provider import (
    company_website_reference,
    exa_evidence_reference,
    is_company_website_reference,
    is_exa_evidence_reference,
    public_hostname,
)
from app.modules.research.agents import AgentResult, FindingDraft
from app.modules.research.social_posts import POST_ANALYST, instagram_post_evidence


FINDING_CATEGORIES: tuple[dict[str, str], ...] = (
    {"key": "company_overview", "label": "Company Overview"},
    {"key": "business_model", "label": "Business Model"},
    {"key": "products_services", "label": "Products and Services"},
    {"key": "pricing_offers", "label": "Pricing and Offers"},
    {"key": "market_positioning", "label": "Market Positioning"},
    {"key": "marketing_strategy", "label": "Marketing Strategy"},
    {"key": "social_media_strategy", "label": "Social Media Strategy"},
    {"key": "content_strategy", "label": "Content Strategy"},
    {"key": "advertising", "label": "Advertising"},
    {"key": "target_audience", "label": "Target Audience"},
    {"key": "customer_experience", "label": "Customer Experience"},
    {"key": "strengths", "label": "Strengths"},
    {"key": "weaknesses", "label": "Weaknesses"},
    {"key": "opportunities", "label": "Opportunities"},
    {"key": "threats", "label": "Threats"},
    {"key": "other", "label": "Other"},
)

_CATEGORY_LABELS = {
    re.sub(r"[^a-z0-9]+", "_", item["label"].casefold()).strip("_"): item["key"]
    for item in FINDING_CATEGORIES
}
_FOCUS_CATEGORIES = {
    "company overview": "company_overview",
    "business model": "business_model",
    "products and services": "products_services",
    "pricing and offers": "pricing_offers",
    "market positioning": "market_positioning",
    "marketing strategy": "marketing_strategy",
    "social media strategy": "social_media_strategy",
    "content patterns": "content_strategy",
    "target audience": "target_audience",
}


class EvidenceInput(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    existing_evidence_id: uuid.UUID | None = None
    source_ref: str | None = Field(default=None, min_length=1, max_length=500)
    title: str | None = Field(default=None, max_length=500)
    url: str | None = Field(default=None, max_length=2000)
    permalink: str | None = Field(default=None, max_length=2000)
    document_reference: str | None = Field(default=None, max_length=500)
    content_location: str | None = Field(default=None, max_length=500)
    excerpt: str | None = Field(default=None, max_length=12000)
    published_at: datetime | None = None
    access_status: str | None = Field(default=None, max_length=30)
    access_limitation: str | None = Field(default=None, max_length=1000)
    provider_mode: str | None = Field(default=None, max_length=40)

    @field_validator("published_at")
    @classmethod
    def require_timezone_for_publication_date(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            raise ValueError("Publication timestamps must include a timezone.")
        return value


@dataclass(frozen=True)
class EvidenceSource:
    source_type: str
    source_label: str | None
    original_url: str | None
    competitor_id: uuid.UUID | None
    simulated: bool


def normalize_claim_text(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).casefold()
    normalized = re.sub(r"[^\w\s%-]", " ", normalized, flags=re.UNICODE)
    return re.sub(r"\s+", " ", normalized).strip()


class FindingNormalizationService:
    def normalize(self, draft: FindingDraft) -> tuple[str, str]:
        title = unicodedata.normalize("NFKC", draft.title).strip()
        statement = unicodedata.normalize("NFKC", draft.summary).strip()
        if not title or not statement:
            raise ValueError("Research finding title and statement must not be empty.")
        return title, statement


class FindingCategorizationService:
    def categorize(self, draft: FindingDraft, task: ResearchTask) -> str:
        if draft.category:
            normalized = re.sub(r"[^a-z0-9]+", "_", draft.category.casefold()).strip("_")
            if normalized in _CATEGORY_LABELS:
                return _CATEGORY_LABELS[normalized]
            if normalized in {item["key"] for item in FINDING_CATEGORIES}:
                return normalized
            if re.fullmatch(r"[a-z0-9][a-z0-9_-]{1,39}", normalized):
                return f"custom:{normalized}"
            return "other"

        title_summary = f"{draft.title} {draft.summary}".casefold()
        for focus in task.focus_areas or []:
            category = _FOCUS_CATEGORIES.get(focus.casefold())
            if category == "strengths":
                return "weaknesses" if "weak" in title_summary else "strengths"
            if category:
                return category
        return "other"


class EvidenceManager:
    def _resolve_source(
        self,
        db: Session,
        *,
        owner_id: uuid.UUID,
        job: ResearchJob,
        task: ResearchTask,
        source_ref: str,
        supplied_url: str | None,
        provider_mode: str | None,
    ) -> EvidenceSource:
        source_type, separator, identifier = source_ref.partition(":")
        if not separator:
            raise ValueError("Evidence source reference is malformed.")
        approved_refs = set(task.permitted_sources or [])

        if source_type == "context":
            context_id = _parse_source_uuid(identifier)
            if job.company_context_id != context_id or source_ref not in approved_refs:
                raise ValueError("Evidence references a Company Context outside this research scope.")
            context = db.scalar(
                select(CompanyContext).where(
                    CompanyContext.id == context_id,
                    CompanyContext.owner_user_id == owner_id,
                )
            )
            if context is None:
                raise ValueError("Evidence Company Context is not owned by the research user.")
            return EvidenceSource("company_context", context.name, None, None, False)

        if source_type == "competitor":
            competitor_id = _parse_source_uuid(identifier)
            selected = {str(item) for item in (job.competitor_ids or [])}
            competitor = db.scalar(
                select(Competitor).where(
                    Competitor.id == competitor_id,
                    Competitor.owner_user_id == owner_id,
                    Competitor.approval_status == "APPROVED",
                )
            )
            if source_ref not in approved_refs or str(competitor_id) not in selected or competitor is None:
                raise ValueError("Evidence references a competitor outside the approved research scope.")
            if supplied_url is not None:
                raise ValueError("A saved competitor profile is not proof that its website was accessed.")
            return EvidenceSource("competitor_profile", competitor.name, None, competitor.id, False)

        if source_type == "website":
            website_id = _parse_source_uuid(identifier)
            selected = {str(item) for item in (job.source_ids or [])}
            source = db.scalar(
                select(CompanyWebsiteSource).where(
                    CompanyWebsiteSource.id == website_id,
                    CompanyWebsiteSource.owner_user_id == owner_id,
                    CompanyWebsiteSource.company_context_id == job.company_context_id,
                )
            )
            if source_ref not in approved_refs or str(website_id) not in selected or source is None:
                raise ValueError("Evidence references a website outside the approved research scope.")
            if supplied_url is not None and supplied_url != source.source_url:
                raise ValueError("Evidence URL does not match the explicitly approved website source.")
            return EvidenceSource("approved_website", source.source_url, source.source_url, None, False)

        if source_type == "competitor_url":
            approval_id = _parse_source_uuid(identifier)
            approval = db.scalar(
                select(SourceUrlApproval).where(
                    SourceUrlApproval.id == approval_id,
                    SourceUrlApproval.owner_user_id == owner_id,
                    SourceUrlApproval.scope == "COMPETITOR_CRAWL",
                    SourceUrlApproval.status == "APPROVED",
                )
            )
            selected = {str(item) for item in (job.competitor_ids or [])}
            if (
                task.agent_name != "crawler"
                or source_ref not in approved_refs
                or approval is None
                or str(approval.competitor_id) not in selected
                or supplied_url != approval.url
            ):
                raise ValueError("Evidence references a competitor URL outside the explicitly approved crawl scope.")
            return EvidenceSource("approved_website", approval.url, approval.url, approval.competitor_id, False)

        if source_type == "company_site":
            snapshot = job.context_snapshot or {}
            website = snapshot.get("website")
            host = public_hostname(website)
            if (
                task.agent_name != "discover"
                or snapshot.get("entry_mode") != "standalone"
                or not is_company_website_reference(source_ref)
                or not isinstance(website, str)
                or host is None
                or company_website_reference(website) != source_ref
                or supplied_url != website
                or source_ref not in approved_refs
            ):
                raise ValueError("Company website evidence must match the website submitted for this Discover run.")
            if provider_mode not in {"SAFE_HTTP", "FIRECRAWL"}:
                raise ValueError("Company website evidence must come from the configured website fetcher.")
            return EvidenceSource("user_supplied_company_website", host, website, None, False)

        if (
            source_type == "instagram"
            and task.agent_name == "instagram"
            and source_ref == INSTAGRAM_SOURCE_REF
            and source_ref in approved_refs
        ):
            if supplied_url is not None:
                raise ValueError("Instagram account evidence must use a verified permalink, not an arbitrary URL.")
            return EvidenceSource("instagram_account", "Shared Instagram account", None, None, False)

        if source_type == "exa":
            host = public_hostname(supplied_url)
            if (
                task.agent_name != "discover"
                or provider_mode != "EXA"
                or not is_exa_evidence_reference(source_ref)
                or supplied_url is None
                or host is None
                or exa_evidence_reference(supplied_url) != source_ref
            ):
                raise ValueError("Exa evidence must reference a validated public search result.")
            return EvidenceSource("public_web_search", host, supplied_url, None, False)

        if source_ref.startswith("mock://discovery/"):
            if task.agent_name != "discover" or source_ref not in (task.permitted_sources or []):
                raise ValueError("Simulated discovery evidence is not authorized for this task.")
            if supplied_url is not None:
                raise ValueError("Simulated discovery cannot cite an external URL.")
            return EvidenceSource("mock_discovery", "Deterministic mock discovery", None, None, True)

        raise ValueError("Evidence source type is not registered for this research workflow.")

    def persist_for_finding(
        self,
        db: Session,
        *,
        owner_id: uuid.UUID,
        job: ResearchJob,
        iteration: ResearchIteration,
        task: ResearchTask,
        draft: FindingDraft,
        output_is_simulated: bool,
    ) -> list[ResearchEvidence]:
        source_refs = list(dict.fromkeys(draft.source_refs or []))
        permitted = set(task.permitted_sources or [])
        allowed = permitted.union(
            reference
            for reference in source_refs
            if (
                task.agent_name == "discover"
                and reference.startswith("mock://discovery/")
            )
            or (
                task.agent_name == "synthesizer"
                and reference == INSTAGRAM_SOURCE_REF
            )
            or (
                task.agent_name == "discover"
                and is_exa_evidence_reference(reference)
            )
        )
        persisted: list[ResearchEvidence] = []
        seen: set[tuple[str, str | None]] = set()

        for raw_item in draft.evidence:
            item = EvidenceInput.model_validate(raw_item)
            source_ref = item.source_ref
            if source_ref is None and len(source_refs) == 1:
                source_ref = source_refs[0]
            if source_ref is None:
                continue
            if task.agent_name == POST_ANALYST:
                if source_ref != INSTAGRAM_SOURCE_REF or source_ref not in permitted or source_ref not in source_refs:
                    raise ValueError("Post Analyst evidence must reference the authorized Instagram source.")
                prior = db.scalar(instagram_post_evidence(job_id=job.id, owner_id=owner_id, task=task).where(
                    ResearchEvidence.id == item.existing_evidence_id,
                ))
                if prior is None:
                    raise ValueError("Post Analyst cited a post outside its completed Instagram dependency.")
                if prior not in persisted:
                    persisted.append(prior)
                continue
            excerpt = item.excerpt.strip() if item.excerpt else None
            content_hash = (
                hashlib.sha256(
                    f"{source_ref}\0{normalize_claim_text(excerpt)}".encode("utf-8")
                ).hexdigest()
                if excerpt
                else None
            )
            dedupe_identity = (source_ref, content_hash)
            if dedupe_identity in seen:
                continue
            seen.add(dedupe_identity)
            if task.agent_name == "synthesizer" and (
                source_ref.startswith("mock://") or source_ref == INSTAGRAM_SOURCE_REF
            ):
                prior_query = select(ResearchEvidence).where(
                    ResearchEvidence.owner_user_id == owner_id,
                    ResearchEvidence.research_job_id == job.id,
                    ResearchEvidence.iteration_id == iteration.id,
                    ResearchEvidence.source_ref == source_ref,
                    ResearchEvidence.content_hash == content_hash,
                )
                if source_ref == INSTAGRAM_SOURCE_REF:
                    prior_query = prior_query.where(
                        ResearchEvidence.agent_name == "instagram",
                        ResearchEvidence.source_type == "instagram_account",
                    )
                prior = db.scalar(prior_query)
                if prior is None:
                    raise ValueError("Synthesis referenced evidence that was not persisted in this iteration.")
                persisted.append(prior)
                continue
            if source_ref not in source_refs or source_ref not in allowed:
                raise ValueError("Evidence source is not included in the finding's authorized references.")
            source = self._resolve_source(
                db,
                owner_id=owner_id,
                job=job,
                task=task,
                source_ref=source_ref,
                supplied_url=item.url,
                provider_mode=item.provider_mode,
            )
            existing = None
            if content_hash is not None:
                existing = db.scalar(
                    select(ResearchEvidence).where(
                        ResearchEvidence.owner_user_id == owner_id,
                        ResearchEvidence.research_job_id == job.id,
                        ResearchEvidence.iteration_id == iteration.id,
                        ResearchEvidence.source_ref == source_ref,
                        ResearchEvidence.content_hash == content_hash,
                    )
                )

            simulated = output_is_simulated or source.simulated or (
                (item.provider_mode or "").casefold().startswith(("mock", "deterministic"))
            )
            if existing is None:
                access_status = "SIMULATED" if simulated else item.access_status or (
                    "AVAILABLE" if excerpt else "UNKNOWN"
                )
                if access_status not in {
                    "AVAILABLE",
                    "ACCESS_ISSUE",
                    "NOT_CHECKED",
                    "SIMULATED",
                    "UNAVAILABLE",
                    "UNKNOWN",
                }:
                    raise ValueError("Evidence access status is not supported.")
                limitation = item.access_limitation
                if simulated and not limitation:
                    limitation = "Evidence was produced in deterministic mock mode; no live source access is claimed."
                existing = ResearchEvidence(
                    id=uuid.uuid4(),
                    owner_user_id=owner_id,
                    research_job_id=job.id,
                    iteration_id=iteration.id,
                    source_ref=source_ref,
                    source_type=source.source_type,
                    source_label=item.title or source.source_label,
                    original_url=source.original_url,
                    original_post_permalink=item.permalink,
                    document_reference=item.document_reference,
                    content_location=item.content_location,
                    relevant_excerpt=excerpt,
                    collected_at=utc_now(),
                    published_at=item.published_at,
                    agent_name=task.agent_name,
                    content_hash=content_hash,
                    access_status=access_status,
                    access_limitation=limitation,
                    source_authority=None,
                    is_simulated=simulated,
                    created_at=utc_now(),
                )
                db.add(existing)
                db.flush()
            persisted.append(existing)

        return persisted

    def link_to_finding(
        self,
        db: Session,
        *,
        owner_id: uuid.UUID,
        job_id: uuid.UUID,
        iteration_id: uuid.UUID,
        finding: ResearchFinding,
        evidence: list[ResearchEvidence],
    ) -> None:
        for item in evidence:
            db.add(
                ResearchFindingEvidence(
                    id=uuid.uuid4(),
                    owner_user_id=owner_id,
                    research_job_id=job_id,
                    iteration_id=iteration_id,
                    finding_id=finding.id,
                    evidence_id=item.id,
                    created_at=utc_now(),
                )
            )


class ConfidenceAndUncertaintyManager:
    def assess(
        self,
        evidence: list[ResearchEvidence],
        *,
        conflicting: bool,
    ) -> tuple[str, str, str, int]:
        excerpted = [item for item in evidence if item.relevant_excerpt]
        source_refs = {item.source_ref for item in excerpted}
        authority_counts = {
            level: sum(item.source_authority == level for item in excerpted)
            for level in ("HIGH", "MEDIUM")
        }

        if not excerpted:
            return (
                "UNKNOWN",
                "UNKNOWN",
                "No supporting excerpt is available; this finding remains unverified.",
                0,
            )
        if conflicting:
            return (
                "UNKNOWN",
                "MEDIUM" if len(source_refs) > 1 else "LOW",
                "Contradictory claims are recorded. No source was selected as authoritative.",
                0,
            )

        if all(item.is_simulated for item in excerpted):
            return (
                "LOW",
                "LOW",
                "Supporting excerpts are marked simulated; no live research source was verified.",
                0,
            )

        if len(source_refs) >= 2:
            evidence_strength = "MEDIUM"
        elif authority_counts["HIGH"]:
            evidence_strength = "MEDIUM"
        else:
            evidence_strength = "LOW"

        if authority_counts["HIGH"] >= 2:
            confidence = "HIGH"
            explanation = "Multiple sources with assessed high authority support this finding."
            independent_count = authority_counts["HIGH"]
        elif authority_counts["HIGH"] + authority_counts["MEDIUM"] >= 2:
            confidence = "MEDIUM"
            explanation = "Multiple sources with assessed authority support this finding."
            independent_count = authority_counts["HIGH"] + authority_counts["MEDIUM"]
        elif authority_counts["HIGH"] + authority_counts["MEDIUM"] == 1:
            confidence = "MEDIUM"
            explanation = "One source has assessed authority; corroboration and recency remain limited."
            independent_count = 1
        else:
            confidence = "LOW"
            explanation = (
                "Evidence is present, but source authority and editorial independence are unknown. "
                "Publication date is unavailable unless shown on the evidence record."
            )
            independent_count = 0
        return confidence, evidence_strength, explanation, independent_count


class DeduplicationService:
    def content_key(
        self,
        *,
        subject_ref: str,
        category: str,
        claim_key: str | None,
        statement: str,
        evidence: list[ResearchEvidence],
    ) -> str | None:
        hashes = sorted({item.content_hash for item in evidence if item.content_hash})
        if not hashes:
            return None
        payload = "\0".join(
            [subject_ref, category, claim_key or "", normalize_claim_text(statement), *hashes]
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def link_equivalent(
        self,
        db: Session,
        *,
        finding: ResearchFinding,
    ) -> ResearchFinding | None:
        if finding.dedupe_key is None:
            return None
        candidate = db.scalar(
            select(ResearchFinding)
            .where(
                ResearchFinding.owner_user_id == finding.owner_user_id,
                ResearchFinding.research_job_id == finding.research_job_id,
                ResearchFinding.id != finding.id,
                ResearchFinding.dedupe_key == finding.dedupe_key,
            )
            .order_by(ResearchFinding.created_at, ResearchFinding.id)
            .limit(1)
        )
        if candidate is None:
            return None

        relation_type = "DUPLICATE_OF" if candidate.iteration_id == finding.iteration_id else "REPEATS"
        db.add(
            ResearchFindingRelation(
                id=uuid.uuid4(),
                owner_user_id=finding.owner_user_id,
                research_job_id=finding.research_job_id,
                from_finding_id=finding.id,
                to_finding_id=candidate.id,
                relation_type=relation_type,
                created_at=utc_now(),
            )
        )
        return candidate


class ConflictDetectionService:
    @staticmethod
    def _has_excerpts(db: Session, finding_id: uuid.UUID) -> bool:
        return db.scalar(
            select(ResearchEvidence.id)
            .join(
                ResearchFindingEvidence,
                ResearchFindingEvidence.evidence_id == ResearchEvidence.id,
            )
            .where(
                ResearchFindingEvidence.finding_id == finding_id,
                ResearchEvidence.relevant_excerpt.is_not(None),
                ResearchEvidence.relevant_excerpt != "",
            )
            .limit(1)
        ) is not None

    @staticmethod
    def _add_member(
        db: Session,
        *,
        conflict: ResearchConflict,
        finding: ResearchFinding,
    ) -> None:
        existing = db.scalar(
            select(ResearchConflictMember.id).where(
                ResearchConflictMember.owner_user_id == finding.owner_user_id,
                ResearchConflictMember.research_job_id == finding.research_job_id,
                ResearchConflictMember.conflict_id == conflict.id,
                ResearchConflictMember.finding_id == finding.id,
            )
        )
        if existing is None:
            db.add(
                ResearchConflictMember(
                    id=uuid.uuid4(),
                    owner_user_id=finding.owner_user_id,
                    research_job_id=finding.research_job_id,
                    conflict_id=conflict.id,
                    finding_id=finding.id,
                    created_at=utc_now(),
                )
            )

    def detect(
        self,
        db: Session,
        *,
        finding: ResearchFinding,
    ) -> list[ResearchFinding]:
        if not finding.claim_key or not finding.normalized_statement:
            return []

        candidates = db.scalars(
            select(ResearchFinding).where(
                ResearchFinding.owner_user_id == finding.owner_user_id,
                ResearchFinding.research_job_id == finding.research_job_id,
                ResearchFinding.id != finding.id,
                ResearchFinding.claim_key == finding.claim_key,
                ResearchFinding.normalized_statement != finding.normalized_statement,
            )
        ).all()
        conflicting = [
            item for item in candidates if self._has_excerpts(db, item.id)
        ]
        if not conflicting or not self._has_excerpts(db, finding.id):
            return []

        existing_conflict = db.scalar(
            select(ResearchConflict).where(
                ResearchConflict.owner_user_id == finding.owner_user_id,
                ResearchConflict.research_job_id == finding.research_job_id,
                ResearchConflict.claim_key == finding.claim_key,
                ResearchConflict.status != "RESOLVED",
            )
        )
        if existing_conflict is None:
            iteration_id = finding.iteration_id
            statements = sorted(
                [finding.normalized_statement]
                + [item.normalized_statement or "" for item in conflicting]
            )
            conflict_key = hashlib.sha256(
                "\0".join([finding.claim_key, str(iteration_id), *statements]).encode("utf-8")
            ).hexdigest()
            existing_conflict = ResearchConflict(
                id=uuid.uuid4(),
                owner_user_id=finding.owner_user_id,
                research_job_id=finding.research_job_id,
                detected_iteration_id=iteration_id,
                claim_key=finding.claim_key,
                conflict_key=conflict_key,
                summary=(
                    "Contradictory claims were found for the same subject and category. "
                    "Compare the linked findings and evidence; no claim was selected as correct."
                ),
                status="UNRESOLVED",
                review_status="PENDING",
                created_at=utc_now(),
            )
            db.add(existing_conflict)
            db.flush()

        members = [*conflicting, finding]
        for member in members:
            self._add_member(db, conflict=existing_conflict, finding=member)
        return members


class FindingExtractionService:
    def __init__(self) -> None:
        self.normalizer = FindingNormalizationService()
        self.categorizer = FindingCategorizationService()
        self.evidence_manager = EvidenceManager()
        self.confidence_manager = ConfidenceAndUncertaintyManager()
        self.deduplicator = DeduplicationService()
        self.conflicts = ConflictDetectionService()

    def persist_agent_output(
        self,
        db: Session,
        *,
        owner_id: uuid.UUID,
        job: ResearchJob,
        iteration: ResearchIteration,
        task: ResearchTask,
        output: AgentResult,
    ) -> list[ResearchFinding]:
        findings: list[ResearchFinding] = []
        now = utc_now()
        for draft in output.findings:
            title, statement = self.normalizer.normalize(draft)
            category = self.categorizer.categorize(draft, task)
            evidence = self.evidence_manager.persist_for_finding(
                db,
                owner_id=owner_id,
                job=job,
                iteration=iteration,
                task=task,
                draft=draft,
                output_is_simulated=output.is_simulated,
            )
            source_refs = list(dict.fromkeys(draft.source_refs or []))
            competitor_ids = {
                _parse_source_uuid(item.source_ref.partition(":")[2])
                for item in evidence
                if item.source_type == "competitor_profile"
            }
            competitor_id = next(iter(competitor_ids)) if len(competitor_ids) == 1 else None
            if competitor_id:
                subject_ref = f"competitor:{competitor_id}"
            elif job.company_context_id and set(source_refs) == {f"context:{job.company_context_id}"}:
                subject_ref = f"context:{job.company_context_id}"
            else:
                subject_ref = f"job:{job.id}"

            explicit_claim_key = (draft.claim_key or "").strip()
            if task.agent_name == "synthesizer" or title.casefold().startswith(
                "selected competitor profile:"
            ):
                claim_key = None
            else:
                claim_name = normalize_claim_text(explicit_claim_key or title)
                claim_key = f"{subject_ref}|{category}|{claim_name}"[:420] if claim_name else None

            candidate_type = draft.finding_type or "UNCERTAIN"
            has_supporting_excerpt = any(item.relevant_excerpt for item in evidence)
            is_simulated = output.is_simulated or any(item.is_simulated for item in evidence)
            if is_simulated or not has_supporting_excerpt:
                candidate_type = "UNCERTAIN"

            finding = ResearchFinding(
                id=uuid.uuid4(),
                owner_user_id=owner_id,
                research_job_id=job.id,
                iteration_id=iteration.id,
                task_id=task.id,
                title=title,
                summary=statement,
                explanation=(draft.explanation or "").strip()
                or (
                    "No supporting evidence excerpt is available; this finding is unverified."
                    if not has_supporting_excerpt
                    else "Review the linked source evidence; provider-reported confidence is not evidence quality."
                ),
                category=category,
                finding_type=candidate_type,
                subject_ref=subject_ref,
                claim_key=claim_key,
                normalized_statement=normalize_claim_text(statement),
                competitor_id=competitor_id,
                evidence=draft.evidence,
                source_refs=source_refs,
                confidence=draft.confidence,
                confidence_level="UNKNOWN",
                confidence_explanation="Evidence quality has not yet been assessed.",
                evidence_strength="UNKNOWN",
                independent_source_count=0,
                is_simulated=is_simulated,
                review_status="PENDING",
                first_observed_at=now,
                last_observed_at=now,
                created_at=now,
            )
            db.add(finding)
            db.flush()
            self.evidence_manager.link_to_finding(
                db,
                owner_id=owner_id,
                job_id=job.id,
                iteration_id=iteration.id,
                finding=finding,
                evidence=evidence,
            )
            db.flush()
            dedupe_key = self.deduplicator.content_key(
                subject_ref=subject_ref,
                category=category,
                claim_key=claim_key,
                statement=statement,
                evidence=evidence,
            )
            finding.dedupe_key = dedupe_key
            duplicate = self.deduplicator.link_equivalent(
                db,
                finding=finding,
            )
            conflicting = self.conflicts.detect(db, finding=finding)
            if conflicting:
                finding.finding_type = "CONFLICTING"
                finding.explanation = (
                    f"{finding.explanation.rstrip()} Contradictory claims are linked for review; "
                    "no source was preferred."
                )
            (
                finding.confidence_level,
                finding.evidence_strength,
                finding.confidence_explanation,
                finding.independent_source_count,
            ) = self.confidence_manager.assess(evidence, conflicting=bool(conflicting))
            if duplicate is not None and finding.finding_type != "CONFLICTING":
                finding.explanation = (
                    f"{finding.explanation.rstrip()} This finding is linked to an earlier equivalent discovery."
                )
            findings.append(finding)

        return findings


def _parse_source_uuid(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except (ValueError, AttributeError) as exc:
        raise ValueError("Evidence source identifier is malformed.") from exc


def get_finding_category_catalog() -> list[dict[str, str]]:
    return [dict(item) for item in FINDING_CATEGORIES]
