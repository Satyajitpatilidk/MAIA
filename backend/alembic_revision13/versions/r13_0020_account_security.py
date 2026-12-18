"""Account onboarding and revocable sessions."""
import sqlalchemy as sa
from alembic import op
from app.db.revision13.base import MISA_NAMING_CONVENTION
from app.db.revision13.security_v20 import define

revision = "r13_0020"
down_revision = "r13_0019"
branch_labels = depends_on = None


def tables():
    metadata = sa.MetaData(naming_convention=MISA_NAMING_CONVENTION)
    sa.Table("misa_user_accounts", metadata, sa.Column("id", sa.Uuid))
    return define(metadata)


def upgrade():
    for table in tables():
        table.create(op.get_bind())


def downgrade():
    for table in reversed(tables()):
        table.drop(op.get_bind())
