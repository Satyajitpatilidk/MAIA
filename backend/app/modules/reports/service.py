"""Owner-scoped report snapshots, exports, and private file catalog."""

from __future__ import annotations

import csv
import io
import logging
import re
import uuid
from collections import defaultdict
from collections.abc import Sequence
from typing import Any
from xml.sax.saxutils import escape

from fastapi import BackgroundTasks, HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.v1.report_schemas import (
    ReportCreateRequest,
    ReportSection,
    ReportVersionCreateRequest,
)
from app.db.revision13.base import utc_now
from app.db.revision13.models import (
    AuditEvent,
    CompanyDocument,
    Competitor,
    FileAsset,
    ResearchEvidence,
    ResearchFinding,
    ResearchFindingEvidence,
    ResearchIteration,
    ResearchJob,
    Report,
    ReportVersion,
    ReportVersionFile,
    ReportVersionFinding,
    UserAccount,
)
from app.db.session import get_sessionmaker, session_scope
from app.modules.companies.files import extract_document_text
from app.modules.files.storage import get_file_storage
from app.modules.research.service import require_research_feature


logger = logging.getLogger(__name__)
ASYNC_FINDING_THRESHOLD = 50
MAX_REPORT_FINDINGS = 200
VISIBLE_FILE_CATEGORIES = ("COMPANY_DOCUMENT", "GENERATED_REPORT")

SECTION_TITLES = {
    "executive_summary": "Executive Summary",
    "company_overview": "Company Overview",
    "competitor_profiles": "Competitor Profiles",
    "methodology": "Research Methodology",
    "products_services": "Products and Services",
    "market_positioning": "Market Positioning",
    "pricing_offers": "Pricing and Offers",
    "marketing_strategy": "Marketing Strategy",
    "social_media_analysis": "Social Media Analysis",
    "key_findings": "Key Findings",
    "strengths_weaknesses": "Strengths and Weaknesses",
    "opportunities_threats": "Opportunities and Threats",
    "conflicts_uncertainties": "Conflicts and Uncertainties",
    "evidence_sources": "Evidence and Sources",
    "research_limitations": "Research Limitations",
}

CATEGORY_SECTIONS = {
    "products_services": "products_services",
    "market_positioning": "market_positioning",
    "pricing_offers": "pricing_offers",
    "marketing_strategy": "marketing_strategy",
    "social_media_strategy": "social_media_analysis",
    "strengths_weaknesses": "strengths_weaknesses",
    "opportunities_threats": "opportunities_threats",
}

FORMAT_DETAILS = {
    "PDF": ("application/pdf", "pdf"),
    "DOCX": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", "docx"),
    "XLSX": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx"),
    "CSV": ("text/csv; charset=utf-8", "csv"),
}


class ReportGenerationError(RuntimeError):
    """A safe, user-presentable report generation failure."""


def _not_found() -> HTTPException:
    return HTTPException(status_code=404, detail="Report or file not found")


def _load_iteration(
    db: Session,
    *,
    owner_id: uuid.UUID,
    job_id: uuid.UUID,
    iteration_id: uuid.UUID,
) -> tuple[ResearchJob, ResearchIteration]:
    job = db.scalar(
        select(ResearchJob).where(
            ResearchJob.id == job_id,
            ResearchJob.owner_user_id == owner_id,
        )
    )
    if job is None:
        raise _not_found()
    iteration = db.scalar(
        select(ResearchIteration).where(
            ResearchIteration.id == iteration_id,
            ResearchIteration.research_job_id == job.id,
            ResearchIteration.owner_user_id == owner_id,
        )
    )
    if iteration is None:
        raise HTTPException(status_code=404, detail="Research iteration not found")
    return job, iteration


def _load_findings(
    db: Session,
    *,
    owner_id: uuid.UUID,
    job_id: uuid.UUID,
    iteration_id: uuid.UUID,
    finding_ids: list[uuid.UUID] | None,
) -> list[ResearchFinding]:
    query = select(ResearchFinding).where(
        ResearchFinding.owner_user_id == owner_id,
        ResearchFinding.research_job_id == job_id,
        ResearchFinding.iteration_id == iteration_id,
        ResearchFinding.review_status == "ACCEPTED",
    )
    if finding_ids is None:
        rows = db.scalars(
            query.where(ResearchFinding.review_status == "ACCEPTED")
            .order_by(ResearchFinding.created_at, ResearchFinding.id)
            .limit(MAX_REPORT_FINDINGS + 1)
        ).all()
        if len(rows) > MAX_REPORT_FINDINGS:
            raise HTTPException(
                status_code=422,
                detail="Select at most 200 findings for a report",
            )
    else:
        if not finding_ids:
            raise HTTPException(status_code=422, detail="Select at least one research finding")
        if len(set(finding_ids)) != len(finding_ids):
            raise HTTPException(status_code=422, detail="Finding IDs must be unique")
        rows = db.scalars(
            query.where(ResearchFinding.id.in_(finding_ids))
            .order_by(ResearchFinding.created_at, ResearchFinding.id)
        ).all()
        if len(rows) != len(finding_ids):
            raise HTTPException(
                status_code=404,
                detail="One or more selected findings are unaccepted or outside this research iteration",
            )
    if not rows:
        raise HTTPException(
            status_code=422,
            detail="No accepted findings are available for this report",
        )
    return rows


def _load_competitors(
    db: Session,
    *,
    owner_id: uuid.UUID,
    job: ResearchJob,
    competitor_ids: list[uuid.UUID],
) -> list[Competitor]:
    if len(set(competitor_ids)) != len(competitor_ids):
        raise HTTPException(status_code=422, detail="Competitor IDs must be unique")
    approved_job_ids = {str(item) for item in (job.competitor_ids or [])}
    if any(str(item) not in approved_job_ids for item in competitor_ids):
        raise HTTPException(
            status_code=422,
            detail="A selected competitor is outside the approved research scope",
        )
    if not competitor_ids:
        return []
    rows = db.scalars(
        select(Competitor).where(
            Competitor.owner_user_id == owner_id,
            Competitor.id.in_(competitor_ids),
            Competitor.approval_status == "APPROVED",
        )
    ).all()
    if len(rows) != len(competitor_ids):
        raise HTTPException(status_code=404, detail="One or more selected competitors were not found")
    return rows


