"""Frozen r13_0016 table definitions. Extend through later revisions."""

import uuid
import sqlalchemy as sa
from .base import UTCDateTime, utc_now


def define(metadata):
    # Shared keys keep every parent link in the authenticated owner boundary.
    tables = []
    U, I, J, T, D, B = (
        sa.Uuid,
        sa.Integer,
        sa.JSON,
        sa.UnicodeText,
        UTCDateTime,
        sa.Boolean,
    )

    def col(name, kind, optional=False, **kw):
        return sa.Column(name, kind, nullable=optional, **kw)

    def link(column, parent):
        return sa.ForeignKeyConstraint(
            ["owner_user_id", column],
            [f"misa_{parent}.owner_user_id", f"misa_{parent}.id"],
        )

    def table(name, *args):
        t = sa.Table(
            "misa_brand_" + name,
            metadata,
            sa.Column("id", U, primary_key=True, default=uuid.uuid4),
            col("owner_user_id", U),
            col("created_at", D, default=utc_now),
            sa.UniqueConstraint(
                "owner_user_id", "id", name="misa_uq_brand_" + name + "_owner"
            ),
            sa.Index(
                "misa_ix_brand_" + name + "_created", "owner_user_id", "created_at"
            ),
            *args,
        )
        tables.append(t)

    company = lambda: link("company_context_id", "company_contexts")
    profile = lambda: link("brand_profile_id", "brand_profiles")
    job = lambda: link("analysis_job_id", "brand_analysis_jobs")
    asset = lambda: col("file_asset_id", U)

    def request():
        return [
            col("request_id", sa.String(80)),
            col("provider", sa.String(40)),
            col("model", sa.String(150)),
            col("prompt_version", sa.String(60)),
            col("status", sa.String(25)),
            col("completed_at", D, True),
            col("error_code", sa.String(80), True),
        ]

    # Profile heads and staged source processing.
    table(
        "profiles",
        col("company_context_id", U),
        company(),
        col("name", sa.Unicode(200)),
        col("description", T, True),
        col("is_default", B, default=False),
        col("current_approved_version_id", U, True),
        col("lock_version", I, default=0),
        col("updated_at", D, default=utc_now, onupdate=utc_now),
        col("archived_at", D, True),
        sa.Index(
            "misa_ix_brand_company",
            "owner_user_id",
            "company_context_id",
            unique=True,
            sqlite_where=sa.text("is_default=1"),
            postgresql_where=sa.text("is_default"),
            mssql_where=sa.text("is_default=1"),
        ),
    )
    table(
        "analysis_jobs",
        col("brand_profile_id", U),
        profile(),
        *request(),
        col("stage", sa.String(60)),
        col("progress_percent", I, default=0),
        col("configuration_json", J),
        col("checkpoint_json", J, default=dict),
        col("coverage_json", J, default=dict),
        col("keep_frames", B),
        col("cancel_requested", B, default=False),
        col("dispatch_id", U, default=uuid.uuid4),
        col("attempt_count", I, default=1),
        col("heartbeat_at", D, default=utc_now),
        col("error_message", T, True),
        col("started_at", D, True),
        sa.CheckConstraint(
            "progress_percent between 0 and 100", name="misa_ck_brand_progress"
        ),
        sa.UniqueConstraint(
            "owner_user_id", "request_id", name="misa_uq_brand_request"
        ),
        sa.Index("misa_ix_brand_heartbeat", "status", "heartbeat_at"),
    )
    table(
        "sources",
        col("brand_profile_id", U),
        profile(),
        col("analysis_job_id", U, True),
        job(),
        asset(),
        col("source_type", sa.String(12)),
        col("platform", sa.String(20), True),
        col("content_sha256", sa.String(64)),
        col("processing_status", sa.String(20)),
        col("page_count", I, True),
        col("duration_seconds", sa.Float, True),
        col("sampled_frame_count", I, default=0),
        col("metadata_json", J, default=dict),
        col("removed_at", D, True),
        sa.Index("misa_ix_brand_source_profile", "brand_profile_id", "content_sha256"),
    )
    table(
        "evidence",
        col("source_id", U),
        link("source_id", "brand_sources"),
        col("analysis_job_id", U),
        job(),
        col("reference_key", sa.String(120)),
        col("evidence_type", sa.String(20)),
        col("evidence_json", J),
        col("retained_asset_id", U, True),
        sa.UniqueConstraint(
            "analysis_job_id", "reference_key", name="misa_uq_brand_ref"
        ),
    )
    # Immutable files and generation provenance.
    table(
        "profile_versions",
        col("brand_profile_id", U),
        profile(),
        col("analysis_job_id", U, True),
        job(),
        asset(),
        col("version_number", I),
        col("schema_version", I, default=1),
        col("status", sa.String(16)),
        col("content_sha256", sa.String(64)),
        col("summary_json", J),
        col("confidence", sa.String(10)),
        col("source_type", sa.String(20)),
        col("prompt_version", sa.String(60), True),
        col("created_by", U),
        col("approved_by", U, True),
        col("approved_at", D, True),
        sa.UniqueConstraint(
            "brand_profile_id", "version_number", name="misa_uq_brand_version"
        ),
        sa.CheckConstraint(
            "version_number>0 AND status IN ('draft','approved')",
            name="misa_ck_brand_version",
        ),
    )
    table(
        "idea_sets",
        col("company_context_id", U),
        company(),
        col("profile_version_id", U),
        link("profile_version_id", "brand_profile_versions"),
        *request(),
        col("profile_content_sha256", sa.String(64)),
        col("platform", sa.String(12)),
        col("topic", T),
        col("requested_count", I),
        col("request_fingerprint", sa.String(64)),
        col("source_references_json", J),
        sa.UniqueConstraint(
            "owner_user_id", "request_id", name="misa_uq_brand_idea_request"
        ),
        sa.Index("misa_ix_brand_platform", "profile_version_id", "platform"),
    )
    table(
        "ideas",
        col("idea_set_id", U),
        link("idea_set_id", "brand_idea_sets"),
        col("position", I),
        col("platform", sa.String(12)),
        col("format", sa.String(40)),
        col("pillar", sa.Unicode(250)),
        col("title", sa.Unicode(500)),
        col("idea_json", J),
        col("quality_checks_json", J),
        col("claim_review_json", J),
        col("feedback", sa.String(20), True),
        col("approved_by", U, True),
        col("approved_at", D, True),
        sa.UniqueConstraint("idea_set_id", "position", name="misa_uq_brand_position"),
    )
    return tables
