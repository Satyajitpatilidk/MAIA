"""Add private Geo Locator history, rules and inactive prediction log."""

from sqlalchemy import MetaData

from alembic import op
from app.db.revision13.base import MISA_NAMING_CONVENTION
from app.db.revision13.geo_v17 import define

revision = "r13_0017"
down_revision = "r13_0016"
branch_labels = depends_on = None


def tables():
    return define(MetaData(naming_convention=MISA_NAMING_CONVENTION))


def upgrade():
    for table in tables():
        table.create(op.get_bind())


def downgrade():
    for table in reversed(tables()):
        table.drop(op.get_bind())
