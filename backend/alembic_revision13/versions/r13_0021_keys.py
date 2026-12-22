"""Encrypted credential versions and active provider selection."""
import sqlalchemy as sa
from alembic import op
from app.db.revision13.base import MISA_NAMING_CONVENTION
from app.db.revision13.keys_v21 import define

revision = "r13_0021"
down_revision = "r13_0020"
branch_labels = depends_on = None


def tables():
    return [define(sa.MetaData(naming_convention=MISA_NAMING_CONVENTION))]


def upgrade():
    tables()[0].create(op.get_bind())


def downgrade():
    tables()[0].drop(op.get_bind())
