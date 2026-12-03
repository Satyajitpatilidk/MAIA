"""Owner-scoped finding, evidence, conflict, review and iteration APIs."""

from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from collections import Counter, defaultdict
from typing import Any, Literal

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.db.revision13.base import utc_now
from app.db.revision13.models import (
    ResearchConflict,
    ResearchConflictMember,
    ResearchConflictReview,
    ResearchEvidence,
    ResearchEvent,
    ResearchFinding,
    ResearchFindingEvidence,
    ResearchFindingRelation,
    ResearchFindingReview,
    ResearchIteration,
    ResearchJob,
    UserAccount,
)
from app.modules.research.findings import FINDING_CATEGORIES
from app.modules.research.schemas import (
    BulkFindingReviewApplyRequest,
    BulkFindingReviewPreviewRequest,
    ConflictReviewRequest,
    FindingReviewRequest,
)


FindingSort = Literal["created_at", "title", "category", "confidence_level", "review_status"]


def _finding_query(owner_id: uuid.UUID, job_id: uuid.UUID, iteration_id: uuid.UUID):
    return select(ResearchFinding).where(
        ResearchFinding.owner_user_id == owner_id,
        ResearchFinding.research_job_id == job_id,
        ResearchFinding.iteration_id == iteration_id,
    )


def _serialize_evidence(item: ResearchEvidence) -> dict[str, Any]:
    return {
        "id": item.id,
        "owner_user_id": item.owner_user_id,
        "research_job_id": item.research_job_id,
        "iteration_id": item.iteration_id,
        "source_ref": item.source_ref,
        "source_type": item.source_type,
        "source_label": item.source_label,
        "original_url": item.original_url,
        "original_post_permalink": item.original_post_permalink,
        "document_reference": item.document_reference,
        "content_location": item.content_location,
        "relevant_excerpt": item.relevant_excerpt,
        "collected_at": item.collected_at,
        "published_at": item.published_at,
        "agent_name": item.agent_name,
        "content_hash": item.content_hash,
        "access_status": item.access_status,
        "access_limitation": item.access_limitation,
        "source_authority": item.source_authority,
        "is_simulated": item.is_simulated,
        "created_at": item.created_at,
    }


def _serialize_finding(
    finding: ResearchFinding,
    *,
    evidence_count: int = 0,
    conflict_count: int = 0,
) -> dict[str, Any]:
    return {
        "id": finding.id,
        "owner_user_id": finding.owner_user_id,
        "research_job_id": finding.research_job_id,
        "iteration_id": finding.iteration_id,
        "competitor_id": finding.competitor_id,
        "task_id": finding.task_id,
        "subject_ref": finding.subject_ref,
        "category": finding.category,
        "title": finding.title,
        "statement": finding.summary,
        "summary": finding.summary,
        "explanation": finding.explanation,
        "finding_type": finding.finding_type,
        "claim_key": finding.claim_key,
        "source_refs": finding.source_refs or [],
        "supporting_evidence_refs": finding.source_refs or [],
        "confidence_level": finding.confidence_level,
        "confidence_explanation": finding.confidence_explanation,
        "evidence_strength": finding.evidence_strength,
        "independent_source_count": finding.independent_source_count,
        "provider_reported_confidence": finding.confidence,
        "is_simulated": finding.is_simulated,
        "review_status": finding.review_status,
        "reviewer_user_id": finding.reviewer_user_id,
        "reviewed_at": finding.reviewed_at,
        "first_observed_at": finding.first_observed_at,
        "last_observed_at": finding.last_observed_at,
        "created_at": finding.created_at,
        "evidence_count": evidence_count,
        "conflict_count": conflict_count,
    }


