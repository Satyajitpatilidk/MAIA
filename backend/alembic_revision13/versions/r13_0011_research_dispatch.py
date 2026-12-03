"""Persist the dispatch command for recoverable research execution."""

from alembic import op
import sqlalchemy as sa


revision = "r13_0011"
down_revision = "r13_0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("misa_research_jobs", sa.Column("dispatch_id", sa.Uuid(), nullable=True))
    op.add_column("misa_research_jobs", sa.Column("dispatch_payload", sa.JSON(), nullable=True))


def downgrade() -> None:
    raise RuntimeError("Restore a verified backup to reverse r13_0011 without losing pending research commands.")
