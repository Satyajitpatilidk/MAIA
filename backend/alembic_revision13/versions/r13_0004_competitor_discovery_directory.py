"""add competitor directory profile fields, discovery lifecycle and crawl url approvals

Revision ID: r13_0004
Revises: r13_0003
Create Date: 2026-12-01 06:15:00.000000

"""
from alembic import op
import sqlalchemy as sa
import app.db.revision13.base


revision: str = "r13_0004"
down_revision: str | None = "r13_0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("misa_competitors") as batch_op:
        batch_op.add_column(sa.Column("description", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("profile", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("approval_status", sa.String(length=20), nullable=True))
        batch_op.add_column(sa.Column("classification", sa.String(length=20), nullable=True))
        batch_op.add_column(sa.Column("geographic_tier", sa.String(length=20), nullable=True))
        batch_op.add_column(sa.Column("location", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("industry", sa.String(length=200), nullable=True))
        batch_op.add_column(sa.Column("product_service_overlap", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("products_services", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("classification_reason", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("confidence", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("uncertainty", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("normalized_key", sa.String(length=320), nullable=True))
        batch_op.add_column(
            sa.Column("is_simulated", sa.Boolean(), nullable=False, server_default=sa.false())
        )
        batch_op.add_column(sa.Column("approved_at", app.db.revision13.base.UTCDateTime(), nullable=True))
        batch_op.add_column(sa.Column("last_researched_at", app.db.revision13.base.UTCDateTime(), nullable=True))
        batch_op.add_column(sa.Column("updated_at", app.db.revision13.base.UTCDateTime(), nullable=True))
        batch_op.create_unique_constraint("uq_misa_competitor_owner_key", ["owner_user_id", "normalized_key"])
        batch_op.create_check_constraint(
            "ck_misa_competitor_approval_status",
            "approval_status IS NULL OR approval_status IN ('APPROVED', 'PENDING', 'REJECTED')",
        )
        batch_op.create_check_constraint(
            "ck_misa_competitor_classification",
            "classification IS NULL OR classification IN ('DIRECT', 'INDIRECT', 'POTENTIAL')",
        )
        batch_op.create_check_constraint(
            "ck_misa_competitor_geo_tier",
            "geographic_tier IS NULL OR geographic_tier IN ('LOCAL', 'CITY', 'STATE', 'NATIONAL', 'GLOBAL')",
        )
        batch_op.create_index("ix_misa_competitors_owner_approval", ["owner_user_id", "approval_status"], unique=False)

    op.execute("UPDATE misa_competitors SET updated_at = created_at WHERE updated_at IS NULL")
    op.execute(
        "UPDATE misa_competitors SET approval_status = CASE "
        "WHEN status = 'confirmed' THEN 'APPROVED' "
        "WHEN status = 'archived' THEN 'REJECTED' "
        "ELSE 'APPROVED' END WHERE approval_status IS NULL"
    )

    op.create_table(
        "misa_discovery_sessions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("company_context_id", sa.Uuid(), nullable=True),
        sa.Column("seed_company_name", sa.String(length=240), nullable=False),
        sa.Column("seed_website", sa.String(length=1000), nullable=True),
        sa.Column("seed_context", sa.JSON(), nullable=False),
        sa.Column("geography", sa.JSON(), nullable=False),
        sa.Column("geographic_tiers", sa.JSON(), nullable=False),
        sa.Column("permitted_sources", sa.JSON(), nullable=False),
        sa.Column("selected_research_focus", sa.JSON(), nullable=False),
        sa.Column("suggested_research_focus", sa.JSON(), nullable=False),
        sa.Column("selected_target_competitor_ids", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("provider_mode", sa.String(length=20), nullable=False),
        sa.Column("retry_count", sa.Integer(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("started_at", app.db.revision13.base.UTCDateTime(), nullable=True),
        sa.Column("completed_at", app.db.revision13.base.UTCDateTime(), nullable=True),
        sa.Column("created_at", app.db.revision13.base.UTCDateTime(), nullable=False),
        sa.Column("updated_at", app.db.revision13.base.UTCDateTime(), nullable=False),
        sa.CheckConstraint(
            "status IN ('CONFIGURED', 'RUNNING', 'PARTIAL', 'COMPLETED', 'FAILED')",
            name="ck_misa_discovery_session_status",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "company_context_id"],
            ["misa_company_contexts.owner_user_id", "misa_company_contexts.id"],
            name="fk_misa_discovery_context_owner",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(["owner_user_id"], ["misa_user_accounts.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("owner_user_id", "id", name="uq_misa_discovery_session_owner"),
    )
    op.create_index("ix_misa_discovery_owner_created", "misa_discovery_sessions", ["owner_user_id", "created_at"], unique=False)

    op.create_table(
        "misa_discovery_tier_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("tier", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("provider_mode", sa.String(length=20), nullable=False),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("candidate_count", sa.Integer(), nullable=False),
        sa.Column("usage_metadata", sa.JSON(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("started_at", app.db.revision13.base.UTCDateTime(), nullable=True),
        sa.Column("created_at", app.db.revision13.base.UTCDateTime(), nullable=False),
        sa.Column("finished_at", app.db.revision13.base.UTCDateTime(), nullable=True),
        sa.CheckConstraint("tier IN ('LOCAL', 'CITY', 'STATE', 'NATIONAL', 'GLOBAL')", name="ck_misa_tier_run_tier"),
        sa.CheckConstraint("status IN ('RUNNING', 'COMPLETED', 'FAILED', 'SKIPPED')", name="ck_misa_tier_run_status"),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "session_id"],
            ["misa_discovery_sessions.owner_user_id", "misa_discovery_sessions.id"],
            name="fk_misa_tier_run_session_owner",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("owner_user_id", "id", name="uq_misa_discovery_tier_run_owner"),
    )
    op.create_index("ix_misa_discovery_tier_session", "misa_discovery_tier_runs", ["session_id", "created_at"], unique=False)

    op.create_table(
        "misa_discovery_candidates",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("tier_run_id", sa.Uuid(), nullable=False),
        sa.Column("competitor_id", sa.Uuid(), nullable=True),
        sa.Column("name", sa.String(length=240), nullable=False),
        sa.Column("website", sa.String(length=1000), nullable=True),
        sa.Column("location", sa.JSON(), nullable=True),
        sa.Column("geographic_tier", sa.String(length=20), nullable=False),
        sa.Column("industry", sa.String(length=200), nullable=True),
        sa.Column("product_service_overlap", sa.JSON(), nullable=False),
        sa.Column("classification", sa.String(length=20), nullable=False),
        sa.Column("classification_reason", sa.Text(), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("uncertainty", sa.Text(), nullable=True),
        sa.Column("dedupe_key", sa.String(length=320), nullable=False),
        sa.Column("review_status", sa.String(length=20), nullable=False),
        sa.Column("reviewed_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("reviewed_at", app.db.revision13.base.UTCDateTime(), nullable=True),
        sa.Column("is_simulated", sa.Boolean(), nullable=False),
        sa.Column("created_at", app.db.revision13.base.UTCDateTime(), nullable=False),
        sa.CheckConstraint("review_status IN ('PENDING', 'APPROVED', 'REJECTED')", name="ck_misa_candidate_review_status"),
        sa.CheckConstraint("classification IN ('DIRECT', 'INDIRECT', 'POTENTIAL')", name="ck_misa_candidate_classification"),
        sa.CheckConstraint(
            "geographic_tier IN ('LOCAL', 'CITY', 'STATE', 'NATIONAL', 'GLOBAL')",
            name="ck_misa_candidate_geo_tier",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "session_id"],
            ["misa_discovery_sessions.owner_user_id", "misa_discovery_sessions.id"],
            name="fk_misa_candidate_session_owner",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "tier_run_id"],
            ["misa_discovery_tier_runs.owner_user_id", "misa_discovery_tier_runs.id"],
            name="fk_misa_candidate_tier_run_owner",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "competitor_id"],
            ["misa_competitors.owner_user_id", "misa_competitors.id"],
            name="fk_misa_candidate_competitor_owner",
            ondelete="NO ACTION" if op.get_bind().dialect.name == "mysql" else "SET NULL",
        ),
        sa.ForeignKeyConstraint(["reviewed_by_user_id"], ["misa_user_accounts.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("owner_user_id", "id", name="uq_misa_candidate_owner_id"),
        sa.UniqueConstraint("owner_user_id", "session_id", "dedupe_key", name="uq_misa_candidate_session_key"),
    )
    op.create_index("ix_misa_candidates_session_status", "misa_discovery_candidates", ["session_id", "review_status"], unique=False)

    op.create_table(
        "misa_discovery_candidate_evidence",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("tier_run_id", sa.Uuid(), nullable=False),
        sa.Column("source_reference", sa.String(length=2000), nullable=False),
        sa.Column("source_url", sa.String(length=2000), nullable=True),
        sa.Column("title", sa.String(length=500), nullable=True),
        sa.Column("excerpt", sa.Text(), nullable=True),
        sa.Column("provider_mode", sa.String(length=20), nullable=False),
        sa.Column("captured_at", app.db.revision13.base.UTCDateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "candidate_id"],
            ["misa_discovery_candidates.owner_user_id", "misa_discovery_candidates.id"],
            name="fk_misa_candidate_evidence_owner",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "tier_run_id"],
            ["misa_discovery_tier_runs.owner_user_id", "misa_discovery_tier_runs.id"],
            name="fk_misa_candidate_evidence_tier_owner",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_misa_candidate_evidence_candidate",
        "misa_discovery_candidate_evidence",
        ["candidate_id", "captured_at"],
        unique=False,
    )

    op.create_table(
        "misa_discovery_candidate_decisions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("competitor_id", sa.Uuid(), nullable=True),
        sa.Column("actor_user_id", sa.Uuid(), nullable=False),
        sa.Column("decision", sa.String(length=20), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_at", app.db.revision13.base.UTCDateTime(), nullable=False),
        sa.CheckConstraint("decision IN ('APPROVED', 'REJECTED')", name="ck_misa_candidate_decision_value"),
        sa.ForeignKeyConstraint(["actor_user_id"], ["misa_user_accounts.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "candidate_id"],
            ["misa_discovery_candidates.owner_user_id", "misa_discovery_candidates.id"],
            name="fk_misa_candidate_decision_owner",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "competitor_id"],
            ["misa_competitors.owner_user_id", "misa_competitors.id"],
            name="fk_misa_candidate_decision_competitor_owner",
            ondelete="NO ACTION" if op.get_bind().dialect.name == "mysql" else "SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_misa_candidate_decisions_candidate",
        "misa_discovery_candidate_decisions",
        ["candidate_id", "created_at"],
        unique=False,
    )

    op.create_table(
        "misa_source_url_approvals",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("competitor_id", sa.Uuid(), nullable=True),
        sa.Column("discovery_candidate_id", sa.Uuid(), nullable=True),
        sa.Column("url", sa.String(length=2000), nullable=False),
        sa.Column("url_hash", sa.String(length=64), nullable=False),
        sa.Column("scope", sa.String(length=40), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("approved_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("approved_at", app.db.revision13.base.UTCDateTime(), nullable=False),
        sa.Column("revoked_at", app.db.revision13.base.UTCDateTime(), nullable=True),
        sa.CheckConstraint("scope IN ('COMPETITOR_CRAWL', 'DISCOVERY_SOURCE')", name="ck_misa_url_approval_scope"),
        sa.CheckConstraint("status IN ('APPROVED', 'REVOKED')", name="ck_misa_url_approval_status"),
        sa.ForeignKeyConstraint(["approved_by_user_id"], ["misa_user_accounts.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "competitor_id"],
            ["misa_competitors.owner_user_id", "misa_competitors.id"],
            name="fk_misa_url_approval_competitor_owner",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "discovery_candidate_id"],
            ["misa_discovery_candidates.owner_user_id", "misa_discovery_candidates.id"],
            name="fk_misa_url_approval_candidate_owner",
            ondelete="NO ACTION" if op.get_bind().dialect.name == "mysql" else "SET NULL",
        ),
        sa.ForeignKeyConstraint(["owner_user_id"], ["misa_user_accounts.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("owner_user_id", "competitor_id", "url_hash", name="uq_misa_url_approval_comp_hash"),
    )
    op.create_index("ix_misa_url_approvals_owner_competitor", "misa_source_url_approvals", ["owner_user_id", "competitor_id"], unique=False)


def downgrade() -> None:
    raise RuntimeError(
        "Revision 13 downgrades are disabled to protect retained competitor directory, discovery and approval history; "
        "restore a verified backup instead."
    )