def _validate_report_type(
    report_type: str,
    *,
    job: ResearchJob,
    findings: list[ResearchFinding],
    competitors: list[Competitor],
) -> None:
    categories = {finding.category.casefold() for finding in findings}
    competitor_finding_ids = {
        finding.competitor_id for finding in findings if finding.competitor_id is not None
    }
    if report_type == "COMPANY_RESEARCH" and job.company_context_id is None:
        raise HTTPException(status_code=422, detail="Company Research requires a selected Company Context")
    if report_type == "COMPETITOR_ANALYSIS" and (
        not competitors or not competitor_finding_ids.intersection({item.id for item in competitors})
    ):
        raise HTTPException(
            status_code=422,
            detail="Competitor Analysis requires findings for at least one selected competitor",
        )
    if report_type == "COMPARATIVE_ANALYSIS":
        matched = competitor_finding_ids.intersection({item.id for item in competitors})
        if len(competitors) < 2 or len(matched) < 2:
            raise HTTPException(
                status_code=422,
                detail="Comparative Analysis requires findings for at least two selected competitors",
            )
    if report_type == "MARKETING_STRATEGY_ANALYSIS" and not categories.intersection(
        {"marketing_strategy", "market_positioning", "pricing_offers", "strengths_weaknesses"}
    ):
        raise HTTPException(
            status_code=422,
            detail="Marketing Strategy Analysis requires a supporting strategy or positioning finding",
        )
    if report_type == "SOCIAL_MEDIA_ANALYSIS" and not categories.intersection(
        {"social_media", "social_media_strategy"}
    ):
        raise HTTPException(
            status_code=422,
            detail="Social Media Analysis requires a supporting social-media finding",
        )


def _finding_payload(finding: ResearchFinding) -> dict[str, Any]:
    return {
        "id": str(finding.id),
        "competitor_id": str(finding.competitor_id) if finding.competitor_id else None,
        "category": finding.category,
        "title": finding.title,
        "statement": finding.summary,
        "explanation": finding.explanation,
        "finding_type": finding.finding_type,
        "confidence_level": finding.confidence_level,
        "confidence_explanation": finding.confidence_explanation,
        "evidence_strength": finding.evidence_strength,
        "review_status": finding.review_status,
        "is_simulated": finding.is_simulated,
        "created_at": finding.created_at.isoformat(),
        "evidence": [],
    }


