"""Add structured research findings, evidence and review history.

Revision ID: r13_0007
Revises: r13_0006
"""

from alembic import op
import sqlalchemy as sa

from app.db.revision13.base import UTCDateTime


revision: str = "r13_0007"
down_revision: str | None = "r13_0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("misa_research_iterations") as batch_op:
        batch_op.create_unique_constraint(
            "uq_misa_research_iter_owner_job_id",
            ["owner_user_id", "research_job_id", "id"],
        )

    with op.batch_alter_table("misa_research_findings") as batch_op:
        batch_op.drop_constraint("ck_misa_research_finding_review", type_="check")
        batch_op.add_column(sa.Column("explanation", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("category", sa.String(length=80), nullable=True))
        batch_op.add_column(sa.Column("finding_type", sa.String(length=30), nullable=True))
        batch_op.add_column(sa.Column("subject_ref", sa.String(length=120), nullable=True))
        batch_op.add_column(sa.Column("claim_key", sa.String(length=420), nullable=True))
        batch_op.add_column(sa.Column("normalized_statement", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("dedupe_key", sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column("competitor_id", sa.Uuid(), nullable=True))
        batch_op.add_column(sa.Column("confidence_level", sa.String(length=20), nullable=True))
        batch_op.add_column(sa.Column("confidence_explanation", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("evidence_strength", sa.String(length=20), nullable=True))
        batch_op.add_column(sa.Column("independent_source_count", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("first_observed_at", UTCDateTime(), nullable=True))
        batch_op.add_column(sa.Column("last_observed_at", UTCDateTime(), nullable=True))
        batch_op.create_unique_constraint(
            "uq_misa_research_finding_owner_job_id",
            ["owner_user_id", "research_job_id", "id"],
        )
        batch_op.create_unique_constraint(
            "uq_misa_research_finding_owner_job_iter_id",
            ["owner_user_id", "research_job_id", "iteration_id", "id"],
        )
        batch_op.create_foreign_key(
            "fk_misa_research_finding_competitor_owner",
            "misa_competitors",
            ["owner_user_id", "competitor_id"],
            ["owner_user_id", "id"],
            ondelete="RESTRICT",
        )
        batch_op.create_check_constraint(
            "ck_misa_research_finding_review",
            "review_status IN ('PENDING', 'ACCEPTED', 'REJECTED', 'NEEDS_RESEARCH')",
        )
        batch_op.create_check_constraint(
            "ck_misa_research_finding_type",
            "finding_type IN ('OBSERVED_FACT', 'ANALYSIS', 'INFERENCE', 'UNCERTAIN', 'CONFLICTING')",
        )
        batch_op.create_check_constraint(
            "ck_misa_research_finding_confidence",
            "confidence_level IN ('HIGH', 'MEDIUM', 'LOW', 'UNKNOWN')",
        )
        batch_op.create_check_constraint(
            "ck_misa_research_finding_evidence_strength",
            "evidence_strength IN ('HIGH', 'MEDIUM', 'LOW', 'UNKNOWN')",
        )

    connection = op.get_bind()
    connection.execute(
        sa.text(
            "UPDATE misa_research_findings SET "
            "explanation = COALESCE(explanation, summary), "
            "category = COALESCE(category, 'other'), "
            "finding_type = COALESCE(finding_type, 'UNCERTAIN'), "
            "confidence_level = COALESCE(confidence_level, 'UNKNOWN'), "
            "confidence_explanation = COALESCE(confidence_explanation, "
            "'Legacy finding predates evidence quality assessment.'), "
            "evidence_strength = COALESCE(evidence_strength, 'UNKNOWN'), "
            "independent_source_count = COALESCE(independent_source_count, 0), "
            "first_observed_at = COALESCE(first_observed_at, created_at), "
            "last_observed_at = COALESCE(last_observed_at, created_at)"
        )
    )
    with op.batch_alter_table("misa_research_findings") as batch_op:
        for column_name, column_type in (
            ("explanation", sa.Text()),
            ("category", sa.String(length=80)),
            ("finding_type", sa.String(length=30)),
            ("confidence_level", sa.String(length=20)),
            ("confidence_explanation", sa.Text()),
            ("evidence_strength", sa.String(length=20)),
            ("independent_source_count", sa.Integer()),
            ("first_observed_at", UTCDateTime()),
            ("last_observed_at", UTCDateTime()),
        ):
            batch_op.alter_column(
                column_name,
                existing_type=column_type,
                nullable=False,
            )
        batch_op.create_index(
            "ix_misa_research_findings_category",
            ["research_job_id", "iteration_id", "category"],
        )
        batch_op.create_index("ix_misa_research_findings_dedupe_key", ["dedupe_key"])

    op.create_table(
        "misa_research_evidence",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("research_job_id", sa.Uuid(), nullable=False),
        sa.Column("iteration_id", sa.Uuid(), nullable=False),
        sa.Column("source_ref", sa.String(length=500), nullable=False),
        sa.Column("source_type", sa.String(length=40), nullable=False),
        sa.Column("source_label", sa.String(length=500), nullable=True),
        sa.Column("original_url", sa.String(length=2000), nullable=True),
        sa.Column("original_post_permalink", sa.String(length=2000), nullable=True),
        sa.Column("document_reference", sa.String(length=500), nullable=True),
        sa.Column("content_location", sa.String(length=500), nullable=True),
        sa.Column("relevant_excerpt", sa.Text(), nullable=True),
        sa.Column("collected_at", UTCDateTime(), nullable=False),
        sa.Column("published_at", UTCDateTime(), nullable=True),
        sa.Column("agent_name", sa.String(length=100), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=True),
        sa.Column("access_status", sa.String(length=30), nullable=False),
        sa.Column("access_limitation", sa.String(length=1000), nullable=True),
        sa.Column("source_authority", sa.String(length=40), nullable=True),
        sa.Column("is_simulated", sa.Boolean(), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.CheckConstraint(
            "access_status IN ('AVAILABLE', 'ACCESS_ISSUE', 'NOT_CHECKED', 'SIMULATED', 'UNAVAILABLE', 'UNKNOWN')",
            name="ck_misa_research_evidence_access",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "research_job_id"],
            ["misa_research_jobs.owner_user_id", "misa_research_jobs.id"],
            name="fk_misa_research_evidence_job_owner",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "research_job_id", "iteration_id"],
            [
                "misa_research_iterations.owner_user_id",
                "misa_research_iterations.research_job_id",
                "misa_research_iterations.id",
            ],
            name="fk_misa_research_evidence_iteration_job_owner",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("owner_user_id", "id", name="uq_misa_research_evidence_owner_id"),
        sa.UniqueConstraint(
            "owner_user_id",
            "research_job_id",
            "iteration_id",
            "id",
            name="uq_misa_research_evidence_owner_job_iter_id",
        ),
    )
    op.create_index(
        "ix_misa_research_evidence_job",
        "misa_research_evidence",
        ["research_job_id", "iteration_id", "source_ref"],
    )

    op.create_table(
        "misa_research_finding_evidence",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("research_job_id", sa.Uuid(), nullable=False),
        sa.Column("iteration_id", sa.Uuid(), nullable=False),
        sa.Column("finding_id", sa.Uuid(), nullable=False),
        sa.Column("evidence_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "research_job_id", "iteration_id", "finding_id"],
            [
                "misa_research_findings.owner_user_id",
                "misa_research_findings.research_job_id",
                "misa_research_findings.iteration_id",
                "misa_research_findings.id",
            ],
            name="fk_misa_research_finding_evidence_finding",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "research_job_id", "iteration_id", "evidence_id"],
            [
                "misa_research_evidence.owner_user_id",
                "misa_research_evidence.research_job_id",
                "misa_research_evidence.iteration_id",
                "misa_research_evidence.id",
            ],
            name="fk_misa_research_finding_evidence_evidence",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("finding_id", "evidence_id", name="uq_misa_research_finding_evidence"),
    )
    op.create_index(
        "ix_misa_research_finding_evidence_finding",
        "misa_research_finding_evidence",
        ["finding_id"],
    )

    op.create_table(
        "misa_research_finding_reviews",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("research_job_id", sa.Uuid(), nullable=False),
        sa.Column("iteration_id", sa.Uuid(), nullable=False),
        sa.Column("finding_id", sa.Uuid(), nullable=False),
        sa.Column("reviewer_user_id", sa.Uuid(), nullable=False),
        sa.Column("previous_decision", sa.String(length=20), nullable=False),
        sa.Column("decision", sa.String(length=20), nullable=False),
        sa.Column("note", sa.String(length=1000), nullable=True),
        sa.Column("reviewed_at", UTCDateTime(), nullable=False),
        sa.CheckConstraint(
            "decision IN ('ACCEPTED', 'REJECTED', 'NEEDS_RESEARCH')",
            name="ck_misa_research_finding_review_decision",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "research_job_id", "iteration_id", "finding_id"],
            [
                "misa_research_findings.owner_user_id",
                "misa_research_findings.research_job_id",
                "misa_research_findings.iteration_id",
                "misa_research_findings.id",
            ],
            name="fk_misa_research_finding_review_finding",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["reviewer_user_id"],
            ["misa_user_accounts.id"],
            name="fk_misa_research_finding_review_user",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_misa_research_finding_reviews",
        "misa_research_finding_reviews",
        ["finding_id", "reviewed_at"],
    )

    op.create_table(
        "misa_research_finding_relations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("research_job_id", sa.Uuid(), nullable=False),
        sa.Column("from_finding_id", sa.Uuid(), nullable=False),
        sa.Column("to_finding_id", sa.Uuid(), nullable=False),
        sa.Column("relation_type", sa.String(length=30), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.CheckConstraint(
            "relation_type IN ('DUPLICATE_OF', 'REPEATS', 'UPDATED_FROM', 'RELATED_TO')",
            name="ck_misa_research_relation_type",
        ),
        sa.CheckConstraint(
            "from_finding_id != to_finding_id",
            name="ck_misa_research_relation_not_self",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "research_job_id", "from_finding_id"],
            [
                "misa_research_findings.owner_user_id",
                "misa_research_findings.research_job_id",
                "misa_research_findings.id",
            ],
            name="fk_misa_research_relation_from",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "research_job_id", "to_finding_id"],
            [
                "misa_research_findings.owner_user_id",
                "misa_research_findings.research_job_id",
                "misa_research_findings.id",
            ],
            name="fk_misa_research_relation_to",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "owner_user_id",
            "research_job_id",
            "from_finding_id",
            "to_finding_id",
            "relation_type",
            name="uq_misa_research_finding_relation",
        ),
    )
    op.create_index(
        "ix_misa_research_finding_relations_from",
        "misa_research_finding_relations",
        ["research_job_id", "from_finding_id"],
    )
    op.create_index(
        "ix_misa_research_finding_relations_to",
        "misa_research_finding_relations",
        ["research_job_id", "to_finding_id"],
    )

    op.create_table(
        "misa_research_conflicts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("research_job_id", sa.Uuid(), nullable=False),
        sa.Column("detected_iteration_id", sa.Uuid(), nullable=False),
        sa.Column("claim_key", sa.String(length=420), nullable=False),
        sa.Column("conflict_key", sa.String(length=64), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("review_status", sa.String(length=20), nullable=False),
        sa.Column("reviewer_user_id", sa.Uuid(), nullable=True),
        sa.Column("reviewed_at", UTCDateTime(), nullable=True),
        sa.Column("resolution_note", sa.String(length=1000), nullable=True),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.CheckConstraint(
            "status IN ('UNRESOLVED', 'RESOLVED', 'NEEDS_RESEARCH')",
            name="ck_misa_research_conflict_status",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "research_job_id"],
            ["misa_research_jobs.owner_user_id", "misa_research_jobs.id"],
            name="fk_misa_research_conflict_job",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "research_job_id", "detected_iteration_id"],
            [
                "misa_research_iterations.owner_user_id",
                "misa_research_iterations.research_job_id",
                "misa_research_iterations.id",
            ],
            name="fk_misa_research_conflict_iteration",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["reviewer_user_id"],
            ["misa_user_accounts.id"],
            name="fk_misa_research_conflict_reviewer",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "owner_user_id",
            "research_job_id",
            "conflict_key",
            name="uq_misa_research_conflict_key",
        ),
        sa.UniqueConstraint(
            "owner_user_id",
            "research_job_id",
            "id",
            name="uq_misa_research_conflict_owner_job_id",
        ),
    )
    op.create_index(
        "ix_misa_research_conflicts_job",
        "misa_research_conflicts",
        ["research_job_id", "status", "created_at"],
    )

    op.create_table(
        "misa_research_conflict_members",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("research_job_id", sa.Uuid(), nullable=False),
        sa.Column("conflict_id", sa.Uuid(), nullable=False),
        sa.Column("finding_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "research_job_id", "conflict_id"],
            [
                "misa_research_conflicts.owner_user_id",
                "misa_research_conflicts.research_job_id",
                "misa_research_conflicts.id",
            ],
            name="fk_misa_research_conflict_member_conflict",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "research_job_id", "finding_id"],
            [
                "misa_research_findings.owner_user_id",
                "misa_research_findings.research_job_id",
                "misa_research_findings.id",
            ],
            name="fk_misa_research_conflict_member_finding",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("conflict_id", "finding_id", name="uq_misa_research_conflict_member"),
    )
    op.create_index(
        "ix_misa_research_conflict_members_conflict",
        "misa_research_conflict_members",
        ["conflict_id"],
    )

    op.create_table(
        "misa_research_conflict_reviews",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("research_job_id", sa.Uuid(), nullable=False),
        sa.Column("conflict_id", sa.Uuid(), nullable=False),
        sa.Column("reviewer_user_id", sa.Uuid(), nullable=False),
        sa.Column("previous_status", sa.String(length=30), nullable=False),
        sa.Column("new_status", sa.String(length=30), nullable=False),
        sa.Column("note", sa.String(length=1000), nullable=True),
        sa.Column("reviewed_at", UTCDateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "research_job_id", "conflict_id"],
            [
                "misa_research_conflicts.owner_user_id",
                "misa_research_conflicts.research_job_id",
                "misa_research_conflicts.id",
            ],
            name="fk_misa_research_conflict_review_conflict",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["reviewer_user_id"],
            ["misa_user_accounts.id"],
            name="fk_misa_research_conflict_review_user",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_misa_research_conflict_reviews",
        "misa_research_conflict_reviews",
        ["conflict_id", "reviewed_at"],
    )

    op.create_table(
        "misa_research_embeddings",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("research_job_id", sa.Uuid(), nullable=False),
        sa.Column("iteration_id", sa.Uuid(), nullable=False),
        sa.Column("evidence_id", sa.Uuid(), nullable=True),
        sa.Column("source_ref", sa.String(length=500), nullable=False),
        sa.Column("model_provider", sa.String(length=100), nullable=True),
        sa.Column("model_name", sa.String(length=160), nullable=True),
        sa.Column("model_version", sa.String(length=160), nullable=True),
        sa.Column("vector_dimensions", sa.Integer(), nullable=True),
        sa.Column("vector", sa.JSON(), nullable=True),
        sa.Column("content_hash", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("error_message", sa.String(length=1000), nullable=True),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.CheckConstraint(
            "status IN ('PENDING', 'READY', 'FAILED', 'UNAVAILABLE')",
            name="ck_misa_research_embedding_status",
        ),
        sa.CheckConstraint(
            "vector_dimensions IS NULL OR vector_dimensions > 0",
            name="ck_misa_research_embedding_dimensions",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "research_job_id"],
            ["misa_research_jobs.owner_user_id", "misa_research_jobs.id"],
            name="fk_misa_research_embedding_job",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "research_job_id", "iteration_id"],
            [
                "misa_research_iterations.owner_user_id",
                "misa_research_iterations.research_job_id",
                "misa_research_iterations.id",
            ],
            name="fk_misa_research_embedding_iteration",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "research_job_id", "iteration_id", "evidence_id"],
            [
                "misa_research_evidence.owner_user_id",
                "misa_research_evidence.research_job_id",
                "misa_research_evidence.iteration_id",
                "misa_research_evidence.id",
            ],
            name="fk_misa_research_embedding_evidence",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_misa_research_embeddings_source",
        "misa_research_embeddings",
        ["owner_user_id", "source_ref"],
    )


def downgrade() -> None:
    raise RuntimeError(
        "Revision 13 downgrades are disabled to preserve research findings and evidence; "
        "restore a verified backup instead."
    )
