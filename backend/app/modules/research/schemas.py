"""Strict request and plan schemas for research orchestration."""

from __future__ import annotations

import uuid
import re
from typing import Literal
from urllib.parse import urlsplit, urlunsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.modules.competitors.discovery_provider import (
    GEOGRAPHIC_TIERS,
    RESEARCH_FOCUS_CATALOG,
    public_hostname,
)
from app.modules.research.social_posts import POST_SAMPLE_LIMIT, PostType


_FOCUS_KEYS = {item["key"] for item in RESEARCH_FOCUS_CATALOG}


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class GeographicScope(StrictModel):
    tier: Literal["LOCAL", "CITY", "STATE", "NATIONAL", "GLOBAL"] | None = None
    country: str | None = Field(default=None, max_length=120)
    state: str | None = Field(default=None, max_length=120)
    city: str | None = Field(default=None, max_length=120)

    @field_validator("tier", mode="before")
    @classmethod
    def normalize_tier(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip().upper()
        if normalized not in GEOGRAPHIC_TIERS:
            raise ValueError("Geographic tier must be explicitly selected from the supported tiers")
        return normalized


class CompanySnapshot(StrictModel):
    name: str = Field(min_length=1, max_length=200)
    website: str = Field(min_length=8, max_length=2000)
    products: list[str] = Field(min_length=1, max_length=20)

    @field_validator("website", mode="before")
    @classmethod
    def add_https_scheme(cls, value: str) -> str:
        if not isinstance(value, str):
            return value
        value = value.strip()
        parsed = urlsplit(value)
        if not parsed.scheme:
            value = f"https:{value}" if value.startswith("//") else f"https://{value}"
        return value

    @field_validator("name")
    @classmethod
    def trim_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Company name is required.")
        return value

    @field_validator("website")
    @classmethod
    def validate_website(cls, value: str) -> str:
        value = value.strip()
        parsed = urlsplit(value)
        if (
            parsed.scheme.lower() not in {"http", "https"}
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or public_hostname(value) is None
        ):
            raise ValueError("Enter a public HTTP or HTTPS company website.")
        return urlunsplit(
            (parsed.scheme.lower(), parsed.netloc.lower(), parsed.path or "/", parsed.query, "")
        )

    @field_validator("products")
    @classmethod
    def normalize_products(cls, values: list[str]) -> list[str]:
        products = list(dict.fromkeys(value.strip() for value in values if value.strip()))
        if not products:
            raise ValueError("Enter at least one product or service.")
        if any(len(value) > 200 for value in products):
            raise ValueError("Product or service names must be 200 characters or fewer.")
        return products


class RedditSelection(StrictModel):
    provider: Literal["native", "exa"]
    query: str = Field(default="", max_length=512)
    subreddit: str = Field(default="", pattern=r"^(?:[a-zA-Z0-9_]{2,21})?$")
    only: bool = False

    @model_validator(mode="after")
    def validate_search(self):
        self.query = self.query.strip()
        if not self.query and not self.subreddit:
            raise ValueError("Enter a search phrase or subreddit")
        return self


class CreateResearchRequest(StrictModel):
    reddit: RedditSelection | None = None
    objective: str = Field(min_length=8, max_length=2000)
    company_context_id: uuid.UUID | None = None
    company_snapshot: CompanySnapshot | None = None
    instagram_username: str | None = Field(default=None, max_length=32)
    competitor_ids: list[uuid.UUID] = Field(default_factory=list, max_length=20)
    source_ids: list[uuid.UUID] = Field(default_factory=list, max_length=20)
    geographic_scope: GeographicScope = Field(default_factory=GeographicScope)
    research_focus: list[str] = Field(min_length=1, max_length=10)
    user_constraints: list[str] = Field(default_factory=list, max_length=20)
    require_approval: bool = False

    @field_validator("objective")
    @classmethod
    def trim_objective(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 8:
            raise ValueError("Research objective must contain at least 8 characters")
        return value

    @field_validator("instagram_username")
    @classmethod
    def normalize_instagram_username(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        username = value.strip().removeprefix("@").casefold()
        if not re.fullmatch(r"[a-z0-9._]{1,30}", username):
            raise ValueError("Enter a valid Instagram username, not a URL.")
        return username

    @field_validator("research_focus")
    @classmethod
    def validate_focus(cls, values: list[str]) -> list[str]:
        normalized = list(dict.fromkeys(value.strip() for value in values if value.strip()))
        if not normalized or any(value not in _FOCUS_KEYS for value in normalized):
            raise ValueError("Research focus must use the approved focus catalog")
        return normalized

    @field_validator("competitor_ids", "source_ids")
    @classmethod
    def deduplicate_ids(cls, values: list[uuid.UUID]) -> list[uuid.UUID]:
        return list(dict.fromkeys(values))

    @field_validator("user_constraints")
    @classmethod
    def trim_constraints(cls, values: list[str]) -> list[str]:
        cleaned = [value.strip() for value in values if value.strip()]
        if any(len(value) > 500 for value in cleaned):
            raise ValueError("Each user constraint must be 500 characters or fewer")
        return list(dict.fromkeys(cleaned))

    @model_validator(mode="after")
    def require_research_subject(self) -> "CreateResearchRequest":
        if not (
            self.company_context_id
            or self.company_snapshot
            or self.competitor_ids
            or self.source_ids
        ):
            raise ValueError("Select a Company Context, approved competitor, or approved source")
        if self.reddit:
            if not self.company_context_id:
                raise ValueError("Reddit requires a Company Context")
            if self.reddit.only and (self.source_ids or self.competitor_ids or self.instagram_username):
                raise ValueError("Reddit-only research cannot include other sources")
        if self.source_ids and self.company_context_id is None:
            raise ValueError("Select a Company Context before adding its approved website sources")
        if len(self.competitor_ids) + len(self.source_ids) > 8:
            raise ValueError("Select no more than 8 competitors and website sources per research request")
        return self


class InstagramAnalysisRequest(StrictModel):
    iteration_id: uuid.UUID
    objective: str = Field(min_length=8, max_length=2000)
    selected_posts: dict[str, PostType] = Field(min_length=1, max_length=POST_SAMPLE_LIMIT)

    @field_validator("objective")
    @classmethod
    def clean_objective(cls, value: str) -> str:
        return CreateResearchRequest.trim_objective(value)


class PlanTask(StrictModel):
    task_id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{1,99}$")
    objective: str = Field(min_length=3, max_length=1000)
    selected_agent: str = Field(min_length=1, max_length=100)
    input_requirements: list[str] = Field(default_factory=list, max_length=20)
    dependencies: list[str] = Field(default_factory=list, max_length=20)
    permitted_source_refs: list[str] = Field(default_factory=list, max_length=50)
    focus_areas: list[str] = Field(default_factory=list, max_length=10)
    availability_status: Literal["AVAILABLE", "SKIPPED"] = "AVAILABLE"
    availability_reason: str | None = Field(default=None, max_length=500)
    execution_priority: int = Field(default=50, ge=0, le=100)
    parallel_execution_possible: bool = True
    user_approval_required: bool = False
    explanation: str = Field(min_length=3, max_length=300)

    @field_validator("dependencies", "permitted_source_refs", "focus_areas")
    @classmethod
    def unique_values(cls, values: list[str]) -> list[str]:
        return list(dict.fromkeys(value.strip() for value in values if value.strip()))


class ResearchPlan(StrictModel):
    tasks: list[PlanTask] = Field(min_length=1, max_length=24)
    limitations: list[str] = Field(default_factory=list, max_length=30)
    explanation: str = Field(min_length=3, max_length=500)

    @model_validator(mode="after")
    def validate_dependencies(self) -> "ResearchPlan":
        by_id = {task.task_id: task for task in self.tasks}
        if len(by_id) != len(self.tasks):
            raise ValueError("Planner returned duplicate task IDs")
        if any(dependency not in by_id for task in self.tasks for dependency in task.dependencies):
            raise ValueError("Planner returned an unknown task dependency")
        if any(task.task_id in task.dependencies for task in self.tasks):
            raise ValueError("A task cannot depend on itself")

        visiting: set[str] = set()
        visited: set[str] = set()

        def visit(task_id: str) -> None:
            if task_id in visiting:
                raise ValueError("Planner returned a cyclic dependency graph")
            if task_id in visited:
                return
            visiting.add(task_id)
            for dependency in by_id[task_id].dependencies:
                visit(dependency)
            visiting.remove(task_id)
            visited.add(task_id)

        for task_id in by_id:
            visit(task_id)
        return self


class TaskApprovalRequest(StrictModel):
    approved: bool
    note: str | None = Field(default=None, max_length=500)


class ReviewRequest(StrictModel):
    decision: Literal["ACCEPTED", "REJECTED"]
    note: str | None = Field(default=None, max_length=1000)


class FindingReviewRequest(StrictModel):
    decision: Literal["ACCEPTED", "REJECTED", "NEEDS_RESEARCH"]
    note: str | None = Field(default=None, max_length=1000)


class BulkFindingReviewPreviewRequest(StrictModel):
    finding_ids: list[uuid.UUID] = Field(min_length=1, max_length=100)
    decision: Literal["ACCEPTED", "REJECTED", "NEEDS_RESEARCH"]
    note: str | None = Field(default=None, max_length=1000)

    @field_validator("finding_ids")
    @classmethod
    def unique_finding_ids(cls, values: list[uuid.UUID]) -> list[uuid.UUID]:
        unique = list(dict.fromkeys(values))
        if len(unique) != len(values):
            raise ValueError("Finding IDs must be unique.")
        return unique


class BulkFindingReviewApplyRequest(StrictModel):
    finding_ids: list[uuid.UUID] = Field(min_length=1, max_length=100)
    decision: Literal["ACCEPTED", "REJECTED", "NEEDS_RESEARCH"]
    note: str | None = Field(default=None, max_length=1000)
    confirmation_token: str = Field(pattern=r"^[a-f0-9]{64}$")


class ConflictReviewRequest(StrictModel):
    decision: Literal["RESOLVED", "UNRESOLVED", "NEEDS_RESEARCH"]
    note: str | None = Field(default=None, max_length=1000)


class SetAgentAvailabilityRequest(StrictModel):
    enabled: bool
    reason: str | None = Field(default=None, max_length=500)