def _build_report_content(
    db: Session,
    *,
    title: str,
    report_type: str,
    job: ResearchJob,
    iteration: ResearchIteration,
    findings: list[ResearchFinding],
    competitors: list[Competitor],
    selected_sections: Sequence[str],
) -> dict[str, Any]:
    finding_ids = [finding.id for finding in findings]
    evidence_rows = db.execute(
        select(ResearchEvidence, ResearchFindingEvidence.finding_id)
        .join(
            ResearchFindingEvidence,
            ResearchFindingEvidence.evidence_id == ResearchEvidence.id,
        )
        .where(
            ResearchFindingEvidence.owner_user_id == job.owner_user_id,
            ResearchFindingEvidence.research_job_id == job.id,
            ResearchFindingEvidence.iteration_id == iteration.id,
            ResearchFindingEvidence.finding_id.in_(finding_ids),
        )
        .order_by(ResearchEvidence.collected_at, ResearchEvidence.id)
    ).all()
    sources: dict[uuid.UUID, dict[str, Any]] = {}
    source_refs_by_finding: dict[uuid.UUID, list[dict[str, Any]]] = defaultdict(list)
    for evidence, finding_id in evidence_rows:
        if evidence.id not in sources:
            sources[evidence.id] = {
                "id": str(evidence.id),
                "source_ref": evidence.source_ref,
                "source_type": evidence.source_type,
                "label": evidence.source_label or evidence.source_ref,
                "url": evidence.original_url or evidence.original_post_permalink,
                "excerpt": (evidence.relevant_excerpt or "")[:2000],
                "access_status": evidence.access_status,
                "access_limitation": evidence.access_limitation,
                "is_simulated": evidence.is_simulated,
                "collected_at": evidence.collected_at.isoformat(),
            }
        source_refs_by_finding[finding_id].append(sources[evidence.id])

    reference_by_source_id = {
        source_id: f"S{index}"
        for index, source_id in enumerate(sources, start=1)
    }
    finding_payloads = []
    for finding in findings:
        payload = _finding_payload(finding)
        payload["evidence"] = [
            {
                **source,
                "reference": reference_by_source_id[uuid.UUID(source["id"])],
            }
            for source in source_refs_by_finding[finding.id]
        ]
        finding_payloads.append(payload)

    company = job.context_snapshot or {}
    competitor_payloads = [
        {
            "id": str(competitor.id),
            "name": competitor.name,
            "website": competitor.website,
            "findings": [
                finding["id"]
                for finding in finding_payloads
                if finding["competitor_id"] == str(competitor.id)
            ],
        }
        for competitor in competitors
    ]
    limitations = []
    simulated_count = sum(1 for finding in findings if finding.is_simulated)
    if simulated_count:
        limitations.append(f"{simulated_count} selected finding(s) are simulated and are not live research.")
    if not sources:
        limitations.append("No persisted source evidence is associated with the selected findings.")
    if any(source["is_simulated"] for source in sources.values()):
        limitations.append("One or more source records are explicitly marked as simulated.")

    counts = {
        "selected_findings": len(findings),
        "facts": sum(1 for item in finding_payloads if item["finding_type"] == "OBSERVED_FACT"),
        "interpretations": sum(
            1 for item in finding_payloads if item["finding_type"] in {"ANALYSIS", "INFERENCE"}
        ),
        "uncertain": sum(
            1
            for item in finding_payloads
            if item["finding_type"] in {"UNCERTAIN", "CONFLICTING"}
            or item["confidence_level"] in {"LOW", "UNKNOWN"}
        ),
        "sources": len(sources),
        "simulated_findings": simulated_count,
    }

    available_sections: dict[str, dict[str, Any]] = {}

    def add_section(key: str, *, paragraphs: list[str] | None = None, items: list[Any] | None = None) -> None:
        if key in selected_sections and ((paragraphs and any(paragraphs)) or items):
            available_sections[key] = {
                "key": key,
                "title": SECTION_TITLES[key],
                "paragraphs": paragraphs or [],
                "items": items or [],
            }

    add_section(
        "executive_summary",
        paragraphs=[
            f"This report summarizes {counts['selected_findings']} selected finding(s) "
            f"from research iteration {iteration.iteration_number}.",
            f"Evidence records: {counts['sources']}; simulated findings: {counts['simulated_findings']}.",
        ],
    )
    company_values = [
        f"{label}: {company.get(key)}"
        for key, label in (
            ("name", "Company"),
            ("industry", "Industry"),
            ("website", "Website"),
            ("description", "Description"),
        )
        if company.get(key)
    ]
    add_section("company_overview", paragraphs=company_values)
    add_section("competitor_profiles", items=competitor_payloads)
    add_section(
        "methodology",
        paragraphs=[
            f"Objective: {job.objective}",
            f"Iteration: {iteration.iteration_number}",
            f"Provider mode: {iteration.provider_mode}",
        ],
    )
    findings_by_category: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in finding_payloads:
        key = CATEGORY_SECTIONS.get(item["category"].casefold())
        if key:
            findings_by_category[key].append(item)
    for key in dict.fromkeys(CATEGORY_SECTIONS.values()):
        add_section(key, items=findings_by_category.get(key, []))
    add_section("key_findings", items=finding_payloads)
    add_section(
        "conflicts_uncertainties",
        items=[
            item
            for item in finding_payloads
            if item["finding_type"] in {"UNCERTAIN", "CONFLICTING"}
            or item["confidence_level"] in {"LOW", "UNKNOWN"}
        ],
    )
    add_section("evidence_sources", items=list(sources.values()))
    add_section("research_limitations", items=[{"note": note} for note in limitations])

    omitted_sections = sorted(set(selected_sections) - set(available_sections))
    if omitted_sections:
        limitations.append(
            "Requested sections were omitted because supporting saved data was unavailable: "
            + ", ".join(SECTION_TITLES[key] for key in omitted_sections)
            + "."
        )
        if "research_limitations" in available_sections:
            available_sections["research_limitations"]["items"] = [
                {"note": note} for note in limitations
            ]

    return {
        "title": title,
        "report_type": report_type,
        "objective": job.objective,
        "research_job_id": str(job.id),
        "iteration_id": str(iteration.id),
        "iteration_number": iteration.iteration_number,
        "provider_name": iteration.provider_name,
        "model_name": iteration.model_name,
        "provider_mode": iteration.provider_mode,
        "company": company,
        "competitors": competitor_payloads,
        "counts": counts,
        "generated_at": utc_now().isoformat(),
        "is_simulated": bool(simulated_count or any(item["is_simulated"] for item in sources.values())),
        "findings": finding_payloads,
        "sources": [
            {"reference": reference_by_source_id[source_id], **source}
            for source_id, source in sources.items()
        ],
        "sections": list(available_sections.values()),
        "limitations": limitations,
    }


def _default_sections(job: ResearchJob, competitors: list[Competitor]) -> list[ReportSection]:
    sections: list[ReportSection] = [
        "executive_summary",
        "methodology",
        "key_findings",
        "evidence_sources",
        "conflicts_uncertainties",
        "research_limitations",
    ]
    if job.context_snapshot:
        sections.insert(1, "company_overview")
    if competitors:
        sections.insert(2, "competitor_profiles")
    return sections


def _create_version(
    db: Session,
    *,
    actor: UserAccount,
    report: Report,
    job: ResearchJob,
    iteration: ResearchIteration,
    findings: list[ResearchFinding],
    competitors: list[Competitor],
    selected_sections: Sequence[str],
) -> ReportVersion:
    latest = db.scalar(
        select(func.max(ReportVersion.version_number)).where(
            ReportVersion.owner_user_id == actor.id,
            ReportVersion.report_id == report.id,
        )
    )
    version_number = int(latest or 0) + 1
    content = _build_report_content(
        db,
        title=report.title,
        report_type=report.report_type,
        job=job,
        iteration=iteration,
        findings=findings,
        competitors=competitors,
        selected_sections=list(selected_sections),
    )
    version = ReportVersion(
        owner_user_id=actor.id,
        report_id=report.id,
        research_job_id=job.id,
        iteration_id=iteration.id,
        version_number=version_number,
        selected_sections=selected_sections,
        content=content,
        status="GENERATING",
        created_at=utc_now(),
    )
    db.add(version)
    db.flush()
    db.add_all(
        [
            ReportVersionFinding(
                owner_user_id=actor.id,
                report_id=report.id,
                report_version_id=version.id,
                research_job_id=job.id,
                iteration_id=iteration.id,
                finding_id=finding.id,
                created_at=utc_now(),
            )
            for finding in findings
        ]
    )
    return version


def _spreadsheet_safe(value: Any) -> Any:
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def _render_csv(content: dict[str, Any]) -> bytes:
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(
        [
            "finding_id",
            "title",
            "statement",
            "explanation",
            "category",
            "finding_type",
            "confidence_level",
            "review_status",
            "is_simulated",
            "source_references",
        ]
    )
    for finding in content["findings"]:
        writer.writerow(
            [
                _spreadsheet_safe(finding["id"]),
                _spreadsheet_safe(finding["title"]),
                _spreadsheet_safe(finding["statement"]),
                _spreadsheet_safe(finding["explanation"]),
                _spreadsheet_safe(finding["category"]),
                _spreadsheet_safe(finding["finding_type"]),
                _spreadsheet_safe(finding["confidence_level"]),
                _spreadsheet_safe(finding["review_status"]),
                finding["is_simulated"],
                _spreadsheet_safe(", ".join(item["reference"] for item in finding["evidence"])),
            ]
        )
    output.seek(0)
    return output.getvalue().encode("utf-8-sig")


