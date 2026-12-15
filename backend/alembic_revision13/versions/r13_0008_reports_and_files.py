"""Add immutable research reports and generated-file references.

Revision ID: r13_0008
Revises: r13_0007
"""

import hashlib

from alembic import op
import sqlalchemy as sa

from app.db.revision13.base import UTCDateTime


revision: str = "r13_0008"
down_revision: str | None = "r13_0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()
    with op.batch_alter_table("misa_company_website_sources") as batch_op:
        batch_op.add_column(sa.Column("source_url_hash", sa.String(length=64), nullable=True))
        batch_op.drop_constraint("uq_misa_web_source_url", type_="unique")
    if connection.dialect.name in ("mssql", "mysql"):
        op.alter_column(
            "misa_company_website_sources",
            "source_url",
            existing_type=sa.String(length=400),
            type_=sa.String(length=2000),
            existing_nullable=False,
        )

    source_urls = connection.execute(
        sa.text("SELECT DISTINCT source_url FROM misa_company_website_sources")
    ).scalars().all()
    for source_url in source_urls:
        connection.execute(
            sa.text(
                "UPDATE misa_company_website_sources SET source_url_hash = :url_hash "
                "WHERE source_url = :source_url"
            ),
            {
                "url_hash": hashlib.sha256(source_url.encode("utf-8")).hexdigest(),
                "source_url": source_url,
            },
        )

    with op.batch_alter_table("misa_company_website_sources") as batch_op:
        batch_op.alter_column(
            "source_url_hash",
            existing_type=sa.String(length=64),
            nullable=False,
        )
        batch_op.create_unique_constraint(
            "uq_misa_web_source_hash",
            ["company_context_id", "source_url_hash"],
        )

    op.create_table(
        "misa_reports",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("company_context_id", sa.Uuid(), nullable=True),
        sa.Column("research_job_id", sa.Uuid(), nullable=False),
        sa.Column("iteration_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=240), nullable=False),
        sa.Column("report_type", sa.String(length=40), nullable=False),
        sa.Column("competitor_ids", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.Column("updated_at", UTCDateTime(), nullable=False),
        sa.CheckConstraint(
            "report_type IN ('COMPETITOR_ANALYSIS', 'COMPANY_RESEARCH', "
            "'MARKETING_STRATEGY_ANALYSIS', 'SOCIAL_MEDIA_ANALYSIS', 'COMPARATIVE_ANALYSIS')",
            name="ck_misa_report_type",
        ),
        sa.CheckConstraint(
            "status IN ('GENERATING', 'READY', 'FAILED')",
            name="ck_misa_report_status",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "company_context_id"],
            ["misa_company_contexts.owner_user_id", "misa_company_contexts.id"],
            name="fk_misa_report_context_owner",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "research_job_id"],
            ["misa_research_jobs.owner_user_id", "misa_research_jobs.id"],
            name="fk_misa_report_job_owner",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "research_job_id", "iteration_id"],
            [
                "misa_research_iterations.owner_user_id",
                "misa_research_iterations.research_job_id",
                "misa_research_iterations.id",
            ],
            name="fk_misa_report_iteration_owner",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("owner_user_id", "id", name="uq_misa_report_owner_id"),
    )
    op.create_index(
        "ix_misa_reports_owner_updated",
        "misa_reports",
        ["owner_user_id", "updated_at"],
    )

    op.create_table(
        "misa_report_versions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("report_id", sa.Uuid(), nullable=False),
        sa.Column("research_job_id", sa.Uuid(), nullable=False),
        sa.Column("iteration_id", sa.Uuid(), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("selected_sections", sa.JSON(), nullable=False),
        sa.Column("content", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("error_message", sa.String(length=1000), nullable=True),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.Column("completed_at", UTCDateTime(), nullable=True),
        sa.CheckConstraint(
            "status IN ('GENERATING', 'READY', 'FAILED')",
            name="ck_misa_report_version_status",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "report_id"],
            ["misa_reports.owner_user_id", "misa_reports.id"],
            name="fk_misa_report_version_report_owner",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "research_job_id", "iteration_id"],
            [
                "misa_research_iterations.owner_user_id",
                "misa_research_iterations.research_job_id",
                "misa_research_iterations.id",
            ],
            name="fk_misa_report_version_iteration_owner",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "owner_user_id",
            "report_id",
            "version_number",
            name="uq_misa_report_version_number",
        ),
        sa.UniqueConstraint(
            "owner_user_id",
            "report_id",
            "research_job_id",
            "iteration_id",
            "id",
            name="uq_misa_report_version_scope",
        ),
    )
    op.create_index(
        "ix_misa_report_versions_report",
        "misa_report_versions",
        ["report_id", "version_number"],
    )

    op.create_table(
        "misa_report_version_findings",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("report_id", sa.Uuid(), nullable=False),
        sa.Column("report_version_id", sa.Uuid(), nullable=False),
        sa.Column("research_job_id", sa.Uuid(), nullable=False),
        sa.Column("iteration_id", sa.Uuid(), nullable=False),
        sa.Column("finding_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            [
                "owner_user_id",
                "report_id",
                "research_job_id",
                "iteration_id",
                "report_version_id",
            ],
            [
                "misa_report_versions.owner_user_id",
                "misa_report_versions.report_id",
                "misa_report_versions.research_job_id",
                "misa_report_versions.iteration_id",
                "misa_report_versions.id",
            ],
            name="fk_misa_report_finding_version",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "research_job_id", "iteration_id", "finding_id"],
            [
                "misa_research_findings.owner_user_id",
                "misa_research_findings.research_job_id",
                "misa_research_findings.iteration_id",
                "misa_research_findings.id",
            ],
            name="fk_misa_report_finding_source",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "report_version_id",
            "finding_id",
            name="uq_misa_report_version_finding",
        ),
    )

    op.create_table(
        "misa_report_version_files",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("report_id", sa.Uuid(), nullable=False),
        sa.Column("report_version_id", sa.Uuid(), nullable=False),
        sa.Column("research_job_id", sa.Uuid(), nullable=False),
        sa.Column("iteration_id", sa.Uuid(), nullable=False),
        sa.Column("file_asset_id", sa.Uuid(), nullable=False),
        sa.Column("format", sa.String(length=10), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.CheckConstraint(
            "format IN ('PDF', 'DOCX', 'XLSX', 'CSV')",
            name="ck_misa_report_file_format",
        ),
        sa.ForeignKeyConstraint(
            [
                "owner_user_id",
                "report_id",
                "research_job_id",
                "iteration_id",
                "report_version_id",
            ],
            [
                "misa_report_versions.owner_user_id",
                "misa_report_versions.report_id",
                "misa_report_versions.research_job_id",
                "misa_report_versions.iteration_id",
                "misa_report_versions.id",
            ],
            name="fk_misa_report_file_version",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["file_asset_id"],
            ["misa_file_assets.id"],
            name="fk_misa_report_file_asset",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "report_version_id",
            "format",
            name="uq_misa_report_version_format",
        ),
        sa.UniqueConstraint("file_asset_id", name="uq_misa_report_file_asset"),
    )
    op.create_index(
        "ix_misa_report_files_owner",
        "misa_report_version_files",
        ["owner_user_id", "created_at"],
    )


def downgrade() -> None:
    raise RuntimeError("r13_0008 is irreversible to protect generated reports and file metadata")