def _evidence_counts(
    db: Session,
    *,
    owner_id: uuid.UUID,
    job_id: uuid.UUID,
    iteration_id: uuid.UUID,
    finding_ids: list[uuid.UUID],
) -> dict[uuid.UUID, int]:
    if not finding_ids:
        return {}
    rows = db.execute(
        select(ResearchFindingEvidence.finding_id, func.count(ResearchFindingEvidence.id))
        .where(
            ResearchFindingEvidence.owner_user_id == owner_id,
            ResearchFindingEvidence.research_job_id == job_id,
            ResearchFindingEvidence.iteration_id == iteration_id,
            ResearchFindingEvidence.finding_id.in_(finding_ids),
        )
        .group_by(ResearchFindingEvidence.finding_id)
    ).all()
    return {finding_id: count for finding_id, count in rows}


def _conflict_counts(
    db: Session,
    *,
    owner_id: uuid.UUID,
    job_id: uuid.UUID,
    finding_ids: list[uuid.UUID],
) -> dict[uuid.UUID, int]:
    if not finding_ids:
        return {}
    rows = db.execute(
        select(ResearchConflictMember.finding_id, func.count(ResearchConflictMember.id))
        .where(
            ResearchConflictMember.owner_user_id == owner_id,
            ResearchConflictMember.research_job_id == job_id,
            ResearchConflictMember.finding_id.in_(finding_ids),
        )
        .group_by(ResearchConflictMember.finding_id)
    ).all()
    return {finding_id: count for finding_id, count in rows}


def _summary(
    db: Session,
    *,
    owner_id: uuid.UUID,
    job_id: uuid.UUID,
    iteration_id: uuid.UUID,
) -> dict[str, Any]:
    rows = db.scalars(_finding_query(owner_id, job_id, iteration_id)).all()
    evidence_counts = _evidence_counts(
        db,
        owner_id=owner_id,
        job_id=job_id,
        iteration_id=iteration_id,
        finding_ids=[row.id for row in rows],
    )
    conflicts = _conflict_counts(
        db,
        owner_id=owner_id,
        job_id=job_id,
        finding_ids=[row.id for row in rows],
    )
    return {
        "total": len(rows),
        "by_category": dict(Counter(item.category for item in rows)),
        "by_finding_type": dict(Counter(item.finding_type for item in rows)),
        "by_confidence": dict(Counter(item.confidence_level for item in rows)),
        "by_review_status": dict(Counter(item.review_status for item in rows)),
        "with_evidence": sum(evidence_counts.get(item.id, 0) > 0 for item in rows),
        "without_evidence": sum(evidence_counts.get(item.id, 0) == 0 for item in rows),
        "with_conflicts": sum(conflicts.get(item.id, 0) > 0 for item in rows),
    }


