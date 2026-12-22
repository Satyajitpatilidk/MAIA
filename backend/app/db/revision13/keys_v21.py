"""Frozen schema for application-wide credential selection."""
import sqlalchemy as sa


def define(metadata):
    return sa.Table(
        "misa_credential_selections", metadata,
        sa.Column("provider", sa.String(40), primary_key=True),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("selection", sa.JSON, nullable=False),
        sa.Column("candidate", sa.JSON),
        sa.Column("previous", sa.JSON),
        sa.Column("health", sa.JSON),
        sa.Column("next_check", sa.BigInteger, nullable=False, default=0),
    )
