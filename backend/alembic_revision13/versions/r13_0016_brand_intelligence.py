"""Add private brand evidence, versions and idea history."""

from alembic import op
from sqlalchemy import MetaData
from app.db.revision13.brand_v16 import define
from app.db.revision13.base import MISA_NAMING_CONVENTION

revision = "r13_0016"
down_revision = "r13_0015"
branch_labels = depends_on = None


def tables():
    # Resolve existing parent keys without recreating application tables.
    from sqlalchemy import Table, Column, Uuid

    metadata = MetaData(naming_convention=MISA_NAMING_CONVENTION)
    Table(
        "misa_company_contexts",
        metadata,
        Column("id", Uuid),
        Column("owner_user_id", Uuid),
    )
    return define(metadata)


def upgrade():
    for table in tables():
        table.create(op.get_bind())


def downgrade():
    for table in reversed(tables()):
        table.drop(op.get_bind())