def list_research_findings(
    db: Session,
    *,
    owner_id: uuid.UUID,
    job: ResearchJob,
    iteration_id: uuid.UUID | None,
    search: str | None,
    category: str | None,
    finding_type: str | None,
    confidence_level: str | None,
    review_status: str | None,
    sort_by: FindingSort,
    sort_order: Literal["asc", "desc"],
    limit: int,
    offset: int,
) -> dict[str, Any]:
    selected_iteration_id = iteration_id or _current_iteration_id(db, job)
    iteration = db.scalar(
        select(ResearchIteration).where(
            ResearchIteration.id == selected_iteration_id,
            ResearchIteration.owner_user_id == owner_id,
            ResearchIteration.research_job_id == job.id,
        )
    )
    if iteration is None:
        raise HTTPException(status_code=404, detail="Research iteration not found.")

    statement = _finding_query(owner_id, job.id, selected_iteration_id)
    if search:
        needle = f"%{search.strip()}%"
        statement = statement.where(
            or_(
                ResearchFinding.title.ilike(needle),
                ResearchFinding.summary.ilike(needle),
                ResearchFinding.explanation.ilike(needle),
            )
        )
    if category:
        statement = statement.where(ResearchFinding.category == category)
    if finding_type:
        statement = statement.where(ResearchFinding.finding_type == finding_type)
    if confidence_level:
        statement = statement.where(ResearchFinding.confidence_level == confidence_level)
    if review_status:
        statement = statement.where(ResearchFinding.review_status == review_status)

    count = db.scalar(select(func.count()).select_from(statement.subquery())) or 0
    sort_columns = {
        "created_at": ResearchFinding.created_at,
        "title": ResearchFinding.title,
        "category": ResearchFinding.category,
        "confidence_level": ResearchFinding.confidence_level,
        "review_status": ResearchFinding.review_status,
    }
    ordering = sort_columns[sort_by]
    if sort_by == "confidence_level":
        from sqlalchemy import case

        rank = case(
            (ResearchFinding.confidence_level == "HIGH", 0),
            (ResearchFinding.confidence_level == "MEDIUM", 1),
            (ResearchFinding.confidence_level == "LOW", 2),
            else_=3,
        )
        ordering = rank
    statement = statement.order_by(ordering.asc() if sort_order == "asc" else ordering.desc())
    findings = db.scalars(statement.offset(offset).limit(limit)).all()
    ids = [row.id for row in findings]
    evidence_counts = _evidence_counts(
        db,
        owner_id=owner_id,
        job_id=job.id,
        iteration_id=selected_iteration_id,
        finding_ids=ids,
    )
    conflicts = _conflict_counts(
        db,
        owner_id=owner_id,
        job_id=job.id,
        finding_ids=ids,
    )
    return {
        "items": [
            _serialize_finding(
                row,
                evidence_count=evidence_counts.get(row.id, 0),
                conflict_count=conflicts.get(row.id, 0),
            )
            for row in findings
        ],
        "total": count,
        "limit": limit,
        "offset": offset,
        "iteration_id": selected_iteration_id,
        "summary": _summary(
            db,
            owner_id=owner_id,
            job_id=job.id,
            iteration_id=selected_iteration_id,
        ),
        "categories": list(FINDING_CATEGORIES),
    }


def get_research_finding(
    db: Session,
    *,
    owner_id: uuid.UUID,
    job: ResearchJob,
    finding_id: uuid.UUID,
) -> dict[str, Any]:
    finding = db.scalar(
        select(ResearchFinding).where(
            ResearchFinding.id == finding_id,
            ResearchFinding.owner_user_id == owner_id,
            ResearchFinding.research_job_id == job.id,
        )
    )
    if finding is None:
        raise HTTPException(status_code=404, detail="Research finding not found.")

    evidence = db.scalars(
        select(ResearchEvidence)
        .join(
            ResearchFindingEvidence,
            ResearchFindingEvidence.evidence_id == ResearchEvidence.id,
        )
        .where(
            ResearchFindingEvidence.owner_user_id == owner_id,
            ResearchFindingEvidence.research_job_id == job.id,
            ResearchFindingEvidence.iteration_id == finding.iteration_id,
            ResearchFindingEvidence.finding_id == finding.id,
            ResearchEvidence.owner_user_id == owner_id,
        )
        .order_by(ResearchEvidence.collected_at, ResearchEvidence.id)
    ).all()

    reviews = db.scalars(
        select(ResearchFindingReview)
        .where(
            ResearchFindingReview.owner_user_id == owner_id,
            ResearchFindingReview.research_job_id == job.id,
            ResearchFindingReview.iteration_id == finding.iteration_id,
            ResearchFindingReview.finding_id == finding.id,
        )
        .order_by(ResearchFindingReview.reviewed_at, ResearchFindingReview.id)
    ).all()

    relations = db.scalars(
        select(ResearchFindingRelation).where(
            ResearchFindingRelation.owner_user_id == owner_id,
            ResearchFindingRelation.research_job_id == job.id,
            or_(
                ResearchFindingRelation.from_finding_id == finding.id,
                ResearchFindingRelation.to_finding_id == finding.id,
            ),
        )
    ).all()
    related_ids = {
        relation.to_finding_id if relation.from_finding_id == finding.id else relation.from_finding_id
        for relation in relations
    }
    related = db.scalars(
        select(ResearchFinding).where(
            ResearchFinding.owner_user_id == owner_id,
            ResearchFinding.research_job_id == job.id,
            ResearchFinding.id.in_(related_ids),
        )
    ).all() if related_ids else []
    related_by_id = {row.id: row for row in related}

    conflict_rows = db.execute(
        select(ResearchConflict, ResearchConflictMember)
        .join(
            ResearchConflictMember,
            ResearchConflictMember.conflict_id == ResearchConflict.id,
        )
        .where(
            ResearchConflict.owner_user_id == owner_id,
            ResearchConflict.research_job_id == job.id,
            ResearchConflictMember.owner_user_id == owner_id,
            ResearchConflictMember.finding_id == finding.id,
        )
    ).all()

    result = _serialize_finding(
        finding,
        evidence_count=len(evidence),
        conflict_count=len(conflict_rows),
    )
    result.update(
        {
            "legacy_evidence": finding.evidence or [],
            "evidence_records": [_serialize_evidence(item) for item in evidence],
            "review_history": [
                {
                    "id": review.id,
                    "reviewer_user_id": review.reviewer_user_id,
                    "previous_decision": review.previous_decision,
                    "decision": review.decision,
                    "note": review.note,
                    "reviewed_at": review.reviewed_at,
                }
                for review in reviews
            ],
            "related_findings": [
                {
                    "id": related_by_id[item.to_finding_id if item.from_finding_id == finding.id else item.from_finding_id].id,
                    "title": related_by_id[item.to_finding_id if item.from_finding_id == finding.id else item.from_finding_id].title,
                    "finding_type": related_by_id[item.to_finding_id if item.from_finding_id == finding.id else item.from_finding_id].finding_type,
                    "relation_type": item.relation_type,
                }
                for item in relations
                if (item.to_finding_id if item.from_finding_id == finding.id else item.from_finding_id) in related_by_id
            ],
            "conflicts": [
                _serialize_conflict(
                    db,
                    owner_id=owner_id,
                    job_id=job.id,
                    conflict=row[0],
                )
                for row in conflict_rows
            ],
        }
    )
    return result


