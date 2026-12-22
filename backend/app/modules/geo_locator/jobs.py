"""Run scoped lookups off the event loop. Raw inputs live only in the task."""

import logging
import re
from collections import Counter
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import timedelta
from threading import BoundedSemaphore, Event, Thread
from time import monotonic
from uuid import uuid4

from sqlalchemy import inspect, select, update

from app.db.revision13.base import utc_now
from app.db.revision13.models import geo_overrides, geo_traffic
from app.db.revision13.models import geo_results as results
from app.db.revision13.models import geo_runs as runs
from app.db.revision13.models import geo_visits as visits
from app.db.session import session_scope

from . import traffic, crawlers
from .config import GeoSettings
from .addresses import masked
from .clean import clean
from .engine import configured_engine
from .providers import Answer, Unavailable

slots = BoundedSemaphore(2)
queue_capacity = BoundedSemaphore(6)
ACTIVE = ("queued", "running")


def purge(db):
    db.execute(
        update(results).where(results.c.expires_at <= utc_now()).values(raw_ip=None, expires_at=None)
    )
    db.execute(
        update(runs)
        .where(runs.c.status.in_(ACTIVE), runs.c.updated_at < utc_now() - timedelta(minutes=30))
        .values(status="failed", error="Processing interrupted. Resubmit the original input.")
    )
    db.commit()


@asynccontextmanager
async def maintenance():
    stop = Event()

    def refresh_feeds():
        cfg = GeoSettings()
        while cfg.traffic_enabled and cfg.crawler_feeds and not stop.is_set():
            try:
                complete = crawlers.refresh()
            except Exception:
                logging.getLogger(__name__).warning("Crawler feed refresh failed. Using cached evidence.")
                complete = False
            stop.wait(86400 if complete else 3600)

    def monitor():
        while not stop.wait(300):
            try:
                with session_scope() as db:
                    if inspect(db.connection()).has_table(runs.name):
                        purge(db)
            except Exception:
                logging.getLogger(__name__).warning(
                    "Geo retention cleanup failed. Retrying in five minutes."
                )

    thread = Thread(target=monitor, daemon=True, name="geo-retention")
    thread.start()
    Thread(target=refresh_feeds, daemon=True, name="geo-crawlers").start()
    try:
        yield
    finally:
        stop.set()


def queued(*args):
    try:
        execute(*args)
    finally:
        queue_capacity.release()


def safe_path(path):
    # Avoid storing visitor identifiers in route parameters.
    return re.sub(r"(?<=/)(?:[^/]*[@:%][^/]*|\d+|[\da-fA-F.-]{7,}|[^/]{48,})(?=/|$)", ":id", path)[:512]


def record(run_id, addr, outcome, batch, cfg):
    events = batch.visits.get(addr, [])
    devices = Counter(v.device for v in events)
    failed = isinstance(outcome, Unavailable)
    loc = Answer() if failed or not outcome.location else outcome.location
    raw = cfg.keep_raw
    details = asdict(loc)
    details.update(
        warnings={} if failed else outcome.warnings,
        countries=sorted(batch.addresses[addr]),
        precision="unknown" if failed else outcome.precision,
    )
    row = dict(
        id=uuid4(),
        run_id=run_id,
        ip_prefix=masked(addr),
        raw_ip=str(addr) if raw else None,
        expires_at=utc_now() + timedelta(days=cfg.retention_days) if raw else None,
        city=loc.city,
        region=loc.region,
        country=loc.country,
        lat=loc.lat,
        lon=loc.lon,
        accuracy_radius=loc.accuracy_radius,
        details=details,
        status="unavailable" if failed else outcome.status,
        confidence="unknown" if failed else outcome.confidence,
        reason=str(outcome) if failed else outcome.reason,
        sources_json={} if failed else {k: asdict(v) if v else None for k, v in outcome.sources.items()},
        visit_count=len(events),
        first_seen=events[0].first if events else None,
        last_seen=max((v.last for v in events), default=None),
        page_paths_json=dict(Counter(map(safe_path, batch.pages.get(addr, [])))),
        device_type=devices.most_common(1)[0][0] if devices else None,
    )
    return row, [
        dict(
            result_id=row["id"],
            first_seen=v.first,
            last_seen=v.last,
            device_type=v.device,
            pages=list(map(safe_path, v.pages)),
        )
        for v in events
    ]


