"""Frozen schema for Geo Locator, r13_0017."""

from uuid import uuid4

from sqlalchemy import (
    JSON,
    Float,
    ForeignKey,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy import Column as C

from .base import UTCDateTime, utc_now


def define(metadata):
    def key():
        return C("id", Uuid, primary_key=True, default=uuid4)

    def owner():
        return C("owner", Uuid, nullable=False, index=True)

    def parent(name):
        return C(
            name + "_id",
            Uuid,
            ForeignKey("misa_geo_" + name + "s.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        )

    def location():
        return [
            C("city", String(160)),
            C("region", String(160)),
            C("country", String(2)),
            C("lat", Float),
            C("lon", Float),
        ]

    runs = Table(
        "misa_geo_runs",
        metadata,
        key(),
        owner(),
        C("company_id", Uuid),
        C("created_at", UTCDateTime(), default=utc_now, nullable=False),
        C("updated_at", UTCDateTime(), default=utc_now, onupdate=utc_now),
        C("source_type", String(12)),
        C("status", String(20)),
        C("progress", Integer, default=0),
        C("counts", JSON),
        C("issues", JSON),
        C("providers", JSON),
        C("error", Text),
    )
    results = Table(
        "misa_geo_results",
        metadata,
        key(),
        parent("run"),
        C("ip_prefix", String(50)),
        C("raw_ip", String(45)),
        C("expires_at", UTCDateTime(), index=True),
        C("visit_count", Integer),
        C("first_seen", UTCDateTime()),
        C("last_seen", UTCDateTime()),
        *location(),
        C("accuracy_radius", Integer),
        C("confidence", String(12)),
        C("reason", Text),
        C("status", String(16)),
        C("sources_json", JSON),
        C("page_paths_json", JSON),
        C("device_type", String(20)),
        C("details", JSON),
    )
    visits = Table(
        "misa_geo_visits",
        metadata,
        key(),
        parent("result"),
        C("first_seen", UTCDateTime()),
        C("last_seen", UTCDateTime()),
        C("device_type", String(20)),
        C("pages", JSON),
    )
    rules = Table(
        "misa_geo_overrides",
        metadata,
        key(),
        owner(),
        C("ip_prefix", String(50), nullable=False),
        *location(),
        C("confirmed_by", Uuid),
        C("confirmed_at", UTCDateTime(), default=utc_now),
        C("note", Text),
        UniqueConstraint("owner", "ip_prefix"),
    )
    predictions = Table(
        "misa_geo_prediction_logs",
        metadata,
        key(),
        parent("result"),
        C("created_at", UTCDateTime(), default=utc_now),
        C("prediction", JSON),
    )
    return runs, results, visits, rules, predictions