def list_research_conflicts(
    db: Session,
    *,
    owner_id: uuid.UUID,
    job: ResearchJob,
    iteration_id: uuid.UUID | None,
    status_filter: str | None,
) -> list[dict[str, Any]]:
    statement = select(ResearchConflict).where(
        ResearchConflict.owner_user_id == owner_id,
        ResearchConflict.research_job_id == job.id,
    )
    if iteration_id:
        statement = statement.where(ResearchConflict.detected_iteration_id == iteration_id)
    if status_filter:
        statement = statement.where(ResearchConflict.status == status_filter)
    conflicts = db.scalars(statement.order_by(ResearchConflict.created_at.desc())).all()
    return [
        _serialize_conflict(
            db,
            owner_id=owner_id,
            job_id=job.id,
            conflict=conflict,
        )
        for conflict in conflicts
    ]


def _serialize_conflict(
    db: Session,
    *,
    owner_id: uuid.UUID,
    job_id: uuid.UUID,
    conflict: ResearchConflict,
) -> dict[str, Any]:
    members = db.scalars(
        select(ResearchFinding)
        .join(
            ResearchConflictMember,
            ResearchConflictMember.finding_id == ResearchFinding.id,
        )
        .where(
            ResearchConflictMember.owner_user_id == owner_id,
            ResearchConflictMember.research_job_id == job_id,
            ResearchConflictMember.conflict_id == conflict.id,
            ResearchFinding.owner_user_id == owner_id,
            ResearchFinding.research_job_id == job_id,
        )
        .order_by(ResearchFinding.first_observed_at, ResearchFinding.id)
    ).all()
    reviews = db.scalars(
        select(ResearchConflictReview)
        .where(
            ResearchConflictReview.owner_user_id == owner_id,
            ResearchConflictReview.research_job_id == job_id,
            ResearchConflictReview.conflict_id == conflict.id,
        )
        .order_by(ResearchConflictReview.reviewed_at, ResearchConflictReview.id)
    ).all()
    return {
        "id": conflict.id,
        "owner_user_id": conflict.owner_user_id,
        "research_job_id": conflict.research_job_id,
        "detected_iteration_id": conflict.detected_iteration_id,
        "claim_key": conflict.claim_key,
        "summary": conflict.summary,
        "status": conflict.status,
        "review_status": conflict.review_status,
        "reviewer_user_id": conflict.reviewer_user_id,
        "reviewed_at": conflict.reviewed_at,
        "resolution_note": conflict.resolution_note,
        "created_at": conflict.created_at,
        "claims": [
            {
                **_serialize_finding(
                    finding,
                    evidence_count=db.scalar(
                        select(func.count(ResearchFindingEvidence.id)).where(
                            ResearchFindingEvidence.owner_user_id == owner_id,
                            ResearchFindingEvidence.research_job_id == job_id,
                            ResearchFindingEvidence.iteration_id == finding.iteration_id,
                            ResearchFindingEvidence.finding_id == finding.id,
                        )
                    )
                    or 0,
                ),
                "evidence_records": [
                    _serialize_evidence(item)
                    for item in db.scalars(
                        select(ResearchEvidence)
                        .join(
                            ResearchFindingEvidence,
                            ResearchFindingEvidence.evidence_id == ResearchEvidence.id,
                        )
                        .where(
                            ResearchFindingEvidence.owner_user_id == owner_id,
                            ResearchFindingEvidence.research_job_id == job_id,
                            ResearchFindingEvidence.iteration_id == finding.iteration_id,
                            ResearchFindingEvidence.finding_id == finding.id,
                            ResearchEvidence.owner_user_id == owner_id,
                        )
                    ).all()
                ],
            }
            for finding in members
        ],
        "review_history": [
            {
                "id": review.id,
                "reviewer_user_id": review.reviewer_user_id,
                "previous_status": review.previous_status,
                "new_status": review.new_status,
                "note": review.note,
                "reviewed_at": review.reviewed_at,
            }
            for review in reviews
        ],
    }


