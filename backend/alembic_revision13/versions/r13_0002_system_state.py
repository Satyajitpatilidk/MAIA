"""Add the uniqueness guard for one-time Super Admin bootstrap."""

from alembic import op
import sqlalchemy as sa
import app.db.revision13.base

revision = "r13_0002"
down_revision = "r13_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "misa_system_state",
        sa.Column("key", sa.String(length=100), nullable=False),
        sa.Column("value", sa.String(length=500), nullable=False),
        sa.Column("updated_at", app.db.revision13.base.UTCDateTime(), nullable=False),
        sa.PrimaryKeyConstraint("key"),
    )


def downgrade() -> None:
    raise RuntimeError(
        "Revision 13 migration downgrades are disabled to protect user data; restore a verified backup instead."
    )