def _render_xlsx(content: dict[str, Any]) -> bytes:
    from openpyxl import Workbook

    workbook = Workbook()
    findings_sheet = workbook.active
    if findings_sheet is None:
        raise ReportGenerationError("Unable to create the report workbook")
    findings_sheet.title = "Findings"
    findings_sheet.append(
        [
            "Finding ID",
            "Title",
            "Statement",
            "Explanation",
            "Category",
            "Type",
            "Confidence",
            "Review status",
            "Simulated",
            "Source references",
        ]
    )
    for finding in content["findings"]:
        findings_sheet.append(
            [
                finding["id"],
                finding["title"],
                finding["statement"],
                finding["explanation"],
                finding["category"],
                finding["finding_type"],
                finding["confidence_level"],
                finding["review_status"],
                finding["is_simulated"],
                ", ".join(item["reference"] for item in finding["evidence"]),
            ]
        )
    for row in findings_sheet.iter_rows():
        for cell in row:
            if isinstance(cell.value, str):
                cell.value = _spreadsheet_safe(cell.value)
                cell.data_type = "s"
    evidence_sheet = workbook.create_sheet("Evidence")
    evidence_sheet.append(
        ["Reference", "Source", "Type", "URL", "Excerpt", "Access status", "Simulated"]
    )
    for source in content["sources"]:
        evidence_sheet.append(
            [
                source["reference"],
                source["label"],
                source["source_type"],
                source["url"] or "",
                source["excerpt"],
                source["access_status"],
                source["is_simulated"],
            ]
        )
    for row in evidence_sheet.iter_rows():
        for cell in row:
            if isinstance(cell.value, str):
                cell.value = _spreadsheet_safe(cell.value)
                cell.data_type = "s"
    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


def _render_docx(content: dict[str, Any]) -> bytes:
    from docx import Document

    document = Document()
    document.add_heading(content["title"], level=0)
    document.add_paragraph(f"Report type: {content['report_type']}")
    document.add_paragraph(f"Research objective: {content['objective']}")
    for section in content["sections"]:
        document.add_heading(section["title"], level=1)
        for paragraph in section["paragraphs"]:
            document.add_paragraph(paragraph)
        for item in section["items"]:
            if isinstance(item, dict):
                if "title" in item:
                    document.add_paragraph(
                        f"{item['title']}: {item.get('statement', item.get('name', ''))}",
                        style="List Bullet",
                    )
                elif "note" in item:
                    document.add_paragraph(item["note"], style="List Bullet")
                else:
                    document.add_paragraph(
                        f"{item.get('reference', '')} {item.get('label', '')}: "
                        f"{item.get('url') or item.get('excerpt', '')}",
                        style="List Bullet",
                    )
    output = io.BytesIO()
    document.save(output)
    return output.getvalue()


