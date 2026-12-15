"""Store private screenshot-based LinkedIn post analyses."""

from alembic import op
import sqlalchemy as sa


revision = "r13_0013"
down_revision = "r13_0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "misa_competitor_linkedin_analyses",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("competitor_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("model_provider", sa.String(length=40), nullable=False),
        sa.Column("model_name", sa.String(length=160), nullable=False),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("images", sa.JSON(), nullable=False),
        sa.Column("result", sa.Text(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('QUEUED', 'RUNNING', 'COMPLETED', 'FAILED')", name="ck_misa_linkedin_analysis_status"),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "competitor_id"],
            ["misa_competitors.owner_user_id", "misa_competitors.id"],
            name="fk_misa_linkedin_analysis_competitor_owner",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_misa_linkedin_analysis_owner_competitor",
        "misa_competitor_linkedin_analyses",
        ["owner_user_id", "competitor_id", "created_at"],
    )


def downgrade() -> None:
    raise RuntimeError("Restore a verified backup to reverse r13_0013 without losing LinkedIn analysis history.")
