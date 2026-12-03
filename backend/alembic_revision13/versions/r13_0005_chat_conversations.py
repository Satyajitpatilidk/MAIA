"""add owner-scoped chatbot messages, tools and citations

Revision ID: r13_0005
Revises: r13_0004
Create Date: 2026-12-01 07:40:00
"""

from alembic import op
import sqlalchemy as sa
import app.db.revision13.base


revision: str = "r13_0005"
down_revision: str | None = "r13_0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("misa_chat_conversations") as batch_op:
        batch_op.create_unique_constraint("uq_misa_chat_owner_id", ["owner_user_id", "id"])

    op.create_table(
        "misa_chat_messages",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("idempotency_key", sa.String(length=160), nullable=True),
        sa.Column("reply_to_message_id", sa.Uuid(), nullable=True),
        sa.Column("provider_mode", sa.String(length=40), nullable=True),
        sa.Column("provider_name", sa.String(length=100), nullable=True),
        sa.Column("model_name", sa.String(length=160), nullable=True),
        sa.Column("metadata", sa.JSON(), nullable=False),
        sa.Column("error_code", sa.String(length=80), nullable=True),
        sa.Column("cancel_requested", sa.Boolean(), nullable=False),
        sa.Column("created_at", app.db.revision13.base.UTCDateTime(), nullable=False),
        sa.Column("updated_at", app.db.revision13.base.UTCDateTime(), nullable=False),
        sa.Column("completed_at", app.db.revision13.base.UTCDateTime(), nullable=True),
        sa.CheckConstraint("role IN ('USER', 'ASSISTANT', 'TOOL')", name="ck_misa_chat_message_role"),
        sa.CheckConstraint(
            "status IN ('QUEUED', 'STREAMING', 'COMPLETED', 'FAILED', 'CANCELLED')",
            name="ck_misa_chat_message_status",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "conversation_id"],
            ["misa_chat_conversations.owner_user_id", "misa_chat_conversations.id"],
            name="fk_misa_chat_message_conversation_owner",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "reply_to_message_id"],
            ["misa_chat_messages.owner_user_id", "misa_chat_messages.id"],
            name="fk_misa_chat_message_reply_owner",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(["owner_user_id"], ["misa_user_accounts.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("owner_user_id", "id", name="uq_misa_chat_message_owner_id"),
        sa.UniqueConstraint("conversation_id", "sequence", name="uq_misa_chat_message_sequence"),
        sa.UniqueConstraint(
            "owner_user_id",
            "conversation_id",
            "idempotency_key",
            name="uq_misa_chat_message_idempotency",
        ),
    )
    op.create_index(
        "ix_misa_chat_messages_conversation_sequence",
        "misa_chat_messages",
        ["conversation_id", "sequence"],
        unique=False,
    )

    op.create_table(
        "misa_chat_tool_executions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("message_id", sa.Uuid(), nullable=False),
        sa.Column("tool_name", sa.String(length=100), nullable=False),
        sa.Column("input", sa.JSON(), nullable=False),
        sa.Column("output", sa.JSON(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("error_code", sa.String(length=80), nullable=True),
        sa.Column("started_at", app.db.revision13.base.UTCDateTime(), nullable=False),
        sa.Column("finished_at", app.db.revision13.base.UTCDateTime(), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.CheckConstraint("status IN ('SUCCEEDED', 'FAILED', 'TIMED_OUT')", name="ck_misa_chat_tool_status"),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "conversation_id"],
            ["misa_chat_conversations.owner_user_id", "misa_chat_conversations.id"],
            name="fk_misa_chat_tool_conversation_owner",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "message_id"],
            ["misa_chat_messages.owner_user_id", "misa_chat_messages.id"],
            name="fk_misa_chat_tool_message_owner",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_misa_chat_tools_message", "misa_chat_tool_executions", ["message_id", "started_at"], unique=False)

    op.create_table(
        "misa_chat_citations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("message_id", sa.Uuid(), nullable=False),
        sa.Column("source_type", sa.String(length=40), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("source_url", sa.String(length=2000), nullable=True),
        sa.Column("created_at", app.db.revision13.base.UTCDateTime(), nullable=False),
        sa.CheckConstraint(
            "source_type IN ('COMPANY_CONTEXT', 'COMPANY_WEBSITE', 'COMPANY_DOCUMENT')",
            name="ck_misa_chat_citation_source_type",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "conversation_id"],
            ["misa_chat_conversations.owner_user_id", "misa_chat_conversations.id"],
            name="fk_misa_chat_citation_conversation_owner",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["owner_user_id", "message_id"],
            ["misa_chat_messages.owner_user_id", "misa_chat_messages.id"],
            name="fk_misa_chat_citation_message_owner",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(["owner_user_id"], ["misa_user_accounts.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("message_id", "source_type", "source_id", name="uq_misa_chat_citation_source"),
    )
    op.create_index("ix_misa_chat_citations_message", "misa_chat_citations", ["message_id"], unique=False)


def downgrade() -> None:
    raise RuntimeError(
        "Revision 13 downgrades are disabled to preserve conversation, message and citation history; "
        "restore a verified backup instead."
    )
