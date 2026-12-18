"""Phase 6 structured findings, evidence and embedding boundary tests."""

import math
import uuid
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select

from app.core.config import Settings
from app.core.security import hash_password
from tests.identity_session import create_access_token
from app.modules.competitors.discovery_provider import (
    company_website_reference,
    exa_evidence_reference,
)
from app.db.revision13.base import utc_now
from app.db.revision13.models import (
    Competitor,
    ResearchEvidence,
    ResearchFinding,
    ResearchFindingEvidence,
    ResearchFindingRelation,
    ResearchFindingReview,
    UserAccount,
)
from app.db.session import session_scope
from app.modules.research import execution as research_execution
from app.modules.research import graph as research_graph
from app.modules.research.agents import AgentResult, FindingDraft
from app.modules.research.embeddings import EmbeddingManager, EmbeddingVector, VectorMatch
from app.modules.research.findings import EvidenceManager


def _user(db, login: str):
    user = UserAccount(
        id=uuid.uuid4(),
        username=login,
        user_role="USER",
        login_id=login,
        password_hash=hash_password("phase-six-test-password"),
        is_active=1,
        datecreated=utc_now(),
        datetimepc=utc_now(),
    )
    db.add(user)
    db.commit()
    return user, {"Authorization": f"Bearer {create_access_token(user.id, user.password_hash)}"}


def _configure_research(monkeypatch, tmp_path):
    settings = Settings(
        DATABASE_URL="sqlite:///:memory:",
        APP_SIGNING_SECRET="phase-six-test-signing-secret-long-enough",
        RESEARCH_CHECKPOINT_URL=str(tmp_path / "phase-six-checkpoints.sqlite3"),
        RESEARCH_TASK_MODE="background",
    )
    monkeypatch.setattr("app.modules.research.service.get_settings", lambda: settings)
    monkeypatch.setattr("app.modules.research.execution.get_settings", lambda: settings)


def _competitor(db, owner_id):
    row = Competitor(
        owner_user_id=owner_id,
        name="Northwind Analytics",
        website="https://northwind.example",
        profile={"monthly_price": "$10/month"},
        approval_status="APPROVED",
        classification="DIRECT",
        normalized_key="northwind-analytics-phase-six",
        is_simulated=False,
        created_at=utc_now(),
        updated_at=utc_now(),
    )
    db.add(row)
    db.commit()
    return row


def test_exa_evidence_requires_discover_agent_and_matching_public_url(db_session) -> None:
    manager = EvidenceManager()
    url = "https://competitor.example.com/products"
    source_ref = exa_evidence_reference(url)
    arguments = {
        "db": db_session,
        "owner_id": uuid.uuid4(),
        "job": SimpleNamespace(),
        "task": SimpleNamespace(agent_name="discover", permitted_sources=[]),
        "source_ref": source_ref,
        "supplied_url": url,
        "provider_mode": "EXA",
    }

    source = manager._resolve_source(**arguments)

    assert source.source_type == "public_web_search"
    assert source.original_url == url
    assert source.simulated is False

    with pytest.raises(ValueError, match="validated public search result"):
        manager._resolve_source(**{**arguments, "supplied_url": "http://127.0.0.1/private"})
    with pytest.raises(ValueError, match="validated public search result"):
        manager._resolve_source(
            **{
                **arguments,
                "task": SimpleNamespace(agent_name="crawler", permitted_sources=[]),
            }
        )


def test_standalone_company_website_evidence_is_bound_to_submitted_site(db_session) -> None:
    manager = EvidenceManager()
    url = "https://acme.example/products"
    source_ref = company_website_reference(url)
    arguments = {
        "db": db_session,
        "owner_id": uuid.uuid4(),
        "job": SimpleNamespace(
            context_snapshot={"entry_mode": "standalone", "website": url},
        ),
        "task": SimpleNamespace(
            agent_name="discover",
            permitted_sources=[source_ref],
        ),
        "source_ref": source_ref,
        "supplied_url": url,
        "provider_mode": "SAFE_HTTP",
    }

    source = manager._resolve_source(**arguments)

    assert source.source_type == "user_supplied_company_website"
    assert source.original_url == url
    assert source.simulated is False
    with pytest.raises(ValueError, match="match the website submitted"):
        manager._resolve_source(
            **{**arguments, "supplied_url": "https://other.example/products"}
        )


def _create_job(client, headers, competitor):
    return client.post(
        "/api/v1/research/jobs",
        headers=headers,
        json={
            "objective": "Track the selected competitor's monthly product price",
            "competitor_ids": [str(competitor.id)],
            "research_focus": ["Pricing and Offers"],
        },
    )


