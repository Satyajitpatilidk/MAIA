from datetime import UTC, datetime, timedelta
from ipaddress import ip_address
from uuid import uuid4

import pytest
from app.modules.geo_locator import crawlers, traffic
from app.modules.geo_locator.clean import GeoSettings, Row, clean
from app.modules.geo_locator.jobs import safe_path


def event(seconds=0, path="/", agent="Mozilla/5.0 Chrome/130", host="example.com", status="200"):
    stamp = datetime(2026, 1, 1, tzinfo=UTC) + timedelta(seconds=seconds)
    return {
        "host": host,
        "request": path,
        "userAgent": agent,
        "status": status,
        "ipAddress": "8.8.8.8",
        "timestamp": stamp.isoformat(),
    }


def analyze(events):
    cfg = GeoSettings(crawler_feeds=False)
    rows = [Row(i, v) for i, v in enumerate(events)]
    return traffic.analyze(uuid4(), rows, clean(rows, cfg, log=True), cfg, {}, safe_path)[:2]


def test_independent_measurements():
    data, stats = analyze(
        [
            event(agent="GPTBot/1.0", status="429"),
            event(agent="ClaudeBot", path="/logo.png"),
            event(agent="ChatGPT-User"),
        ]
    )
    assert stats["indicators"] == 2 and stats["limited_indicators"] == 1
    assert [r["outcome"] for r in data[:3]] == ["http_status", "asset", "accepted"]
    assert [r["kind"] for r in data[:3]] == ["ai", "ai", "assistant"]
    assert stats["mixed_ips"] == 1
    assert all(r["verification"] == "unverified" for r in data)


def test_session_boundaries_and_redaction():
    data, stats = analyze(
        [
            event(),
            event(1800, "/posts/98765?token=secret"),
            event(3601),
            event(host="other.net"),
            event(agent=""),
            dict(event(), timestamp="invalid"),
            event(host=""),
        ]
    )
    assert stats["sessions"] == 3 and stats["ungrouped"] == 3
    assert all(token not in str(data) for token in ("secret", "98765", "8.8.8.8", "Mozilla"))
    assert data[1]["details"]["path"] == "/posts/:id"
    assert all(r["kind"] == "unknown" for r in data)


@pytest.mark.parametrize(
    "events,expected",
    [
        ([event(19, "/contact"), event(0), event(7, "/about")], "human"),
        ([event(0, "/"), event(0, "/a"), event(0, "/b")], "unknown"),
        ([event(i * 2, f"/abc{i}") for i in range(14)], "suspected"),
        ([event(i // 5, status="429") for i in range(40)], "suspected"),
        ([event(status="429")], "unknown"),
        ([event(agent="facebookexternalhit/1.1")], "service"),
        ([event(agent="Claude-User")], "assistant"),
        ([event(agent="Googlebot/2.1 GPTBot/1.0")], "suspected"),
        ([event(agent="Chrome/130 HeadlessChrome/130")], "suspected"),
        ([event(agent="bingbot/2.0")], "search"),
    ],
)
def test_classifications(events, expected):
    data, stats = analyze(events)
    assert stats["sessions"] == 1
    assert {r["kind"] for r in data} == {expected}


def test_feed_checks():
    now = datetime.now(UTC)
    feeds = {
        "GPTBot": crawlers.parse(
            {"prefixes": [{"ipv4Prefix": "8.8.8.0/24"}, {"ipv6Prefix": "2606:4700::/32"}]}, now
        )
    }

    def check(ip, stamp=now, when=now):
        return crawlers.identify("GPTBot/1.0", True, ip_address(ip), feeds, when, stamp)[2]

    assert check("8.8.8.8") == "matched"
    assert check("2606:4700::1") == "matched"
    assert check("8.8.8.8", now - timedelta(days=10)) == "current"
    assert check("1.1.1.1") == "unverified"
    assert check("8.8.8.8", when=now + timedelta(days=3)) == "unverified"
    with pytest.raises(ValueError):
        crawlers.parse({"prefixes": [{"ipv4Prefix": "0.0.0.0/0"}]}, now)


def test_offline_refresh_preserves_last_good_snapshot(monkeypatch):
    good = crawlers.parse({"prefixes": [{"ipv4Prefix": "8.8.8.0/24"}]}, datetime.now(UTC))
    monkeypatch.setattr(crawlers, "cache", {"GPTBot": good})
    monkeypatch.setattr(crawlers, "fetch", lambda name: None)
    assert not crawlers.refresh()
    assert crawlers.cache["GPTBot"] == good
