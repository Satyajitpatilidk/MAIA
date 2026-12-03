"""Add administration, integration, profile and permission records.

Revision ID: r13_0009
Revises: r13_0008
"""

from alembic import op
import sqlalchemy as sa

from app.db.revision13.base import UTCDateTime


revision: str = "r13_0009"
down_revision: str | None = "r13_0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("misa_research_tasks") as batch_op:
        batch_op.add_column(
            sa.Column("timeout_seconds", sa.Integer(), server_default="30", nullable=False)
        )

    op.create_table(
        "misa_user_permission_overrides",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("feature", sa.String(length=100), nullable=False),
        sa.Column("action", sa.String(length=80), nullable=False),
        sa.Column("is_enabled", sa.Boolean(), nullable=False),
        sa.Column("changed_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("changed_at", UTCDateTime(), nullable=False),
        sa.CheckConstraint(
            sa.column("is_enabled", sa.Boolean()).in_([sa.false(), sa.true()]),
            name="ck_misa_user_permission_enabled",
        ),
        sa.ForeignKeyConstraint(["changed_by_user_id"], ["misa_user_accounts.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["owner_user_id"], ["misa_user_accounts.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("owner_user_id", "feature", "action", name="uq_misa_user_permission_key"),
    )
    op.create_table(
        "misa_user_profiles",
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("contact_email", sa.String(length=320), nullable=True),
        sa.Column("contact_phone", sa.String(length=40), nullable=True),
        sa.Column("profile_picture_file_id", sa.Uuid(), nullable=True),
        sa.Column("updated_at", UTCDateTime(), nullable=False),
        sa.ForeignKeyConstraint(["owner_user_id"], ["misa_user_accounts.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["profile_picture_file_id"], ["misa_file_assets.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("owner_user_id"),
    )
    op.create_table(
        "misa_provider_connections",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("provider_name", sa.String(length=100), nullable=False),
        sa.Column("display_name", sa.String(length=160), nullable=False),
        sa.Column("model_name", sa.String(length=160), nullable=False),
        sa.Column("base_url", sa.String(length=1000), nullable=True),
        sa.Column("credential_ciphertext", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("is_enabled", sa.Boolean(), nullable=False),
        sa.Column("is_default", sa.Boolean(), nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.Column("updated_at", UTCDateTime(), nullable=False),
        sa.CheckConstraint("status IN ('UNVERIFIED', 'VERIFIED', 'DISABLED')", name="ck_misa_provider_status"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["misa_user_accounts.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_misa_provider_connections_default",
        "misa_provider_connections",
        ["is_default", "is_enabled"],
    )
    op.create_table(
        "misa_integration_connections",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("integration_type", sa.String(length=100), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("config", sa.JSON(), nullable=False),
        sa.Column("credential_ciphertext", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("is_enabled", sa.Boolean(), nullable=False),
        sa.Column("is_default", sa.Boolean(), nullable=False),
        sa.Column("automatic_fallback", sa.Boolean(), nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.Column("updated_at", UTCDateTime(), nullable=False),
        sa.CheckConstraint("status IN ('UNVERIFIED', 'VERIFIED', 'DISABLED')", name="ck_misa_integration_status"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["misa_user_accounts.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_misa_integration_type_default",
        "misa_integration_connections",
        ["integration_type", "is_default", "is_enabled"],
    )
    op.create_table(
        "misa_integration_connection_tests",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("connection_kind", sa.String(length=20), nullable=False),
        sa.Column("connection_id", sa.Uuid(), nullable=False),
        sa.Column("outcome", sa.String(length=20), nullable=False),
        sa.Column("is_simulated", sa.Boolean(), nullable=False),
        sa.Column("summary", sa.String(length=500), nullable=False),
        sa.Column("tested_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("tested_at", UTCDateTime(), nullable=False),
        sa.CheckConstraint("connection_kind IN ('PROVIDER', 'INTEGRATION')", name="ck_misa_connection_test_kind"),
        sa.CheckConstraint("outcome IN ('SIMULATED', 'UNAVAILABLE', 'SUCCEEDED', 'FAILED')", name="ck_misa_connection_test_outcome"),
        sa.ForeignKeyConstraint(["tested_by_user_id"], ["misa_user_accounts.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_misa_connection_tests_target_time",
        "misa_integration_connection_tests",
        ["connection_kind", "connection_id", "tested_at"],
    )
    op.create_table(
        "misa_research_agent_config_versions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("agent_name", sa.String(length=100), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("timeout_seconds", sa.Integer(), nullable=False),
        sa.Column("max_retries", sa.Integer(), nullable=False),
        sa.Column("changed_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.CheckConstraint("timeout_seconds BETWEEN 1 AND 300", name="ck_misa_agent_config_timeout"),
        sa.CheckConstraint("max_retries BETWEEN 0 AND 5", name="ck_misa_agent_config_retries"),
        sa.ForeignKeyConstraint(["changed_by_user_id"], ["misa_user_accounts.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("agent_name", "version", name="uq_misa_agent_config_version"),
    )
    op.create_index(
        "ix_misa_agent_config_latest",
        "misa_research_agent_config_versions",
        ["agent_name", "version"],
    )


def downgrade() -> None:
    raise RuntimeError(
        "Revision r13_0009 stores administration history and encrypted credentials; "
        "restore a verified backup under an explicitly reviewed recovery procedure."
    )