def test_findings_conflicts_history_and_iteration_comparison(
    client, db_session, monkeypatch, tmp_path
):
    _configure_research(monkeypatch, tmp_path)
    owner, owner_headers = _user(db_session, "phase-six-owner")
    other, other_headers = _user(db_session, "phase-six-other")
    competitor = _competitor(db_session, owner.id)
    created = _create_job(client, owner_headers, competitor)
    assert created.status_code == 201, created.text
    job_id = created.json()["id"]
    first_iteration_id = created.json()["current_iteration_detail"]["id"]
    price_by_iteration = {1: "$10/month", 2: "$12/month", 3: "$10/month"}
    original_executor = research_graph.execute_registered_agent

    def deterministic_test_agent(*, name, context, db_sessionmaker):
        if name != "reader":
            return original_executor(
                name=name,
                context=context,
                db_sessionmaker=db_sessionmaker,
            )
        price = price_by_iteration[context.job.current_iteration]
        with session_scope(db_sessionmaker) as worker_db:
            row = worker_db.scalar(
                select(Competitor).where(
                    Competitor.id == competitor.id,
                    Competitor.owner_user_id == owner.id,
                )
            )
            row.profile = {"monthly_price": price}
            worker_db.commit()
        source_ref = f"competitor:{competitor.id}"
        return AgentResult(
            findings=[
                FindingDraft(
                    title="Monthly price",
                    summary=f"Monthly plan costs {price}.",
                    explanation="Directly transcribed from the owner-approved competitor profile.",
                    category="Pricing and Offers",
                    finding_type="OBSERVED_FACT",
                    claim_key="monthly_price",
                    evidence=[
                        {
                            "source_ref": source_ref,
                            "excerpt": f"Monthly price: {price}",
                        }
                    ],
                    source_refs=[source_ref],
                    confidence=0.99,
                )
            ],
            is_simulated=False,
        )

    monkeypatch.setattr(research_graph, "execute_registered_agent", deterministic_test_agent)
    started = client.post(f"/api/v1/research/jobs/{job_id}/start", headers=owner_headers)
    assert started.status_code == 200, started.text

    listed = client.get(
        f"/api/v1/research/jobs/{job_id}/findings",
        headers=owner_headers,
        params={
            "iteration_id": first_iteration_id,
            "category": "pricing_offers",
            "finding_type": "OBSERVED_FACT",
            "search": "$10",
        },
    )
    assert listed.status_code == 200, listed.text
    assert listed.json()["total"] == 1
    finding = listed.json()["items"][0]
    assert finding["category"] == "pricing_offers"
    assert finding["finding_type"] == "OBSERVED_FACT"
    assert finding["confidence_level"] == "LOW"
    assert finding["provider_reported_confidence"] == 0.99
    assert finding["evidence_count"] == 1

    detail_response = client.get(
        f"/api/v1/research/jobs/{job_id}/findings/{finding['id']}",
        headers=owner_headers,
    )
    assert detail_response.status_code == 200, detail_response.text
    detail = detail_response.json()
    assert detail["evidence_records"][0]["source_ref"] == f"competitor:{competitor.id}"
    assert detail["evidence_records"][0]["original_url"] is None
    assert detail["evidence_records"][0]["published_at"] is None
    assert detail["evidence_records"][0]["access_status"] == "AVAILABLE"
    assert detail["evidence_records"][0]["source_authority"] is None
    assert detail["evidence_records"][0]["relevant_excerpt"] == "Monthly price: $10/month"
    assert detail["first_observed_at"] == detail["last_observed_at"]
    assert client.get(
        f"/api/v1/research/jobs/{job_id}/findings/{finding['id']}",
        headers=other_headers,
    ).status_code == 404

    evidence_rows = db_session.query(ResearchEvidence).filter_by(research_job_id=uuid.UUID(job_id)).all()
    links = db_session.query(ResearchFindingEvidence).filter_by(research_job_id=uuid.UUID(job_id)).all()
    assert len(evidence_rows) == 1
    assert len(links) == 2  # The reader and synthesizer share the same source evidence record.

    reviewed = client.patch(
        f"/api/v1/research/jobs/{job_id}/findings/{finding['id']}/review",
        headers=owner_headers,
        json={"decision": "ACCEPTED", "note": "Accepted with provenance"},
    )
    assert reviewed.status_code == 200, reviewed.text
    assert reviewed.json()["review_status"] == "ACCEPTED"

    second_job = client.post(
        f"/api/v1/research/jobs/{job_id}/iterations",
        headers=owner_headers,
    )
    assert second_job.status_code == 200, second_job.text
    second_iteration_id = second_job.json()["current_iteration_detail"]["id"]
    previous_finding = db_session.get(ResearchFinding, uuid.UUID(finding["id"]))
    assert previous_finding.review_status == "ACCEPTED"

    conflicts_response = client.get(
        f"/api/v1/research/jobs/{job_id}/conflicts",
        headers=owner_headers,
        params={"iteration_id": second_iteration_id},
    )
    assert conflicts_response.status_code == 200, conflicts_response.text
    conflicts = conflicts_response.json()
    assert len(conflicts) == 1
    conflict = conflicts[0]
    assert conflict["status"] == "UNRESOLVED"
    claims_by_id = {claim["id"]: claim for claim in conflict["claims"]}
    assert claims_by_id[finding["id"]]["review_status"] == "ACCEPTED"
    current_claim = next(claim for claim in conflict["claims"] if claim["id"] != finding["id"])
    assert current_claim["finding_type"] == "CONFLICTING"
    assert len(current_claim["evidence_records"]) == 1

    comparison_response = client.get(
        f"/api/v1/research/jobs/{job_id}/iterations/compare",
        headers=owner_headers,
        params={
            "from_iteration_id": first_iteration_id,
            "to_iteration_id": second_iteration_id,
        },
    )
    assert comparison_response.status_code == 200, comparison_response.text
    comparison = comparison_response.json()
    changed = next(item for item in comparison["updated"] if item["current"]["title"] == "Monthly price")
    assert changed["conflicting"] is True
    assert changed["evidence_added_count"] == 1
    assert comparison["summary"]["uncertain"] >= 1
    assert comparison["not_reobserved"] == []

    conflict_review = client.patch(
        f"/api/v1/research/jobs/{job_id}/conflicts/{conflict['id']}/review",
        headers=owner_headers,
        json={"decision": "NEEDS_RESEARCH", "note": "Check current public pricing"},
    )
    assert conflict_review.status_code == 200, conflict_review.text
    assert conflict_review.json()["review_history"][0]["new_status"] == "NEEDS_RESEARCH"
    resolved = client.patch(
        f"/api/v1/research/jobs/{job_id}/conflicts/{conflict['id']}/review",
        headers=owner_headers,
        json={"decision": "RESOLVED", "note": "Reviewed both observations"},
    )
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()["status"] == "RESOLVED"
    assert len(resolved.json()["review_history"]) == 2
    assert len(resolved.json()["claims"]) == 2

    preview = client.post(
        f"/api/v1/research/jobs/{job_id}/findings/bulk-review/preview",
        headers=owner_headers,
        json={
            "finding_ids": [finding["id"], current_claim["id"]],
            "decision": "REJECTED",
            "note": "Bulk review requires explicit confirmation",
        },
    )
    assert preview.status_code == 200, preview.text
    preview_data = preview.json()
    assert preview_data["count"] == 2
    assert preview_data["previously_accepted_count"] == 1
    stale = client.patch(
        f"/api/v1/research/jobs/{job_id}/findings/{current_claim['id']}/review",
        headers=owner_headers,
        json={"decision": "NEEDS_RESEARCH"},
    )
    assert stale.status_code == 200, stale.text
    stale_apply = client.post(
        f"/api/v1/research/jobs/{job_id}/findings/bulk-review/apply",
        headers=owner_headers,
        json={
            "finding_ids": preview_data["finding_ids"],
            "decision": preview_data["decision"],
            "note": "Bulk review requires explicit confirmation",
            "confirmation_token": preview_data["confirmation_token"],
        },
    )
    assert stale_apply.status_code == 409

    fresh_preview = client.post(
        f"/api/v1/research/jobs/{job_id}/findings/bulk-review/preview",
        headers=owner_headers,
        json={
            "finding_ids": [finding["id"], current_claim["id"]],
            "decision": "REJECTED",
        },
    ).json()
    applied = client.post(
        f"/api/v1/research/jobs/{job_id}/findings/bulk-review/apply",
        headers=owner_headers,
        json={
            "finding_ids": fresh_preview["finding_ids"],
            "decision": "REJECTED",
            "confirmation_token": fresh_preview["confirmation_token"],
        },
    )
    assert applied.status_code == 200, applied.text
    assert applied.json()["reviewed_count"] == 2
    assert db_session.query(ResearchFindingReview).filter_by(finding_id=uuid.UUID(finding["id"])).count() == 2

    third_job = client.post(
        f"/api/v1/research/jobs/{job_id}/iterations",
        headers=owner_headers,
    )
    assert third_job.status_code == 200, third_job.text
    repeated = db_session.query(ResearchFinding).filter_by(
        research_job_id=uuid.UUID(job_id),
        iteration_id=uuid.UUID(third_job.json()["current_iteration_detail"]["id"]),
        title="Monthly price",
    ).one()
    relation = db_session.scalar(
        select(ResearchFindingRelation).where(
            ResearchFindingRelation.from_finding_id == repeated.id,
            ResearchFindingRelation.to_finding_id == uuid.UUID(finding["id"]),
            ResearchFindingRelation.relation_type == "REPEATS",
        )
    )
    assert relation is not None
    assert db_session.query(ResearchEvidence).filter_by(research_job_id=uuid.UUID(job_id)).count() == 3

    repeated_comparison = client.get(
        f"/api/v1/research/jobs/{job_id}/iterations/compare",
        headers=owner_headers,
        params={
            "from_iteration_id": first_iteration_id,
            "to_iteration_id": third_job.json()["current_iteration_detail"]["id"],
        },
    )
    assert repeated_comparison.status_code == 200, repeated_comparison.text
    assert any(item["current"]["title"] == "Monthly price" for item in repeated_comparison.json()["repeated"])


