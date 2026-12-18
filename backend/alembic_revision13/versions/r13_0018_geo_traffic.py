"""Store masked Geo traffic requests and estimated sessions."""

from sqlalchemy import MetaData
from alembic import op
from app.db.revision13.base import MISA_NAMING_CONVENTION
from app.db.revision13.geo_v17 import define as geo_tables
from app.db.revision13.traffic_v18 import define

revision = "r13_0018"
down_revision = "r13_0017"
branch_labels = depends_on = None


def tables():
    metadata = MetaData(naming_convention=MISA_NAMING_CONVENTION)
    geo_tables(metadata)
    return [define(metadata)]


def upgrade():
    tables()[0].create(op.get_bind())


def downgrade():
    tables()[0].drop(op.get_bind())
