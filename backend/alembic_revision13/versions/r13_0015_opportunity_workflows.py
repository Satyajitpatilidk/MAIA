"""Campaigns, durable source checkpoints and lead review state."""
import sqlalchemy as sa
from alembic import op

revision = "r13_0015"
down_revision = "r13_0014"
branch_labels = None
depends_on = None


def owner(name):
    return sa.ForeignKeyConstraint(
        ["owner_user_id", "company_context_id"],
        ["misa_company_contexts.owner_user_id", "misa_company_contexts.id"],
        name=name, ondelete="CASCADE",
    )


def upgrade():
    op.add_column("misa_opportunity_leads", sa.Column("workflow", sa.JSON()))
    op.add_column("misa_opportunity_leads", sa.Column("lock_version", sa.Integer(), nullable=False, server_default="1"))
    op.create_table(
        "misa_opportunity_campaigns",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("company_context_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Unicode(120), nullable=False),
        sa.Column("configuration", sa.JSON(), nullable=False),
        sa.Column("interval_minutes", sa.Integer(), nullable=False),
        sa.Column("lookback_hours", sa.Integer(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("next_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        owner("fk_oi_campaign_owner"),
    )
    op.create_index("ix_oi_campaign_due", "misa_opportunity_campaigns", ["enabled", "next_at"])
    op.create_table(
        "misa_opportunity_runs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("company_context_id", sa.Uuid(), nullable=False),
        sa.Column("campaign_id", sa.Uuid()),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        owner("fk_oi_run_owner"),
    )
    op.create_index("ix_oi_run_context", "misa_opportunity_runs", ["company_context_id", "created_at"])


def downgrade():
    op.drop_table("misa_opportunity_runs")
    op.drop_table("misa_opportunity_campaigns")
    op.drop_column("misa_opportunity_leads", "lock_version")
    op.drop_column("misa_opportunity_leads", "workflow")
