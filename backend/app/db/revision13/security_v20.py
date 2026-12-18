"""Frozen security schema. One current credential record per account."""

import uuid
import sqlalchemy as sa
from .base import UTCDateTime, utc_now


def define(metadata):
    def time(name):
        return sa.Column(name, UTCDateTime())

    def owner(primary=False):
        return sa.Column(
            "user_id", sa.Uuid, sa.ForeignKey("misa_user_accounts.id"), nullable=False, primary_key=primary
        )

    credentials = sa.Table(
        "misa_account_credentials",
        metadata,
        owner(True),
        sa.Column("generation", sa.Integer, nullable=False, default=0),
        sa.Column("issued_by", sa.Uuid, sa.ForeignKey("misa_user_accounts.id")),
        sa.Column("purpose", sa.String(16)),
        sa.Column("temporary_hash", sa.String(255)),
        sa.Column("previous_hash", sa.String(255)),
        time("issued_at"),
        time("expires_at"),
        time("consumed_at"),
        time("cancelled_at"),
        time("setup_at"),
        time("changed_at"),
        time("first_login"),
        time("last_login"),
        time("revoked_at"),
        sa.Index("ix_misa_credentials_last", "last_login"),
        sa.Index("ix_misa_credentials_expiry", "expires_at"),
    )
    sessions = sa.Table(
        "misa_account_sessions",
        metadata,
        sa.Column("id", sa.Uuid, primary_key=True, default=uuid.uuid4),
        owner(),
        sa.Column("purpose", sa.String(16), nullable=False),
        sa.Column("device", sa.String(100), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False, default=utc_now),
        sa.Column("last_seen", UTCDateTime(), nullable=False, default=utc_now),
        sa.Column("expires_at", UTCDateTime(), nullable=False),
        time("revoked_at"),
        sa.Column("reason", sa.String(64)),
        sa.Index("ix_misa_sessions_owner", "user_id", "revoked_at", "expires_at"),
    )
    return credentials, sessions
