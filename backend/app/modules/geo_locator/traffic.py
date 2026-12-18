"""Derive request and session evidence before discarding the uploaded log."""

import itertools
import re
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from . import crawlers
from .addresses import check, masked
from .clean import device_type

KINDS = ("human", "search", "ai", "assistant", "service", "suspected", "unknown")
CHECKS = ("matched", "current", "unverified", "none")


def timestamp(raw):
    try:
        value = datetime.fromisoformat(raw)
        if value.tzinfo:
            return value.astimezone(UTC)
    except (ValueError, OverflowError):
        pass


def route(request, redact):
    parts = request.split()
    try:
        path = urlsplit(parts[1] if len(parts) > 1 else parts[0]).path
        if path.startswith("/"):
            return redact(re.sub(r"[\x00-\x1f\x7f]", "", path))
    except (ValueError, IndexError):
        pass


def classify(group):
    first = group[0]
    if first["kind"] != "unknown":
        return first["kind"], first["details"]["reason"]
    pages = [r for r in group if r["outcome"] == "accepted" and r["details"]["path"]]
    paths = {r["details"]["path"] for r in pages}
    navigation = [r for r in group if r["outcome"] != "asset"]
    times = [r["first_seen"] for r in navigation]
    gaps = [(b - a).total_seconds() for a, b in itertools.pairwise(times)]
    repeated = max(Counter(r["details"]["path"] for r in navigation).values(), default=0)
    if len(gaps) >= 9 and len(set(gaps)) == 1 and 0 < gaps[0] <= 60:
        return "suspected", "Ten or more requests at identical short intervals"
    if (
        len(times) >= 20
        and (times[-1] - times[0]).total_seconds() <= 15
        and (repeated >= 10 or sum(r["status"] in ("429", "403", "404") for r in navigation) >= 10)
    ):
        return "suspected", "Rapid burst with repeated paths or multiple error responses"
    if (
        first["client"] != "Unknown"
        and len(paths) >= 3
        and len(set(gaps)) >= 2
        and sum(g >= 3 for g in gaps) >= 2
        and all(g >= 1 for g in gaps)
        and all(r["status"] not in ("429", "403") for r in navigation)
    ):
        return "human", "Browser signature, varied pauses and at least three distinct accepted paths"
    return "unknown", "Insufficient independent browsing signals"


def analyze(key, rows, batch, cfg, links, redact):
    now = datetime.now(UTC)
    feeds = dict(crawlers.cache) if cfg.crawler_feeds else {}
    requests = []
    sessions = []
    grouped = defaultdict(list)
    addresses = set()
    classes = defaultdict(set)
    stamps = []
    for row, outcome in zip(rows, batch.outcomes, strict=True):
        v = row.values
        agent = v.get("userAgent", "").strip()
        host = v.get("host", "").lower().rstrip(".")
        if host in {"-", "all", "constructor", "prototype"} or not re.fullmatch(
            r"[a-z0-9.-]{1,245}(?::\d{1,5})?", host
        ):
            host = "Unknown"
        addr = check(v.get("ipAddress", "")).address if outcome.ip_status == "ok" else None
        if addr:
            addresses.add(addr)
        stamp = timestamp(v.get("timestamp", ""))
        if stamp:
            stamps.append(stamp)
        kind, client, verification, reason = crawlers.identify(
            agent, outcome.bot, addr, feeds, now, stamp
        )
        status = v.get("status", "")
        info = {
            "ip": masked(addr) if addr else None,
            "path": route(v.get("request", ""), redact),
            "indicator": outcome.bot,
            "reason": reason,
            "session": None,
        }
        item = {
            "run_id": key,
            "unit": "requests",
            "ordinal": row.number,
            "result_id": links.get(addr),
            "host": host,
            "kind": kind,
            "verification": verification,
            "client": client,
            "device_type": device_type(agent.lower()),
            "first_seen": stamp,
            "status": status if re.fullmatch("[1-5][0-9]{2}", status) else "Unknown",
            "outcome": outcome.reason,
            "details": info,
        }
        requests.append(item)
        if addr and stamp and agent not in ("", "-") and host != "Unknown" and not row.issue:
            grouped[(host, addr, agent)].append(item)
        elif addr:
            classes[addr].add(kind)

    def finish(group, addr):
        first = group[0]
        kind, reason = classify(group)
        classes[addr].add(kind)
        number = len(sessions) + 1
        for item in group:
            item["details"]["session"] = number
            if item["kind"] == "unknown" and kind != "unknown":
                item["kind"] = kind
                item["details"]["reason"] = "Session evidence. " + reason
        paths = [
            r["details"]["path"] for r in group if r["outcome"] == "accepted" and r["details"]["path"]
        ]
        details = dict(
            first["details"],
            reason=reason,
            requests=len(group),
            pages=list(dict.fromkeys(paths)),
            seconds=int((group[-1]["first_seen"] - first["first_seen"]).total_seconds()),
            limited=sum(r["status"] == "429" for r in group),
        )
        checks = {r["verification"] for r in group}
        sessions.append(
            dict(
                first,
                unit="sessions",
                ordinal=number,
                kind=kind,
                details=details,
                status=None,
                outcome=None,
                verification=first["verification"] if len(checks) == 1 else "current",
            )
        )

    window = timedelta(minutes=cfg.visit_minutes)
    for (_, addr, _), items in grouped.items():
        group = []
        for item in sorted(items, key=lambda r: (r["first_seen"], r["ordinal"])):
            if group and item["first_seen"] - group[-1]["first_seen"] > window:
                finish(group, addr)
                group = []
            group.append(item)
        finish(group, addr)
    summary = {
        "version": 1,
        "requests": len(requests),
        "sessions": len(sessions),
        "ungrouped": sum(r["details"]["session"] is None for r in requests),
        "public_ips": len(addresses),
        "mixed_ips": sum(len(k) > 1 for k in classes.values()),
        "indicators": sum(o.bot for o in batch.outcomes),
        "limited": sum(r["status"] == "429" for r in requests),
        "limited_indicators": sum(r["status"] == "429" and r["details"]["indicator"] for r in requests),
        "first": min(stamps).isoformat() if stamps else None,
        "last": max(stamps).isoformat() if stamps else None,
        "feeds": {
            k: {"url": crawlers.FEEDS[k], "version": v.version, "fetched": v.fetched.isoformat()}
            for k, v in feeds.items()
            if now - v.fetched <= timedelta(hours=48)
        },
    }
    return requests + sessions, summary, {links[a]: sorted(k) for a, k in classes.items() if a in links}
