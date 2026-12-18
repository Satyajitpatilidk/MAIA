"""Frozen traffic evidence schema for r13_0018."""

from sqlalchemy import Column, Table, ForeignKey, Index, String, Integer, Uuid, JSON
from .base import UTCDateTime


def define(metadata):
    return Table(
        "misa_geo_traffic",
        metadata,
        Column("run_id", Uuid, ForeignKey("misa_geo_runs.id", ondelete="CASCADE"), primary_key=True),
        Column("unit", String(12), primary_key=True),
        Column("ordinal", Integer, primary_key=True),
        Column("result_id", Uuid),
        Column("host", String(253), nullable=False),
        Column("kind", String(20), nullable=False),
        Column("verification", String(20), nullable=False),
        Column("client", String(50), nullable=False),
        Column("device_type", String(20), nullable=False),
        Column("first_seen", UTCDateTime()),
        Column("status", String(10)),
        Column("outcome", String(32)),
        Column("details", JSON, nullable=False),
        Index("ix_geo_traffic_filter", "run_id", "unit", "kind", "verification"),
    )
