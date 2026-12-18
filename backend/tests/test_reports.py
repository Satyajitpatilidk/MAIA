import uuid

from app.core.security import hash_password
from tests.identity_session import create_access_token
from app.db.revision13.base import utc_now
from app.db.revision13.models import (
    CompanyContext,
    ResearchEvidence,
    ResearchFinding,
    ResearchFindingEvidence,
    ResearchIteration,
    ResearchJob,
    UserAccount,
)
from app.modules.files.storage import LocalPrivateFileStorage


def _user(db, login: str, role: str = "SUPER_ADMIN"):
    user = UserAccount(
        id=uuid.uuid4(),
        username=login,
        user_role=role,
        login_id=login,
        password_hash=hash_password("phase-seven-test-password"),
        is_active=1,
        datecreated=utc_now(),
        datetimepc=utc_now(),
    )
    db.add(user)
    db.commit()
    return user, {"Authorization": f"Bearer {create_access_token(user.id, user.password_hash)}"}


def _research_fixture(db, owner: UserAccount):
    context = CompanyContext(
        id=uuid.uuid4(),
        owner_user_id=owner.id,
        name="Northstar Analytics",
        industry="Market research",
        description="A test company profile.",
        profile={},
    )
    db.add(context)
    db.flush()
    job = ResearchJob(
        id=uuid.uuid4(),
        owner_user_id=owner.id,
        company_context_id=context.id,
        context_snapshot={
            "name": context.name,
            "industry": context.industry,
            "description": context.description,
        },
        objective="Document the company's market positioning",
        status="COMPLETED",
        competitor_ids=[],
        source_ids=[],
        geographic_scope={},
        research_focus=["Market positioning"],
        user_constraints=[],
        current_iteration=1,
        created_at=utc_now(),
        updated_at=utc_now(),
        completed_at=utc_now(),
    )
    db.add(job)
    db.flush()
    iteration = ResearchIteration(
        id=uuid.uuid4(),
        owner_user_id=owner.id,
        research_job_id=job.id,
        iteration_number=1,
        status="COMPLETED",
        plan={},
        provider_name="deterministic_fake",
        model_name="test-model",
        provider_mode="MOCK",
        token_usage={},
        created_at=utc_now(),
        completed_at=utc_now(),
    )
    db.add(iteration)
    db.flush()
    finding = ResearchFinding(
        id=uuid.uuid4(),
        owner_user_id=owner.id,
        research_job_id=job.id,
        iteration_id=iteration.id,
        title="Positioning statement",
        summary="The company focuses on evidence-led market research.",
        explanation="Saved in the selected Company Context.",
        category="market_positioning",
        finding_type="OBSERVED_FACT",
        confidence_level="HIGH",
        confidence_explanation="Directly provided company context.",
        evidence_strength="HIGH",
        independent_source_count=1,
        is_simulated=False,
        review_status="ACCEPTED",
        first_observed_at=utc_now(),
        last_observed_at=utc_now(),
        created_at=utc_now(),
    )
    db.add(finding)
    db.flush()
    evidence = ResearchEvidence(
        id=uuid.uuid4(),
        owner_user_id=owner.id,
        research_job_id=job.id,
        iteration_id=iteration.id,
        source_ref="company-context:positioning",
        source_type="COMPANY_CONTEXT",
        source_label="Company Context",
        original_url=None,
        relevant_excerpt="Evidence-led market research",
        collected_at=utc_now(),
        agent_name="reader",
        access_status="AVAILABLE",
        is_simulated=False,
        created_at=utc_now(),
    )
    db.add(evidence)
    db.flush()
    db.add(
        ResearchFindingEvidence(
            id=uuid.uuid4(),
            owner_user_id=owner.id,
            research_job_id=job.id,
            iteration_id=iteration.id,
            finding_id=finding.id,
            evidence_id=evidence.id,
            created_at=utc_now(),
        )
    )
    pending = ResearchFinding(
        id=uuid.uuid4(),
        owner_user_id=owner.id,
        research_job_id=job.id,
        iteration_id=iteration.id,
        title="Pending observation",
        summary="Awaiting review.",
        explanation="",
        category="market_positioning",
        finding_type="UNCERTAIN",
        confidence_level="UNKNOWN",
        confidence_explanation="",
        evidence_strength="UNKNOWN",
        independent_source_count=0,
        is_simulated=False,
        review_status="PENDING",
        first_observed_at=utc_now(),
        last_observed_at=utc_now(),
        created_at=utc_now(),
    )
    db.add(pending)
    db.commit()
    return context, job, iteration, finding, pending


