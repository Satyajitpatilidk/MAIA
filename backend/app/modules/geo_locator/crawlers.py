"""Public prefix lists only. An uploaded address never leaves this matcher."""

import json
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from ipaddress import ip_network

import httpx

FEEDS = {
    "GPTBot": "https://openai.com/gptbot.json",
    "OAI-SearchBot": "https://openai.com/searchbot.json",
    "ChatGPT-User": "https://openai.com/chatgpt-user.json",
    "Anthropic": "https://claude.com/crawling/bots.json",
    "Googlebot": "https://developers.google.com/static/crawling/ipranges/common-crawlers.json",
    "bingbot": "https://www.bing.com/toolbox/bingbot.json",
}
GROUPS = {
    "search": (
        "Googlebot",
        "bingbot",
        "PetalBot",
        "Baiduspider",
        "YandexBot",
        "Applebot",
        "DuckDuckBot",
    ),
    "ai": (
        "GPTBot",
        "OAI-SearchBot",
        "ClaudeBot",
        "Claude-SearchBot",
        "Bytespider",
        "PerplexityBot",
        "CCBot",
    ),
    "assistant": ("ChatGPT-User", "Claude-User", "Perplexity-User"),
    "service": (
        "facebookexternalhit",
        "GoogleOther",
        "PlayStore-Google",
        "ChromeStats-DomainHealth",
        "AhrefsBot",
        "SemrushBot",
        "UptimeRobot",
        "Slackbot",
        "LinkedInBot",
        "TelegramBot",
        "Twitterbot",
        "presignscan",
        "AdsBot-Google",
    ),
}
NAMES = {name.lower(): (kind, name) for kind, names in GROUPS.items() for name in names}
PRODUCT = re.compile(r"(?<![\w./-])(" + "|".join(map(re.escape, NAMES)) + r")(?![\w-])", re.IGNORECASE)
TOOLS = re.compile(
    r"\b(python-requests|curl|Go-http-client|wget|HeadlessChrome|Playwright|Selenium)\b", re.IGNORECASE
)
BROWSERS = (
    ("Edg/", "Edge"),
    ("OPR/", "Opera"),
    ("Firefox/", "Firefox"),
    ("FxiOS/", "Firefox"),
    ("Chrome/", "Chrome"),
    ("CriOS/", "Chrome"),
    ("Safari/", "Safari"),
)


@dataclass(frozen=True)
class Snapshot:
    fetched: datetime
    version: str
    prefixes: dict

    def matches(self, addr):
        value = int(addr)
        return any(
            (value >> shift) in networks
            for shift, networks in self.prefixes.get(addr.version, {}).items()
        )


def parse(data, now):
    entries = data["prefixes"]
    if not isinstance(entries, list) or not 0 < len(entries) <= 20000:
        raise ValueError("Invalid prefix count")
    groups = {}
    for entry in entries:
        net = ip_network(entry.get("ipv4Prefix") or entry.get("ipv6Prefix"))
        if net.prefixlen < (8 if net.version == 4 else 16) or not net.is_global:
            raise ValueError("Invalid provider prefix")
        shift = net.max_prefixlen - net.prefixlen
        groups.setdefault(net.version, {}).setdefault(shift, set()).add(
            int(net.network_address) >> shift
        )
    return Snapshot(now, str(data.get("creationTime", ""))[:40], groups)


def fetch(name):
    try:
        with httpx.stream(
            "GET", FEEDS[name], timeout=6, follow_redirects=True, headers={"Accept-Encoding": "identity"}
        ) as response:
            response.raise_for_status()
            if response.url.scheme != "https":
                return
            body = bytearray()
            for chunk in response.iter_bytes(chunk_size=65536):
                body.extend(chunk)
                if len(body) > 2_000_000:
                    return
            return parse(json.loads(body), datetime.now(UTC))
    except (httpx.HTTPError, ValueError, KeyError, AttributeError, TypeError):
        return None


cache = {}


def refresh():
    complete = True
    with ThreadPoolExecutor(max_workers=3) as pool:
        for name, snapshot in zip(FEEDS, pool.map(fetch, FEEDS)):
            if snapshot:
                cache[name] = snapshot
            else:
                complete = False
    return complete


def identify(agent, indicator, addr, feeds, now, stamp):
    products = {m.lower() for m in PRODUCT.findall(agent)}
    if len(products) > 1:
        return "suspected", "Conflicting claims", "unverified", "Multiple client identities"
    if products:
        kind, name = NAMES[products.pop()]
        provider = "Anthropic" if name.startswith("Claude") else name
        snap = feeds.get(provider)
        if not snap or now - snap.fetched > timedelta(hours=48) or addr is None:
            return kind, name, "unverified", "Declared identity only. No fresh matching source available"
        if not snap.matches(addr):
            return kind, name, "unverified", "Declared identity outside the current published ranges"
        # Fresh ranges do not prove ownership at an earlier point in time.
        if stamp is not None and snap.fetched <= stamp <= now:
            return kind, name, "matched", "Provider range matched during the snapshot window"
        return kind, name, "current", "Matches current provider ranges only"
    tool = TOOLS.search(agent)
    if tool or indicator:
        return (
            "suspected",
            tool.group().lower() if tool else "Automation indicator",
            "unverified",
            "Client string suggests automation",
        )
    browser = next((label for token, label in BROWSERS if token in agent), "Unknown")
    return "unknown", browser, "none", "Insufficient evidence"
