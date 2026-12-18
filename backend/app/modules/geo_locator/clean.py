"""In-memory only. Persist masked results and derived visit data, never these input objects."""

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from .addresses import Address, check
from .config import GeoSettings


@dataclass
class Row:
    number: int
    values: dict[str, str] = field(repr=False)
    issue: str | None = None


@dataclass
class Outcome:
    number: int
    reason: str
    ip_status: str
    duplicate_of: int | None = None
    bot: bool = False
    warnings: list[str] = field(default_factory=list)


@dataclass
class Visit:
    first: datetime
    last: datetime
    device: str
    pages: list[str] = field(default_factory=list)


@dataclass
class Batch:
    outcomes: list[Outcome] = field(default_factory=list)
    addresses: dict[Address, set[str]] = field(default_factory=dict, repr=False)
    visits: dict[Address, list[Visit]] = field(default_factory=dict, repr=False)
    pages: dict[Address, list[str]] = field(default_factory=dict, repr=False)


def pasted(text: str, cfg: GeoSettings) -> list[Row]:
    if len(text.encode()) > cfg.max_bytes:
        raise ValueError("Input exceeds byte limit")
    rows = []
    for line, part in enumerate(text.splitlines(), 1):
        for match in re.finditer(r"[^,;\s]+", part):
            if len(rows) >= cfg.max_pasted:
                raise ValueError("Too many addresses")
            rows.append(Row(line, {"ipAddress": match.group()}))
    if not rows:
        raise ValueError("Enter an IP address")
    return rows


def device_type(agent: str) -> str:
    if "ipad" in agent or "tablet" in agent or ("android" in agent and "mobile" not in agent):
        return "tablet"
    if "mobile" in agent or "iphone" in agent:
        return "mobile"
    if any(os in agent for os in ("windows", "macintosh", "linux", "cros")):
        return "desktop"
    return "unknown"


def page(values, cfg):
    if "status" in values and values["status"] != "200":
        return None, "http_status"
    path = None
    if "request" in values:
        parts = values["request"].split()
        if len(parts) > 1 and parts[0].upper() not in ("GET", "POST"):
            return None, "non_page_method"
        try:
            path = urlsplit(parts[1] if len(parts) > 1 else parts[0]).path
        except (IndexError, ValueError):
            return None, "invalid_request"
        if not path.startswith("/"):
            return None, "invalid_request"
        if path.lower().endswith(tuple("." + ext.lower() for ext in cfg.asset_extensions)):
            return None, "asset"
    if values.get("sizeBytes"):
        size = values["sizeBytes"]
        if not re.fullmatch(r"[0-9]{1,19}", size):
            return None, "invalid_size"
        if int(size) < cfg.min_page_bytes:
            return None, "small_response"
    return path, None


def clean(rows: list[Row], cfg: GeoSettings, *, log: bool) -> Batch:
    batch = Batch()
    seen = {}
    events = []
    for row in rows:
        v = row.values
        checked = check(v.get("ipAddress", ""))
        addr = checked.address
        agent = v.get("userAgent", "") if log else ""
        bot = bool(agent) and any(p and p.casefold() in agent.casefold() for p in cfg.bot_patterns)
        result = Outcome(
            row.number, row.issue or checked.reason or "accepted", checked.status, seen.get(addr), bot
        )
        batch.outcomes.append(result)
        if addr is not None:
            seen.setdefault(addr, row.number)
        if row.issue or checked.status != "ok":
            continue
        if log:
            path, issue = page(v, cfg)
            if issue or bot:
                result.reason = issue or "bot"
                continue
            if path:
                batch.pages.setdefault(addr, []).append(path)
            for column in ("status", "request", "sizeBytes"):
                if not v.get(column):
                    result.warnings.append("missing_" + column)
            if not agent:
                result.warnings.append("missing_user_agent")
            try:
                raw_time = v.get("timestamp", "")
                if not re.match(r"^\d{4}-\d\d-\d\d[Tt ]\d\d:\d\d", raw_time):
                    raise ValueError
                stamp = datetime.fromisoformat(raw_time)
                if stamp.tzinfo is None:
                    raise ValueError
                stamp = stamp.astimezone(timezone.utc)
            except (ValueError, OverflowError):
                result.warnings.append(
                    "invalid_timestamp" if v.get("timestamp") else "missing_timestamp"
                )
            else:
                # Without an agent there is no reliable grouping key.
                events.append((stamp, addr, agent, path))
        codes = batch.addresses.setdefault(addr, set())
        if log and (code := v.get("countryCode", "")):
            if re.fullmatch("[a-zA-Z]{2}", code):
                codes.add(code.upper())
            else:
                result.warnings.append("invalid_country")
    active = {}
    window = timedelta(minutes=cfg.visit_minutes)
    for stamp, addr, agent, path in sorted(events, key=lambda item: item[0]):
        key = (addr, agent)
        visit = active.get(key)
        if not agent or visit is None or stamp - visit.last > window:
            visit = Visit(stamp, stamp, device_type(agent.casefold()))
            batch.visits.setdefault(addr, []).append(visit)
            active[key] = visit
        visit.last = stamp
        if path:
            visit.pages.append(path)
    return batch
