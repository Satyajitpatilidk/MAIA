"""Allow multiple ordinary assistant replies in a SQL Server conversation."""

from alembic import op
import sqlalchemy as sa


revision = "r13_0010"
down_revision = "r13_0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_context().dialect.name != "mssql":
        return
    table = "misa_chat_messages"
    op.drop_constraint("uq_misa_chat_message_idempotency", table, type_="unique")
    op.create_index(
        "ux_misa_chat_message_idempotency",
        table,
        ["owner_user_id", "conversation_id", "idempotency_key"],
        unique=True,
        mssql_where=sa.text("idempotency_key IS NOT NULL"),
    )


def downgrade() -> None:
    raise RuntimeError("Restore a verified backup to reverse r13_0010 without risking chat history.")