class FixtureEmbeddingProvider:
    """Test-only deterministic vector source; never a production embedding adapter."""

    provider_name = "test-fixture"
    model_name = "fixture-vector"
    model_version = "v1"

    def __init__(self):
        self.calls = 0

    def embed(self, text: str):
        self.calls += 1
        return [0.125, 0.75] if text else []


class FixtureVectorStore:
    """Test-only store for checking the provider-neutral vector contract."""

    def __init__(self):
        self.records = {}

    def upsert(self, embedding):
        self.records[embedding.id] = embedding

    def search(self, *, owner_id, query_vector, research_job_id=None, limit=10):
        matches = []
        for item in self.records.values():
            if item.owner_user_id != owner_id:
                continue
            if research_job_id and item.research_job_id != research_job_id:
                continue
            if len(query_vector) != item.vector_dimensions:
                continue
            score = sum(float(a) * float(b) for a, b in zip(query_vector, item.vector))
            matches.append(VectorMatch(item.id, item.source_ref, score))
        return sorted(matches, key=lambda item: item.score, reverse=True)[:limit]


def test_embedding_schema_and_provider_neutral_persistence(
    client, db_session, monkeypatch, tmp_path
):
    _configure_research(monkeypatch, tmp_path)
    owner, headers = _user(db_session, "phase-six-embedding-owner")
    other, _ = _user(db_session, "phase-six-embedding-other")
    competitor = _competitor(db_session, owner.id)
    created = _create_job(client, headers, competitor)
    job_id = created.json()["id"]
    started = client.post(f"/api/v1/research/jobs/{job_id}/start", headers=headers)
    assert started.status_code == 200, started.text
    finding = db_session.query(ResearchFinding).filter_by(
        research_job_id=uuid.UUID(job_id),
        title="Selected competitor profile: Northwind Analytics",
    ).one()
    evidence = db_session.scalar(
        select(ResearchEvidence)
        .join(
            ResearchFindingEvidence,
            ResearchFindingEvidence.evidence_id == ResearchEvidence.id,
        )
        .where(ResearchFindingEvidence.finding_id == finding.id)
    )
    iteration_id = evidence.iteration_id

    with pytest.raises(ValidationError, match="vector length"):
        EmbeddingVector(
            model_provider="fixture",
            model_name="vector",
            model_version="v1",
            vector_dimensions=3,
            vector=[0.1, 0.2],
        )
    with pytest.raises(ValidationError, match="finite"):
        EmbeddingVector(
            model_provider="fixture",
            model_name="vector",
            model_version="v1",
            vector_dimensions=1,
            vector=[math.inf],
        )

    provider = FixtureEmbeddingProvider()
    store = FixtureVectorStore()
    manager = EmbeddingManager()
    embedding = manager.create_for_evidence(
        db_session,
        owner_id=owner.id,
        research_job_id=uuid.UUID(job_id),
        iteration_id=iteration_id,
        evidence_id=evidence.id,
        provider=provider,
        vector_store=store,
    )
    assert embedding.status == "READY"
    assert embedding.source_ref == evidence.source_ref
    assert embedding.vector == [0.125, 0.75]
    assert embedding.model_version == "v1"
    assert provider.calls == 1

    reused = manager.create_for_evidence(
        db_session,
        owner_id=owner.id,
        research_job_id=uuid.UUID(job_id),
        iteration_id=iteration_id,
        evidence_id=evidence.id,
        provider=provider,
        vector_store=store,
    )
    assert reused.id == embedding.id
    assert provider.calls == 1
    assert len(store.search(owner_id=owner.id, query_vector=[0.125, 0.75])) == 1
    assert store.search(owner_id=other.id, query_vector=[0.125, 0.75]) == []
    with pytest.raises(HTTPException) as error:
        manager.create_for_evidence(
            db_session,
            owner_id=other.id,
            research_job_id=uuid.UUID(job_id),
            iteration_id=iteration_id,
            evidence_id=evidence.id,
            provider=provider,
        )
    assert error.value.status_code == 404
