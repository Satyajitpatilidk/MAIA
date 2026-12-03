"""Preserve Unicode in core workflows and allow unnormalized competitor records."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.mssql import NVARCHAR


revision = "r13_0012"
down_revision = "r13_0011"
branch_labels = None
depends_on = None

DISPLAY_COLUMNS = (
    ("misa_user_accounts", "username", 120, False),
    ("misa_company_contexts", "name", 200, False),
    ("misa_company_contexts", "industry", 200, True),
    ("misa_company_contexts", "description", None, True),
    ("misa_competitors", "name", 240, False),
    ("misa_competitors", "industry", 200, True),
    ("misa_competitors", "description", None, True),
    ("misa_company_source_checks", "page_title", 500, True),
    ("misa_company_source_checks", "content_text", None, True),
    ("misa_research_jobs", "objective", None, False),
    ("misa_research_findings", "title", 500, False),
    ("misa_research_findings", "summary", None, False),
    ("misa_chat_conversations", "title", 240, False),
    ("misa_chat_messages", "content", None, False),
    ("misa_file_assets", "original_filename", 300, False),
    ("misa_reports", "title", 240, False),
)


def upgrade() -> None:
    if op.get_context().dialect.name != "mssql":
        return

    for table, column, length, nullable in DISPLAY_COLUMNS:
        op.alter_column(table, column, type_=NVARCHAR(length), existing_nullable=nullable)

    table = "misa_competitors"
    op.drop_constraint("uq_misa_competitor_owner_key", table, type_="unique")
    op.create_index(
        "ux_misa_competitor_owner_key", table, ["owner_user_id", "normalized_key"],
        unique=True, mssql_where=sa.text("normalized_key IS NOT NULL"),
    )


def downgrade() -> None:
    raise RuntimeError("Restore a verified backup to reverse r13_0012 without losing Unicode or competitor data.")
