"""Company discovery settings and conversation assessments."""
import sqlalchemy as sa
from alembic import op

revision = "r13_0014"
down_revision = "r13_0013"
branch_labels = None
depends_on = None


def ownership(kind):
    return sa.ForeignKeyConstraint(
        ["owner_user_id", "company_context_id"],
        ["misa_company_contexts.owner_user_id", "misa_company_contexts.id"],
        name=f"fk_oi_{kind}_owner", ondelete="CASCADE",
    )


def upgrade():
    op.create_table(
        "misa_opportunity_workspaces",
        sa.Column("company_context_id", sa.Uuid(), primary_key=True),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("configuration", sa.JSON(), nullable=False),
        ownership("workspace"),
    )
    op.create_table(
        "misa_opportunity_leads",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("company_context_id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("source_key", sa.String(160), nullable=False),
        sa.Column("assessment", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=False),
        ownership("lead"),
        sa.UniqueConstraint("company_context_id", "source_key", name="uq_oi_lead_source"),
    )


def downgrade():
    op.drop_table("misa_opportunity_leads")
    op.drop_table("misa_opportunity_workspaces")
