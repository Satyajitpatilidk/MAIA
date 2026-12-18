import csv
from collections import Counter
from io import BytesIO, StringIO
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from openpyxl import Workbook
from sqlalchemy import select

from app.db.revision13.base import utc_now
from app.db.revision13.models import geo_results as results, geo_traffic
from app.db.revision13.models import geo_visits as visits


def display(row, cfg):
    data = dict(row._mapping)
    raw = data.pop("raw_ip")
    expires = data.pop("expires_at")
    data["ip"] = raw if cfg.keep_raw and raw and expires and expires > utc_now() else data["ip_prefix"]
    return data


def audience(db, key, confidence, human=False):
    query = (
        select(
            results.c.city,
            results.c.region,
            results.c.country,
            results.c.details,
            visits.c.first_seen,
            visits.c.device_type,
            visits.c.pages,
        )
        .select_from(results.outerjoin(visits, results.c.id == visits.c.result_id))
        .where(results.c.run_id == key, results.c.status == "ok")
    )
    if human:
        query = (
            select(
                results.c.city,
                results.c.region,
                results.c.country,
                results.c.details,
                geo_traffic.c.first_seen,
                geo_traffic.c.device_type,
                geo_traffic.c.details["pages"].label("pages"),
            )
            .select_from(results.join(geo_traffic, results.c.id == geo_traffic.c.result_id))
            .where(
                results.c.run_id == key,
                results.c.status == "ok",
                geo_traffic.c.run_id == key,
                geo_traffic.c.unit == "sessions",
                geo_traffic.c.kind == "human",
            )
        )
    if confidence:
        query = query.where(results.c.confidence.in_(confidence))
    groups = {
        name: Counter()
        for name in (
            "Countries",
            "Regions",
            "Cities",
            "Pages",
            "Local hour",
            "Device",
            "Daily trend (UTC)",
        )
    }
    total = timed = 0
    rows = list(db.execute(query))
    by_visit = any(r.first_seen for r in rows)
    for r in rows:
        if by_visit and not r.first_seen:
            continue
        total += 1
        groups["Countries"][r.country or "Unknown"] += 1
        groups["Regions"][f"{r.region} · {r.country}" if r.region else "Unknown"] += 1
        groups["Cities"][f"{r.city} · {r.region or r.country}" if r.city else "Unknown"] += 1
        if not r.first_seen:
            continue
        groups["Pages"].update(set(r.pages))
        groups["Device"][r.device_type] += 1
        groups["Daily trend (UTC)"][r.first_seen.date().isoformat()] += 1
        try:
            local = r.first_seen.astimezone(ZoneInfo(r.details.get("timezone") or ""))
        except (ZoneInfoNotFoundError, ValueError):
            continue
        timed += 1
        groups["Local hour"][local.strftime("%H:00")] += 1
    return dict(
        total=total,
        unit="located likely human sessions"
        if human
        else "located visits"
        if by_visit
        else "located IPs",
        timed=timed,
        groups={
            k: (sorted(v.items()) if k in ("Daily trend (UTC)", "Local hour") else v.most_common(25))
            for k, v in groups.items()
        },
    )


def export(rows, cfg, fmt):
    fields = (
        "ip",
        "status",
        "city",
        "region",
        "country",
        "accuracy_radius",
        "confidence",
        "reason",
        "visit_count",
        "first_seen",
        "last_seen",
        "device_type",
        "timezone",
        "asn",
        "organisation",
    )
    return spreadsheet(fields, (display(row, cfg) for row in rows), fmt)


def spreadsheet(fields, rows, fmt):
    if fmt == "csv":
        stream = StringIO(newline="")
        append = csv.writer(stream, quoting=csv.QUOTE_ALL).writerow
    else:
        book = Workbook(write_only=True)
        append = book.create_sheet("Geo Locator").append
    append(fields)
    for data in rows:
        values = []
        for field in fields:
            value = data.get(field, data.get("details", {}).get(field))
            text = "" if value is None else str(value)
            if text.lstrip().startswith(("=", "+", "-", "@")) or text.startswith(("\t", "\r", "\n")):
                text = "'" + text
            values.append(text)
        append(values)
    if fmt == "csv":
        return stream.getvalue().encode("utf-8-sig")
    output = BytesIO()
    book.save(output)
    return output.getvalue()
