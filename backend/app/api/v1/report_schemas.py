"""Strict request models for reports and private file browsing."""

from typing import Literal
import uuid

from pydantic import BaseModel, ConfigDict, Field


ReportType = Literal[
    "COMPETITOR_ANALYSIS",
    "COMPANY_RESEARCH",
    "MARKETING_STRATEGY_ANALYSIS",
    "SOCIAL_MEDIA_ANALYSIS",
    "COMPARATIVE_ANALYSIS",
]
ReportFormat = Literal["PDF", "DOCX", "XLSX", "CSV"]
ReportSection = Literal[
    "executive_summary",
    "company_overview",
    "competitor_profiles",
    "methodology",
    "products_services",
    "market_positioning",
    "pricing_offers",
    "marketing_strategy",
    "social_media_analysis",
    "key_findings",
    "strengths_weaknesses",
    "opportunities_threats",
    "conflicts_uncertainties",
    "evidence_sources",
    "research_limitations",
]


class ReportCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=240)
    report_type: ReportType
    research_job_id: uuid.UUID
    iteration_id: uuid.UUID
    finding_ids: list[uuid.UUID] | None = Field(default=None, max_length=200)
    competitor_ids: list[uuid.UUID] = Field(default_factory=list, max_length=20)
    sections: list[ReportSection] = Field(default_factory=list, max_length=15)
    formats: list[ReportFormat] = Field(default_factory=lambda: ["PDF"], min_length=1, max_length=4)


class ReportVersionCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    iteration_id: uuid.UUID
    finding_ids: list[uuid.UUID] | None = Field(default=None, max_length=200)
    competitor_ids: list[uuid.UUID] | None = Field(default=None, max_length=20)
    sections: list[ReportSection] = Field(default_factory=list, max_length=15)
    formats: list[ReportFormat] = Field(default_factory=lambda: ["PDF"], min_length=1, max_length=4)