class FindingReviewManager:
    def review(
        self,
        db: Session,
        *,
        actor: UserAccount,
        job: ResearchJob,
        finding_id: uuid.UUID,
        request: FindingReviewRequest,
    ) -> dict[str, Any]:
        finding = self._owned_finding(db, actor.id, job.id, finding_id)
        now = utc_now()
        previous = finding.review_status
        finding.review_status = request.decision
        finding.reviewer_user_id = actor.id
        finding.reviewed_at = now
        db.add(
            ResearchFindingReview(
                id=uuid.uuid4(),
                owner_user_id=actor.id,
                research_job_id=job.id,
                iteration_id=finding.iteration_id,
                finding_id=finding.id,
                reviewer_user_id=actor.id,
                previous_decision=previous,
                decision=request.decision,
                note=request.note,
                reviewed_at=now,
            )
        )
        self._event(
            db,
            job=job,
            iteration_id=finding.iteration_id,
            actor_id=actor.id,
            event_type=f"finding.{request.decision.casefold()}",
            message=f"Research finding was marked {request.decision.casefold()}.",
            data={"finding_id": str(finding.id), "note": request.note},
        )
        db.commit()
        return _serialize_finding(finding)

    def preview_bulk(
        self,
        db: Session,
        *,
        actor: UserAccount,
        job: ResearchJob,
        request: BulkFindingReviewPreviewRequest,
    ) -> dict[str, Any]:
        findings = self._load_bulk_rows(db, actor.id, job.id, request.finding_ids)
        return self._preview_payload(actor.id, job.id, findings, request)

    def apply_bulk(
        self,
        db: Session,
        *,
        actor: UserAccount,
        job: ResearchJob,
        request: BulkFindingReviewApplyRequest,
    ) -> dict[str, Any]:
        preview_request = BulkFindingReviewPreviewRequest(
            finding_ids=request.finding_ids,
            decision=request.decision,
            note=request.note,
        )
        findings = self._load_bulk_rows(db, actor.id, job.id, request.finding_ids)
        current = self._preview_payload(actor.id, job.id, findings, preview_request)
        if not hmac.compare_digest(current["confirmation_token"], request.confirmation_token):
            raise HTTPException(
                status_code=409,
                detail="Finding review state changed after preview; create a new confirmation preview.",
            )

        now = utc_now()
        for finding in findings:
            previous = finding.review_status
            finding.review_status = request.decision
            finding.reviewer_user_id = actor.id
            finding.reviewed_at = now
            db.add(
                ResearchFindingReview(
                    id=uuid.uuid4(),
                    owner_user_id=actor.id,
                    research_job_id=job.id,
                    iteration_id=finding.iteration_id,
                    finding_id=finding.id,
                    reviewer_user_id=actor.id,
                    previous_decision=previous,
                    decision=request.decision,
                    note=request.note,
                    reviewed_at=now,
                )
            )
        iteration_ids = {row.iteration_id for row in findings}
        event_iteration_id = next(iter(iteration_ids)) if len(iteration_ids) == 1 else None
        if event_iteration_id is not None:
            self._event(
                db,
                job=job,
                iteration_id=event_iteration_id,
                actor_id=actor.id,
                event_type="findings.bulk_reviewed",
                message=f"{len(findings)} findings were marked {request.decision.casefold()}.",
                data={"finding_ids": [str(row.id) for row in findings], "note": request.note},
            )
        db.commit()
        return {
            "reviewed_count": len(findings),
            "decision": request.decision,
            "finding_ids": [row.id for row in findings],
        }

    def _preview_payload(
        self,
        owner_id: uuid.UUID,
        job_id: uuid.UUID,
        findings: list[ResearchFinding],
        request: BulkFindingReviewPreviewRequest,
    ) -> dict[str, Any]:
        snapshot = [
            (
                str(row.id),
                row.review_status,
                str(row.reviewer_user_id or ""),
                row.reviewed_at.isoformat() if row.reviewed_at else "",
            )
            for row in sorted(findings, key=lambda item: str(item.id))
        ]
        token = hashlib.sha256(
            json.dumps(
                {
                    "owner": str(owner_id),
                    "job": str(job_id),
                    "decision": request.decision,
                    "snapshot": snapshot,
                },
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()
        return {
            "research_job_id": job_id,
            "finding_ids": [row.id for row in findings],
            "count": len(findings),
            "decision": request.decision,
            "previously_accepted_count": sum(row.review_status == "ACCEPTED" for row in findings),
            "confirmation_token": token,
            "requires_confirmation": True,
        }

    @staticmethod
    def _load_bulk_rows(
        db: Session,
        owner_id: uuid.UUID,
        job_id: uuid.UUID,
        finding_ids: list[uuid.UUID],
    ) -> list[ResearchFinding]:
        rows = db.scalars(
            select(ResearchFinding).where(
                ResearchFinding.owner_user_id == owner_id,
                ResearchFinding.research_job_id == job_id,
                ResearchFinding.id.in_(finding_ids),
            )
        ).all()
        if len(rows) != len(finding_ids):
            raise HTTPException(status_code=404, detail="One or more research findings were not found.")
        return rows

    @staticmethod
    def _owned_finding(
        db: Session,
        owner_id: uuid.UUID,
        job_id: uuid.UUID,
        finding_id: uuid.UUID,
    ) -> ResearchFinding:
        finding = db.scalar(
            select(ResearchFinding).where(
                ResearchFinding.id == finding_id,
                ResearchFinding.owner_user_id == owner_id,
                ResearchFinding.research_job_id == job_id,
            )
        )
        if finding is None:
            raise HTTPException(status_code=404, detail="Research finding not found.")
        return finding

    @staticmethod
    def _event(
        db: Session,
        *,
        job: ResearchJob,
        iteration_id: uuid.UUID | None,
        actor_id: uuid.UUID,
        event_type: str,
        message: str,
        data: dict[str, Any],
    ) -> None:
        db.add(
            ResearchEvent(
                owner_user_id=actor_id,
                research_job_id=job.id,
                iteration_id=iteration_id,
                event_type=event_type,
                message=message,
                data=data,
                created_at=utc_now(),
            )
        )


class ConflictReviewManager:
    def review(
        self,
        db: Session,
        *,
        actor: UserAccount,
        job: ResearchJob,
        conflict_id: uuid.UUID,
        request: ConflictReviewRequest,
    ) -> dict[str, Any]:
        conflict = db.scalar(
            select(ResearchConflict).where(
                ResearchConflict.id == conflict_id,
                ResearchConflict.owner_user_id == actor.id,
                ResearchConflict.research_job_id == job.id,
            )
        )
        if conflict is None:
            raise HTTPException(status_code=404, detail="Research conflict not found.")
        previous = conflict.status
        now = utc_now()
        conflict.status = request.decision
        conflict.review_status = "REVIEWED"
        conflict.reviewer_user_id = actor.id
        conflict.reviewed_at = now
        conflict.resolution_note = request.note
        db.add(
            ResearchConflictReview(
                id=uuid.uuid4(),
                owner_user_id=actor.id,
                research_job_id=job.id,
                conflict_id=conflict.id,
                reviewer_user_id=actor.id,
                previous_status=previous,
                new_status=request.decision,
                note=request.note,
                reviewed_at=now,
            )
        )
        db.add(
            ResearchEvent(
                owner_user_id=actor.id,
                research_job_id=job.id,
                iteration_id=conflict.detected_iteration_id,
                event_type=f"conflict.{request.decision.casefold()}",
                message=f"Research conflict was marked {request.decision.casefold()}.",
                data={"conflict_id": str(conflict.id), "note": request.note},
                created_at=now,
            )
        )
        db.commit()
        return _serialize_conflict(
            db,
            owner_id=actor.id,
            job_id=job.id,
            conflict=conflict,
        )


def compare_research_iterations(
    db: Session,
    *,
    owner_id: uuid.UUID,
    job: ResearchJob,
    from_iteration_id: uuid.UUID,
    to_iteration_id: uuid.UUID,
) -> dict[str, Any]:
    if from_iteration_id == to_iteration_id:
        raise HTTPException(status_code=422, detail="Select two different research iterations.")
    iterations = db.scalars(
        select(ResearchIteration).where(
            ResearchIteration.owner_user_id == owner_id,
            ResearchIteration.research_job_id == job.id,
            ResearchIteration.id.in_([from_iteration_id, to_iteration_id]),
        )
    ).all()
    if len(iterations) != 2:
        raise HTTPException(status_code=404, detail="Research iteration not found.")

    previous = db.scalars(
        _finding_query(owner_id, job.id, from_iteration_id)
        .order_by(ResearchFinding.created_at, ResearchFinding.id)
    ).all()
    current = db.scalars(
        _finding_query(owner_id, job.id, to_iteration_id)
        .order_by(ResearchFinding.created_at, ResearchFinding.id)
    ).all()
    previous_by_key: dict[str, list[ResearchFinding]] = defaultdict(list)
    for row in previous:
        if row.claim_key:
            previous_by_key[row.claim_key].append(row)

    current_evidence = _evidence_signatures(db, owner_id, job.id, current)
    previous_evidence = _evidence_signatures(db, owner_id, job.id, previous)
    used_previous: set[uuid.UUID] = set()
    new_items: list[dict[str, Any]] = []
    repeated: list[dict[str, Any]] = []
    updated: list[dict[str, Any]] = []
    uncertain: list[dict[str, Any]] = []
    evidence_added: list[dict[str, Any]] = []
    uncomparable: list[dict[str, Any]] = []

    for row in current:
        if not row.claim_key:
            uncomparable.append(
                {
                    "current": _serialize_finding(row),
                    "comparison_note": "No stable claim key is available; compare this item manually.",
                }
            )
            continue
        candidates = [
            item
            for item in previous_by_key.get(row.claim_key, [])
            if item.id not in used_previous
        ]
        same = next(
            (
                item
                for item in candidates
                if item.normalized_statement == row.normalized_statement
            ),
            None,
        )
        match = same or (candidates[0] if candidates else None)
        if match is None:
            new_items.append(_serialize_finding(row))
        else:
            used_previous.add(match.id)
            added = current_evidence.get(row.id, set()) - previous_evidence.get(match.id, set())
            if same is not None:
                repeated.append(
                    {
                        "previous": _serialize_finding(match),
                        "current": _serialize_finding(row),
                        "evidence_added_count": len(added),
                    }
                )
            else:
                updated.append(
                    {
                        "previous": _serialize_finding(match),
                        "current": _serialize_finding(row),
                        "conflicting": row.finding_type == "CONFLICTING",
                        "evidence_added_count": len(added),
                    }
                )
            for source_ref, content_hash in sorted(added):
                evidence_added.append(
                    {
                        "finding_id": row.id,
                        "source_ref": source_ref,
                        "content_hash": content_hash,
                    }
                )
        if row.finding_type == "UNCERTAIN" or row.confidence_level in {"LOW", "UNKNOWN"}:
            uncertain.append(_serialize_finding(row))

    not_reobserved = [
        {
            **_serialize_finding(row),
            "comparison_note": "Not observed again; absence does not establish that the earlier claim is outdated.",
        }
        for row in previous
        if row.claim_key and row.id not in used_previous
    ]
    uncomparable.extend(
        {
            "previous": _serialize_finding(row),
            "comparison_note": "No stable claim key is available; compare this item manually.",
        }
        for row in previous
        if not row.claim_key
    )
    rejected = [_serialize_finding(row) for row in previous if row.review_status == "REJECTED"]
    conflict_rows = list_research_conflicts(
        db,
        owner_id=owner_id,
        job=job,
        iteration_id=to_iteration_id,
        status_filter=None,
    )
    return {
        "research_job_id": job.id,
        "from_iteration_id": from_iteration_id,
        "to_iteration_id": to_iteration_id,
        "new": new_items,
        "repeated": repeated,
        "updated": updated,
        "not_reobserved": not_reobserved,
        "discarded": rejected,
        "uncertain": uncertain,
        "uncomparable": uncomparable,
        "evidence_added": evidence_added,
        "conflicts": conflict_rows,
        "summary": {
            "new": len(new_items),
            "repeated": len(repeated),
            "updated": len(updated),
            "not_reobserved": len(not_reobserved),
            "discarded": len(rejected),
            "uncertain": len(uncertain),
            "uncomparable": len(uncomparable),
            "evidence_added": len(evidence_added),
        },
    }


def _evidence_signatures(
    db: Session,
    owner_id: uuid.UUID,
    job_id: uuid.UUID,
    findings: list[ResearchFinding],
) -> dict[uuid.UUID, set[tuple[str, str]]]:
    if not findings:
        return {}
    rows = db.execute(
        select(
            ResearchFindingEvidence.finding_id,
            ResearchEvidence.source_ref,
            ResearchEvidence.content_hash,
        )
        .join(
            ResearchEvidence,
            ResearchEvidence.id == ResearchFindingEvidence.evidence_id,
        )
        .where(
            ResearchFindingEvidence.owner_user_id == owner_id,
            ResearchFindingEvidence.research_job_id == job_id,
            ResearchFindingEvidence.finding_id.in_([row.id for row in findings]),
        )
    ).all()
    signatures: dict[uuid.UUID, set[tuple[str, str]]] = defaultdict(set)
    for finding_id, source_ref, content_hash in rows:
        signatures[finding_id].add((source_ref, content_hash or ""))
    return signatures


def _current_iteration_id(db: Session, job: ResearchJob) -> uuid.UUID:
    iteration = db.scalar(
        select(ResearchIteration).where(
            ResearchIteration.owner_user_id == job.owner_user_id,
            ResearchIteration.research_job_id == job.id,
            ResearchIteration.iteration_number == job.current_iteration,
        )
    )
    if iteration is None:
        raise HTTPException(status_code=409, detail="Research job has no current iteration.")
    return iteration.id