def test_report_creation_export_preview_download_and_owner_isolation(
    client, db_session, monkeypatch, tmp_path
):
    owner, owner_headers = _user(db_session, "phase-seven-owner", "USER")
    _, other_headers = _user(db_session, "phase-seven-other")
    _, job, iteration, finding, pending = _research_fixture(db_session, owner)
    monkeypatch.setattr(
        "app.modules.reports.service.get_file_storage",
        lambda: LocalPrivateFileStorage(tmp_path / "private"),
    )

    options = client.get("/api/v1/reports/options", headers=owner_headers)
    assert options.status_code == 200, options.text
    available_job = next(item for item in options.json()["jobs"] if item["id"] == str(job.id))
    assert available_job["current_iteration_id"] == str(iteration.id)
    assert "COMPANY_RESEARCH" in available_job["available_report_types"]

    created = client.post(
        "/api/v1/reports",
        headers=owner_headers,
        json={
            "title": "Northstar Market Overview",
            "report_type": "COMPANY_RESEARCH",
            "research_job_id": str(job.id),
            "iteration_id": str(iteration.id),
            "finding_ids": [str(finding.id)],
            "sections": ["executive_summary", "key_findings", "evidence_sources"],
            "formats": ["PDF", "DOCX", "XLSX", "CSV"],
        },
    )
    assert created.status_code == 201, created.text
    report = created.json()
    assert report["status"] == "READY"
    assert report["latest_version"]["version_number"] == 1
    assert report["latest_version"]["content"]["sources"][0]["reference"] == "S1"
    assert {
        file["format"] for file in report["latest_version"]["files"]
    } == {"PDF", "DOCX", "XLSX", "CSV"}
    file_record = next(
        file for file in report["latest_version"]["files"] if file["format"] == "CSV"
    )

    preview = client.get(
        f"/api/v1/files/{file_record['id']}/preview",
        headers=owner_headers,
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["content"]["sections"][0]["key"] == "executive_summary"

    download = client.get(
        f"/api/v1/files/{file_record['id']}/download",
        headers=owner_headers,
    )
    assert download.status_code == 200
    assert b"Positioning statement" in download.content
    assert client.get(
        f"/api/v1/reports/{report['id']}",
        headers=other_headers,
    ).status_code == 404
    assert client.get(
        f"/api/v1/files/{file_record['id']}/download",
        headers=other_headers,
    ).status_code == 404

    second_version = client.post(
        f"/api/v1/reports/{report['id']}/versions",
        headers=owner_headers,
        json={
            "iteration_id": str(iteration.id),
            "finding_ids": [str(finding.id)],
            "formats": ["CSV"],
        },
    )
    assert second_version.status_code == 201, second_version.text
    assert second_version.json()["latest_version"]["version_number"] == 2
    assert len(second_version.json()["versions"]) == 2

    created_with_unaccepted_finding = client.post(
        "/api/v1/reports",
        headers=owner_headers,
        json={
            "title": "Unreviewed report",
            "report_type": "COMPANY_RESEARCH",
            "research_job_id": str(job.id),
            "iteration_id": str(iteration.id),
            "finding_ids": [str(pending.id)],
            "formats": ["CSV"],
        },
    )
    assert created_with_unaccepted_finding.status_code == 404