def execute(key, owner, rows, log, cfg):
    target = (runs.c.id == key) & (runs.c.owner == owner) & runs.c.status.in_(ACTIVE)
    with slots, session_scope() as db:

        from app.api.v1.deps import worker_allowed

        source = db.scalar(select(runs.c.source_type).where(target))
        operation = "run.lookup" if source in ("single", "list") else "run.upload"

        def authorize():
            if not worker_allowed(db, owner, "geo", "read", "manage", operation):
                raise PermissionError("Geo access changed")

        def checkpoint(**values):
            if values.get("status") != "failed":
                authorize()
            changed = db.execute(update(runs).where(target).values(**values)).rowcount
            db.commit()
            return changed

        try:
            if not checkpoint(status="running", progress=1):
                return
            rules = [
                (r.ip_prefix, Answer(r.country, r.region, r.city, r.lat, r.lon))
                for r in db.execute(select(geo_overrides).where(geo_overrides.c.owner == owner))
            ]
            db.commit()
            batch = clean(rows, cfg, log=log)
            issues = [
                asdict(o)
                for o in batch.outcomes
                if o.reason != "accepted" or o.duplicate_of is not None or o.warnings
            ]
            counts = dict(
                total=len(rows),
                unique=len(batch.addresses),
                duplicates=sum(o.duplicate_of is not None for o in batch.outcomes),
                private=sum(o.ip_status == "private" for o in batch.outcomes),
                invalid=sum(o.ip_status == "invalid" for o in batch.outcomes),
                bots=sum(o.reason == "bot" for o in batch.outcomes),
                outcomes=dict(Counter(o.reason for o in batch.outcomes)),
            )
            items, events, providers = [], [], {}
            with configured_engine(cfg, rules) as engine:
                for name, p in engine.providers.items():
                    if hasattr(p, "reader"):
                        providers[name] = dict(
                            build=p.build_date.isoformat() if p.build_date else None,
                            stale=p.stale,
                            warning=p.setup if p.reader is None else None,
                        )
                tick = monotonic()
                for i, (addr, codes) in enumerate(batch.addresses.items()):
                    if i % 500 == 0 or monotonic() - tick > 2:
                        if not checkpoint(progress=5 + i * 85 // len(batch.addresses)):
                            return
                        tick = monotonic()
                    try:
                        answer = engine.lookup(addr, codes)
                    except Unavailable as error:
                        answer = Unavailable(str(error))
                    row, grouped = record(key, addr, answer, batch, cfg)
                    items.append(row)
                    events.extend(grouped)
            counts.update(
                visits=len(events),
                pages=sum(map(len, batch.pages.values())),
                countries=len({r["country"] for r in items if r["country"]}),
                low=sum(r["confidence"] == "low" for r in items),
            )
            for status in ("ok", "not_found", "unavailable"):
                counts[status] = sum(r["status"] == status for r in items)
            extra = []
            if log and cfg.traffic_enabled and inspect(db.connection()).has_table(geo_traffic.name):
                if not checkpoint(progress=88):
                    return
                links = {addr: item["id"] for addr, item in zip(batch.addresses, items, strict=True)}
                evidence, counts["traffic"], classes = traffic.analyze(
                    key, rows, batch, cfg, links, safe_path
                )
                for item in items:
                    item["details"]["traffic_types"] = classes.get(item["id"], [])
                extra = [(geo_traffic, evidence)]
            failed = counts["unavailable"]
            state = "complete" if not failed else "failed" if failed == len(items) else "partial"
            message = next((r["reason"] for r in items if r["status"] == "unavailable"), None)
            if not checkpoint(progress=95):
                return
            authorize()
            # Publish the rows and terminal state atomically. Cancellation wins before this lock.
            if not db.execute(
                update(runs)
                .where(target)
                .values(
                    status=state,
                    counts=counts,
                    issues=issues,
                    providers=providers,
                    progress=100,
                    error=message,
                )
            ).rowcount:
                db.rollback()
                return
            for table, data in ((results, items), (visits, events), *extra):
                for start in range(0, len(data), 500):
                    db.execute(table.insert(), data[start : start + 500])
            authorize()
            db.commit()
        except Exception:
            db.rollback()
            checkpoint(
                status="failed", error="Processing failed. Check input and provider configuration."
            )


if __name__ == "__main__":
    with session_scope() as session:
        purge(session)
