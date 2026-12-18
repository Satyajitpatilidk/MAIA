"""Owner authorization happens in the Geo router before these run-scoped queries."""

from collections import Counter
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.db.revision13.models import geo_traffic as table

from .reports import spreadsheet
from .traffic import CHECKS, KINDS


class Filters(BaseModel):
    unit: Literal["requests", "sessions"] = "requests"
    kind: Literal["", "human", "search", "ai", "assistant", "service", "suspected", "unknown"] = ""
    verification: Literal["", "matched", "current", "unverified", "none"] = ""
    host: str = Field("", max_length=253)
    sort: Literal["ordinal", "first_seen", "kind", "client"] = "ordinal"
    desc: bool = False
    offset: int = Field(0, ge=0)
    limit: int = Field(50, ge=1, le=200)


def query(key, f):
    c = table.c
    q = select(table).where(c.run_id == key, c.unit == f.unit)
    for name in ("kind", "verification", "host"):
        if value := getattr(f, name):
            q = q.where(c[name] == value)
    column = c[f.sort]
    return (
        q.order_by(column.desc() if f.desc else column, c.ordinal)
        if f.sort != "ordinal"
        else q.order_by(column.desc() if f.desc else column)
    )


def facets(db, key, f):
    c = table.c
    columns = (c.kind, c.verification, c.host)
    counts = {"kind": dict.fromkeys(KINDS, 0), "verification": dict.fromkeys(CHECKS, 0), "host": {}}
    for group in counts.values():
        group["all"] = 0
    for *values, n in db.execute(
        select(*columns, func.count()).where(c.run_id == key, c.unit == f.unit).group_by(*columns)
    ):
        for i, name in enumerate(counts):
            if all(
                j == i or not getattr(f, k) or getattr(f, k) == values[j] for j, k in enumerate(counts)
            ):
                counts[name][values[i]] = counts[name].get(values[i], 0) + n
                counts[name]["all"] += n
            elif name == "host":
                counts[name].setdefault(values[i], 0)
    # A website may have requests but no groupable sessions. Preserve the
    # selected website when switching units so its zero count stays visible.
    if f.host:
        counts["host"].setdefault(f.host, 0)
    return counts


def report(db, key, f):
    q = query(key, f)
    c = table.c
    counts = facets(db, key, f)
    total = counts["kind"].get(f.kind or "all", 0)
    daily = {}
    groups = {
        name: Counter()
        for name in (
            "Traffic type",
            "Clients",
            "Devices",
            "HTTP status",
            "Top paths",
        )
    }
    # Keep detailed evidence off the wire when aggregating the entire selection.
    path = c.details["path"].as_string() if f.unit == "requests" else c.details["pages"]
    statement = q.order_by(None).with_only_columns(
        c.kind, c.client, c.device_type, c.status, c.first_seen, path
    )
    for kind, client, device, status, stamp, pages in db.execute(statement):
        groups["Traffic type"][kind] += 1
        groups["Clients"][client] += 1
        groups["Devices"][device] += 1
        if status:
            groups["HTTP status"][status] += 1
        if stamp:
            bucket = kind if kind in ("human", "suspected", "unknown") else "declared"
            day = daily.setdefault(stamp.date().isoformat(), Counter())
            day[bucket] += 1
        if pages:
            groups["Top paths"].update([pages] if f.unit == "requests" else set(pages))
    data = [dict(row) for row in db.execute(q.offset(f.offset).limit(f.limit)).mappings()]
    for item in data:
        item.pop("run_id")
        item.pop("result_id")
    return {
        "total": total,
        "items": data,
        "trend": [
            {"date": date, "counts": daily[date], "total": sum(daily[date].values())}
            for date in sorted(daily)[-30:]
        ],
        "counts": counts,
        "groups": [
            {
                "label": name,
                "rows": group.most_common(10),
            }
            for name, group in groups.items()
            if group
        ],
    }


def export(db, key, f, fmt):
    fields = [
        "unit",
        "ordinal",
        "ip",
        "host",
        "first_seen",
        "kind",
        "verification",
        "client",
        "device_type",
        "reason",
        "session",
    ]
    fields += (
        ["status", "outcome", "indicator", "path"]
        if f.unit == "requests"
        else ["requests", "seconds", "limited", "pages"]
    )
    return spreadsheet(fields, db.execute(query(key, f)).mappings(), fmt)
