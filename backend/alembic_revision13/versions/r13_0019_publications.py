"""Private published content and historical observations."""
import sqlalchemy as sa
from alembic import op
from app.db.revision13.base import MISA_NAMING_CONVENTION
from app.db.revision13.publications_v19 import define
revision = "r13_0019"
down_revision = "r13_0018"
branch_labels = depends_on = None


def tables():
    m = sa.MetaData(naming_convention=MISA_NAMING_CONVENTION)
    sa.Table("misa_company_contexts", m, sa.Column(
        "id", sa.Uuid), sa.Column("owner_user_id", sa.Uuid))
    return define(m)


def upgrade():
    for t in tables():
        t.create(op.get_bind())


def downgrade():
    for t in reversed(tables()):
        t.drop(op.get_bind())