def _render_pdf(content: dict[str, Any]) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import inch
    from reportlab.platypus import (
        SimpleDocTemplate,
        Paragraph,
        Spacer,
        Table,
        TableStyle,
    )

    output = io.BytesIO()
    document = SimpleDocTemplate(
        output,
        pagesize=letter,
        rightMargin=0.65 * inch,
        leftMargin=0.65 * inch,
        topMargin=0.65 * inch,
        bottomMargin=0.65 * inch,
    )
    styles = getSampleStyleSheet()
    story = [
        Paragraph(escape(content["title"]), styles["Title"]),
        Paragraph(escape(content["report_type"].replace("_", " ").title()), styles["Heading2"]),
        Paragraph(escape(content["objective"]), styles["BodyText"]),
        Spacer(1, 0.2 * inch),
    ]
    for section in content["sections"]:
        story.append(Paragraph(escape(section["title"]), styles["Heading1"]))
        for paragraph in section["paragraphs"]:
            story.append(Paragraph(escape(paragraph), styles["BodyText"]))
        for item in section["items"]:
            if isinstance(item, dict):
                if "title" in item:
                    line = f"{item['title']}: {item.get('statement', item.get('name', ''))}"
                elif "note" in item:
                    line = item["note"]
                else:
                    line = (
                        f"{item.get('reference', '')} {item.get('label', '')} "
                        f"{item.get('url') or item.get('excerpt', '')}"
                    )
                story.append(Paragraph(escape(str(line)), styles["BodyText"]))
                story.append(Spacer(1, 0.06 * inch))
    rows = [["Metric", "Count"]] + [
        [escape(key.replace("_", " ").title()), str(value)]
        for key, value in content["counts"].items()
    ]
    table = Table(rows, repeatRows=1, hAlign="LEFT")
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#ece8fa")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#39305f")),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#d8d6e5")),
                ("PADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.insert(3, table)
    document.build(story)
    return output.getvalue()


def _render_export(content: dict[str, Any], export_format: str) -> tuple[bytes, str, str]:
    content_type, extension = FORMAT_DETAILS[export_format]
    if export_format == "CSV":
        data = _render_csv(content)
    elif export_format == "XLSX":
        data = _render_xlsx(content)
    elif export_format == "DOCX":
        data = _render_docx(content)
    elif export_format == "PDF":
        data = _render_pdf(content)
    else:
        raise ReportGenerationError("Unsupported report export format")
    if not data:
        raise ReportGenerationError("Report export produced an empty file")
    return data, content_type, extension


def _safe_report_filename(title: str, version_number: int, extension: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", title).strip(".-_")[:100]
    if not stem:
        stem = "research-report"
    return f"{stem}-v{version_number}.{extension}"


def _check_export_access(db, owner_id, version_number):
    from app.api.v1.deps import has_feature_permission
    owner = db.get(UserAccount, owner_id, populate_existing=True)
    if not owner or not owner.is_active or not all(
        has_feature_permission(db, owner, "reports", action)
        for action in (("read", "create", "version.create") if version_number > 1 else ("read", "create"))
    ):
        raise ReportGenerationError("Report permission was revoked.")


def _generate_exports(
    db: Session,
    *,
    report: Report,
    version: ReportVersion,
    formats: Sequence[str],
) -> None:
    storage = get_file_storage()
    stored_keys: list[str] = []
    try:
        _check_export_access(db, report.owner_user_id, version.version_number)
        for export_format in formats:
            data, content_type, extension = _render_export(version.content, export_format)
            asset_id = uuid.uuid4()
            storage_key = (
                f"{report.owner_user_id}/{utc_now().strftime('%Y%m%dT%H%M%S%fZ')}/"
                f"permanent/{asset_id.hex}.{extension}"
            )
            storage.save_bytes(storage_key, data)
            stored_keys.append(storage_key)
            asset = FileAsset(
                id=asset_id,
                owner_user_id=report.owner_user_id,
                company_context_id=report.company_context_id,
                research_job_id=report.research_job_id,
                category="GENERATED_REPORT",
                original_filename=_safe_report_filename(report.title, version.version_number, extension),
                content_type=content_type,
                size_bytes=len(data),
                storage_key=storage_key,
                created_at=utc_now(),
            )
            db.add(asset)
            db.flush()
            db.add(
                ReportVersionFile(
                    owner_user_id=report.owner_user_id,
                    report_id=report.id,
                    report_version_id=version.id,
                    research_job_id=report.research_job_id,
                    iteration_id=version.iteration_id,
                    file_asset_id=asset.id,
                    format=export_format,
                    created_at=utc_now(),
                )
            )
        _check_export_access(db, report.owner_user_id, version.version_number)
        version.status = "READY"
        version.error_message = None
        version.completed_at = utc_now()
        report.status = "READY"
        report.updated_at = utc_now()
        db.commit()
    except (ReportGenerationError, ImportError, OSError, SQLAlchemyError) as exc:
        db.rollback()
        for storage_key in stored_keys:
            try:
                storage.delete(storage_key)
            except OSError:
                logger.exception("Unable to remove a partial report export")
        failed_version = db.get(ReportVersion, version.id)
        failed_report = db.get(Report, report.id)
        if failed_version is not None:
            failed_version.status = "FAILED"
            failed_version.error_message = "Report export failed; no generated file is available."
        if failed_report is not None:
            failed_report.status = "FAILED"
            failed_report.updated_at = utc_now()
        db.commit()
        logger.exception("Report export failed", extra={"report_id": str(report.id)})
        raise ReportGenerationError(
            "Report export failed; retry by creating a new report version."
        ) from exc


def _generate_exports_background(
    report_id: uuid.UUID,
    version_id: uuid.UUID,
    formats: list[str],
) -> None:
    with session_scope(get_sessionmaker()) as db:
        report = db.scalar(select(Report).where(Report.id == report_id))
        version = db.scalar(select(ReportVersion).where(ReportVersion.id == version_id))
        if report is None or version is None:
            raise ReportGenerationError("Queued report version no longer exists")
        _generate_exports(db, report=report, version=version, formats=formats)


def _schedule_exports(
    db: Session,
    *,
    report: Report,
    version: ReportVersion,
    formats: Sequence[str],
    finding_count: int,
    background_tasks: BackgroundTasks | None,
) -> None:
    if finding_count > ASYNC_FINDING_THRESHOLD and background_tasks is not None:
        background_tasks.add_task(
            _generate_exports_background,
            report.id,
            version.id,
            list(formats),
        )
    else:
        _generate_exports(db, report=report, version=version, formats=list(formats))


def create_report(
    db: Session,
    actor: UserAccount,
    request: ReportCreateRequest,
    background_tasks: BackgroundTasks | None = None,
) -> dict[str, Any]:
    require_research_feature(db, actor, "write")
    formats = list(dict.fromkeys(request.formats))
    if len(formats) != len(request.formats):
        raise HTTPException(status_code=422, detail="Report formats must be unique")
    job, iteration = _load_iteration(
        db,
        owner_id=actor.id,
        job_id=request.research_job_id,
        iteration_id=request.iteration_id,
    )
    findings = _load_findings(
        db,
        owner_id=actor.id,
        job_id=job.id,
        iteration_id=iteration.id,
        finding_ids=request.finding_ids,
    )
    competitors = _load_competitors(
        db,
        owner_id=actor.id,
        job=job,
        competitor_ids=request.competitor_ids,
    )
    _validate_report_type(
        request.report_type,
        job=job,
        findings=findings,
        competitors=competitors,
    )
    selected_sections = list(request.sections) or _default_sections(job, competitors)
    if len(set(selected_sections)) != len(selected_sections):
        raise HTTPException(status_code=422, detail="Report sections must be unique")
    report = Report(
        owner_user_id=actor.id,
        company_context_id=job.company_context_id,
        research_job_id=job.id,
        iteration_id=iteration.id,
        title=request.title.strip(),
        report_type=request.report_type,
        competitor_ids=[str(item.id) for item in competitors],
        status="GENERATING",
        created_at=utc_now(),
        updated_at=utc_now(),
    )
    if not report.title:
        raise HTTPException(status_code=422, detail="Report title cannot be blank")
    db.add(report)
    db.flush()
    version = _create_version(
        db,
        actor=actor,
        report=report,
        job=job,
        iteration=iteration,
        findings=findings,
        competitors=competitors,
        selected_sections=selected_sections,
    )
    db.add(
        AuditEvent(
            actor_user_id=actor.id,
            subject_owner_id=actor.id,
            action="research.report_created",
            entity_type="report",
            entity_id=report.id,
            details={
                "report_type": request.report_type,
                "research_job_id": str(job.id),
                "iteration_id": str(iteration.id),
                "version_number": version.version_number,
            },
            created_at=utc_now(),
        )
    )
    db.commit()
    _schedule_exports(
        db,
        report=report,
        version=version,
        formats=formats,
        finding_count=len(findings),
        background_tasks=background_tasks,
    )
    db.refresh(report)
    from app.api.v1.deps import has_feature_permission
    return serialize_report(db, report, include_versions=True,
                            allow_content=has_feature_permission(db, actor, "reports", "version.preview"))


def create_report_version(
    db: Session,
    actor: UserAccount,
    report_id: uuid.UUID,
    request: ReportVersionCreateRequest,
    background_tasks: BackgroundTasks | None = None,
) -> dict[str, Any]:
    require_research_feature(db, actor, "write")
    report = db.scalar(
        select(Report).where(
            Report.id == report_id,
            Report.owner_user_id == actor.id,
        )
    )
    if report is None:
        raise _not_found()
    formats = list(dict.fromkeys(request.formats))
    if len(formats) != len(request.formats):
        raise HTTPException(status_code=422, detail="Report formats must be unique")
    job, iteration = _load_iteration(
        db,
        owner_id=actor.id,
        job_id=report.research_job_id,
        iteration_id=request.iteration_id,
    )
    findings = _load_findings(
        db,
        owner_id=actor.id,
        job_id=job.id,
        iteration_id=iteration.id,
        finding_ids=request.finding_ids,
    )
    competitor_ids = (
        request.competitor_ids
        if request.competitor_ids is not None
        else [uuid.UUID(item) for item in (report.competitor_ids or [])]
    )
    competitors = _load_competitors(
        db,
        owner_id=actor.id,
        job=job,
        competitor_ids=competitor_ids,
    )
    _validate_report_type(
        report.report_type,
        job=job,
        findings=findings,
        competitors=competitors,
    )
    selected_sections = list(request.sections) or _default_sections(job, competitors)
    if len(set(selected_sections)) != len(selected_sections):
        raise HTTPException(status_code=422, detail="Report sections must be unique")
    report.iteration_id = iteration.id
    report.competitor_ids = [str(item.id) for item in competitors]
    report.status = "GENERATING"
    report.updated_at = utc_now()
    version = _create_version(
        db,
        actor=actor,
        report=report,
        job=job,
        iteration=iteration,
        findings=findings,
        competitors=competitors,
        selected_sections=selected_sections,
    )
    db.add(
        AuditEvent(
            actor_user_id=actor.id,
            subject_owner_id=actor.id,
            action="research.report_version_created",
            entity_type="report",
            entity_id=report.id,
            details={"version_number": version.version_number, "iteration_id": str(iteration.id)},
            created_at=utc_now(),
        )
    )
    db.commit()
    _schedule_exports(
        db,
        report=report,
        version=version,
        formats=formats,
        finding_count=len(findings),
        background_tasks=background_tasks,
    )
    db.refresh(report)
    from app.api.v1.deps import has_feature_permission
    return serialize_report(db, report, include_versions=True,
                            allow_content=has_feature_permission(db, actor, "reports", "version.preview"))


def serialize_file(asset: FileAsset, version_file: ReportVersionFile | None = None) -> dict[str, Any]:
    return {
        "id": str(asset.id),
        "filename": asset.original_filename,
        "category": asset.category,
        "content_type": asset.content_type,
        "size_bytes": asset.size_bytes,
        "created_at": asset.created_at.isoformat(),
        "company_context_id": str(asset.company_context_id) if asset.company_context_id else None,
        "research_job_id": str(asset.research_job_id) if asset.research_job_id else None,
        "report_version_id": str(version_file.report_version_id) if version_file else None,
        "format": version_file.format if version_file else None,
        "download_url": f"/api/v1/files/{asset.id}/download",
    }


def _serialize_version(
    db: Session,
    version: ReportVersion,
    *,
    include_content: bool = True,
) -> dict[str, Any]:
    files = db.execute(
        select(ReportVersionFile, FileAsset)
        .join(FileAsset, FileAsset.id == ReportVersionFile.file_asset_id)
        .where(
            ReportVersionFile.owner_user_id == version.owner_user_id,
            ReportVersionFile.report_version_id == version.id,
        )
        .order_by(ReportVersionFile.format)
    ).all()
    return {
        "id": str(version.id),
        "version_number": version.version_number,
        "iteration_id": str(version.iteration_id),
        "research_job_id": str(version.research_job_id),
        "status": version.status,
        "error_message": version.error_message,
        "created_at": version.created_at.isoformat(),
        "completed_at": version.completed_at.isoformat() if version.completed_at else None,
        "selected_sections": version.selected_sections,
        "content": version.content if include_content else None,
        "files": [serialize_file(asset, version_file) for version_file, asset in files],
    }


def serialize_report(
    db: Session,
    report: Report,
    *,
    include_versions: bool = False,
    allow_content: bool = True,
) -> dict[str, Any]:
    versions_query = (
        select(ReportVersion)
        .where(
            ReportVersion.owner_user_id == report.owner_user_id,
            ReportVersion.report_id == report.id,
        )
        .order_by(ReportVersion.version_number.desc())
    )
    if not include_versions:
        versions_query = versions_query.limit(1)
    versions = db.scalars(versions_query).all()
    serialized_versions = [
        _serialize_version(db, item, include_content=include_versions and allow_content)
        for item in versions
    ]
    return {
        "id": str(report.id),
        "title": report.title,
        "report_type": report.report_type,
        "status": report.status,
        "company_context_id": str(report.company_context_id) if report.company_context_id else None,
        "research_job_id": str(report.research_job_id),
        "iteration_id": str(report.iteration_id),
        "competitor_ids": report.competitor_ids,
        "created_at": report.created_at.isoformat(),
        "updated_at": report.updated_at.isoformat(),
        "latest_version": serialized_versions[0] if serialized_versions else None,
        "versions": serialized_versions if include_versions else [],
    }


def list_reports(
    db: Session,
    actor: UserAccount,
    *,
    search: str | None,
    report_type: str | None,
    status_filter: str | None,
    sort_by: str,
    sort_order: str,
    limit: int,
    offset: int,
) -> dict[str, Any]:
    require_research_feature(db, actor, "read")
    query = select(Report).where(Report.owner_user_id == actor.id)
    count_query = select(func.count(Report.id)).where(Report.owner_user_id == actor.id)
    if search:
        predicate = Report.title.contains(search, autoescape=True)
        query = query.where(predicate)
        count_query = count_query.where(predicate)
    if report_type:
        query = query.where(Report.report_type == report_type)
        count_query = count_query.where(Report.report_type == report_type)
    if status_filter:
        query = query.where(Report.status == status_filter)
        count_query = count_query.where(Report.status == status_filter)
    sort_columns = {
        "created_at": Report.created_at,
        "updated_at": Report.updated_at,
        "title": Report.title,
        "report_type": Report.report_type,
        "status": Report.status,
    }
    order_column = sort_columns[sort_by]
    query = query.order_by(order_column.asc() if sort_order == "asc" else order_column.desc())
    rows = db.scalars(query.offset(offset).limit(limit)).all()
    return {
        "items": [serialize_report(db, report) for report in rows],
        "total": db.scalar(count_query) or 0,
        "limit": limit,
        "offset": offset,
    }


def get_report(
    db: Session,
    actor: UserAccount,
    report_id: uuid.UUID,
) -> dict[str, Any]:
    require_research_feature(db, actor, "read")
    report = db.scalar(
        select(Report).where(
            Report.id == report_id,
            Report.owner_user_id == actor.id,
        )
    )
    if report is None:
        raise _not_found()
    from app.api.v1.deps import has_feature_permission
    return serialize_report(db, report, include_versions=True,
                            allow_content=has_feature_permission(db, actor, "reports", "version.preview"))


def get_report_version(
    db: Session,
    actor: UserAccount,
    report_id: uuid.UUID,
    version_id: uuid.UUID,
) -> tuple[Report, ReportVersion]:
    require_research_feature(db, actor, "read")
    report = db.scalar(
        select(Report).where(
            Report.id == report_id,
            Report.owner_user_id == actor.id,
        )
    )
    version = db.scalar(
        select(ReportVersion).where(
            ReportVersion.id == version_id,
            ReportVersion.report_id == report_id,
            ReportVersion.owner_user_id == actor.id,
        )
    )
    if report is None or version is None:
        raise _not_found()
    return report, version


def list_files(
    db: Session,
    actor: UserAccount,
    *,
    search: str | None,
    category: str | None,
    sort_by: str,
    sort_order: str,
    limit: int,
    offset: int,
) -> dict[str, Any]:
    require_research_feature(db, actor, "read")
    query = select(FileAsset).where(
        FileAsset.owner_user_id == actor.id,
        FileAsset.category.in_(VISIBLE_FILE_CATEGORIES),
    )
    count_query = select(func.count(FileAsset.id)).where(
        FileAsset.owner_user_id == actor.id,
        FileAsset.category.in_(VISIBLE_FILE_CATEGORIES),
    )
    if category:
        query = query.where(FileAsset.category == category)
        count_query = count_query.where(FileAsset.category == category)
    if search:
        predicate = FileAsset.original_filename.contains(search, autoescape=True)
        query = query.where(predicate)
        count_query = count_query.where(predicate)
    sort_columns = {
        "created_at": FileAsset.created_at,
        "filename": FileAsset.original_filename,
        "category": FileAsset.category,
    }
    order_column = sort_columns[sort_by]
    query = query.order_by(order_column.asc() if sort_order == "asc" else order_column.desc())
    assets = db.scalars(query.offset(offset).limit(limit)).all()
    item_results = []
    for asset in assets:
        version_file = db.scalar(
            select(ReportVersionFile).where(
                ReportVersionFile.owner_user_id == actor.id,
                ReportVersionFile.file_asset_id == asset.id,
            )
        ) if asset.category == "GENERATED_REPORT" else None
        item_results.append(serialize_file(asset, version_file))
    return {
        "items": item_results,
        "total": db.scalar(count_query) or 0,
        "limit": limit,
        "offset": offset,
        "categories": list(VISIBLE_FILE_CATEGORIES),
    }


def get_file_asset(db: Session, actor: UserAccount, file_id: uuid.UUID) -> FileAsset:
    require_research_feature(db, actor, "read")
    asset = db.scalar(
        select(FileAsset).where(
            FileAsset.id == file_id,
            FileAsset.owner_user_id == actor.id,
            FileAsset.category.in_(VISIBLE_FILE_CATEGORIES),
        )
    )
    if asset is None:
        raise _not_found()
    return asset


def preview_file(db: Session, actor: UserAccount, file_id: uuid.UUID) -> dict[str, Any]:
    asset = get_file_asset(db, actor, file_id)
    if asset.category == "GENERATED_REPORT":
        from app.api.v1.deps import require_operation
        require_operation(db, actor, "reports", "version.preview")
        version_file = db.scalar(
            select(ReportVersionFile).where(
                ReportVersionFile.owner_user_id == actor.id,
                ReportVersionFile.file_asset_id == asset.id,
            )
        )
        if version_file is None:
            raise _not_found()
        report = db.scalar(
            select(Report).where(
                Report.id == version_file.report_id,
                Report.owner_user_id == actor.id,
            )
        )
        version = db.scalar(
            select(ReportVersion).where(
                ReportVersion.id == version_file.report_version_id,
                ReportVersion.owner_user_id == actor.id,
            )
        )
        if report is None or version is None:
            raise _not_found()
        return {
            "file": serialize_file(asset, version_file),
            "report": serialize_report(db, report),
            "content": version.content,
        }
    document = db.scalar(
        select(CompanyDocument).where(
            CompanyDocument.file_asset_id == asset.id,
            CompanyDocument.owner_user_id == actor.id,
        )
    )
    if document is None:
        raise _not_found()
    return {
        "file": serialize_file(asset),
        "text": extract_document_text(asset)[:12000],
    }


def download_file_response(db: Session, actor: UserAccount, file_id: uuid.UUID):
    from fastapi.responses import FileResponse

    asset = get_file_asset(db, actor, file_id)
    if asset.category == "COMPANY_DOCUMENT":
        from app.api.v1.deps import require_operation
        require_operation(db, actor, "company_context", "document.download")
    storage = get_file_storage()
    try:
        path = storage.resolve(asset.storage_key)
    except ValueError as exc:
        raise _not_found() from exc
    if not path.is_file():
        raise _not_found()
    media_types = {
        ".pdf": "application/pdf",
        ".docx": FORMAT_DETAILS["DOCX"][0],
        ".xlsx": FORMAT_DETAILS["XLSX"][0],
        ".csv": "text/csv",
        ".txt": "text/plain",
        ".md": "text/markdown",
    }
    extension = "." + asset.original_filename.rsplit(".", 1)[-1].casefold() if "." in asset.original_filename else ""
    media_type = media_types.get(extension, "application/octet-stream")
    return FileResponse(
        path,
        media_type=media_type,
        filename=asset.original_filename,
        headers={"X-Content-Type-Options": "nosniff"},
    )


def serialize_report_options(db: Session, actor: UserAccount) -> dict[str, Any]:
    require_research_feature(db, actor, "read")
    jobs = db.scalars(
        select(ResearchJob)
        .where(
            ResearchJob.owner_user_id == actor.id,
            ResearchJob.status == "COMPLETED",
        )
        .order_by(ResearchJob.updated_at.desc())
        .limit(100)
    ).all()
    job_ids = [job.id for job in jobs]
    iterations = (
        db.scalars(
            select(ResearchIteration)
            .join(ResearchJob, ResearchJob.id == ResearchIteration.research_job_id)
            .where(
                ResearchJob.id.in_(job_ids),
                ResearchJob.owner_user_id == actor.id,
                ResearchIteration.owner_user_id == actor.id,
                ResearchIteration.iteration_number == ResearchJob.current_iteration,
            )
        ).all()
        if job_ids
        else []
    )
    iteration_by_job = {iteration.research_job_id: iteration for iteration in iterations}
    try:
        competitor_ids = {
            uuid.UUID(str(competitor_id))
            for job in jobs
            for competitor_id in (job.competitor_ids or [])
        }
    except (TypeError, ValueError) as exc:
        logger.error("Research job has an invalid saved competitor ID")
        raise HTTPException(status_code=500, detail="A research job contains invalid scope data") from exc
    competitors = (
        db.scalars(
            select(Competitor).where(
                Competitor.owner_user_id == actor.id,
                Competitor.approval_status == "APPROVED",
                Competitor.id.in_(competitor_ids),
            )
        ).all()
        if competitor_ids
        else []
    )
    competitors_by_id = {competitor.id: competitor for competitor in competitors}
    iteration_ids = [iteration.id for iteration in iterations]
    accepted_findings = (
        db.execute(
            select(
                ResearchFinding.research_job_id,
                ResearchFinding.category,
                ResearchFinding.competitor_id,
            ).where(
                ResearchFinding.owner_user_id == actor.id,
                ResearchFinding.iteration_id.in_(iteration_ids),
                ResearchFinding.review_status == "ACCEPTED",
            )
        ).all()
        if iteration_ids
        else []
    )
    findings_by_job: dict[uuid.UUID, list[tuple[str, uuid.UUID | None]]] = defaultdict(list)
    for research_job_id, category, competitor_id in accepted_findings:
        findings_by_job[research_job_id].append((category.casefold(), competitor_id))

    def available_report_types(job: ResearchJob) -> list[str]:
        findings = findings_by_job.get(job.id, [])
        scoped_competitors = {
            uuid.UUID(str(competitor_id))
            for competitor_id in (job.competitor_ids or [])
            if uuid.UUID(str(competitor_id)) in competitors_by_id
        }
        matched_competitors = {
            competitor_id
            for _, competitor_id in findings
            if competitor_id is not None and competitor_id in scoped_competitors
        }
        categories = {category for category, _ in findings}
        report_types = []
        if matched_competitors:
            report_types.append("COMPETITOR_ANALYSIS")
        if job.company_context_id and findings:
            report_types.append("COMPANY_RESEARCH")
        if len(matched_competitors) >= 2:
            report_types.append("COMPARATIVE_ANALYSIS")
        if categories.intersection(
            {"marketing_strategy", "market_positioning", "pricing_offers", "strengths_weaknesses"}
        ):
            report_types.append("MARKETING_STRATEGY_ANALYSIS")
        if categories.intersection({"social_media", "social_media_strategy"}):
            report_types.append("SOCIAL_MEDIA_ANALYSIS")
        return report_types

    return {
        "jobs": [
            {
                "id": str(job.id),
                "objective": job.objective,
                "company_context_id": str(job.company_context_id) if job.company_context_id else None,
                "context_snapshot": job.context_snapshot,
                "competitor_ids": job.competitor_ids,
                "competitors": [
                    {
                        "id": str(competitor_id),
                        "name": competitors_by_id[uuid.UUID(str(competitor_id))].name,
                    }
                    for competitor_id in (job.competitor_ids or [])
                    if uuid.UUID(str(competitor_id)) in competitors_by_id
                ],
                "current_iteration": job.current_iteration,
                "current_iteration_id": (
                    str(iteration_by_job[job.id].id) if job.id in iteration_by_job else None
                ),
                "available_report_types": available_report_types(job),
            }
            for job in jobs
        ],
        "report_types": [
            "COMPETITOR_ANALYSIS",
            "COMPANY_RESEARCH",
            "MARKETING_STRATEGY_ANALYSIS",
            "SOCIAL_MEDIA_ANALYSIS",
            "COMPARATIVE_ANALYSIS",
        ],
        "formats": list(FORMAT_DETAILS),
        "generation_mode": "background for more than 50 findings; synchronous otherwise",
    }
