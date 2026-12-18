from dataclasses import replace
from io import BytesIO
from ipaddress import ip_address
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from openpyxl import Workbook

from app.modules.geo_locator.addresses import check, masked
from app.modules.geo_locator.clean import Row, clean, pasted
from app.modules.geo_locator.config import GeoSettings
from app.modules.geo_locator.engine import Engine, confidence, configured_engine
from app.modules.geo_locator.files import (
    MappingRequired,
    MappingRequiredSheets,
    parse_file,
)
from app.modules.geo_locator.providers import (
    DBIP,
    Answer,
    GeoLite,
    IPinfoLite,
    MlGeoProvider,
    Overrides,
    Unavailable,
)

IP = ip_address("8.8.8.8")
CITY = Answer("IN", "Maharashtra", "Pune", 18.5, 73.85, 50, "Asia/Kolkata", "411001")


@pytest.fixture
def cfg(monkeypatch):
    import os

    for name in list(os.environ):
        if name.startswith("GEO_"):
            monkeypatch.delenv(name)
    return GeoSettings(_env_file=None)


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "1.1",
        "1.2.3.999",
        "12345",
        "1.01.2.3",
        "example.org",
        "https://1.1.1.1",
        "8.8.8.8:80",
        "[2606::1]:443",
        "8.8.8.0/24",
        "2606::1%eth0",
        "::::",
    ],
)
def test_invalid(raw):
    assert check(raw).status == "invalid"


@pytest.mark.parametrize(
    "raw",
    [
        "127.0.0.1",
        "0.0.0.0",
        "192.168.1.1",
        "10.1.1.1",
        "172.16.0.1",
        "169.254.2.3",
        "100.64.0.1",
        "224.0.0.1",
        "192.0.2.1",
        "198.51.100.1",
        "203.0.113.1",
        "::",
        "::1",
        "fe80::1",
        "ff02::1",
        "fc00::1",
        "::ffff:10.1.1.1",
        "2001:db8::1",
        "3fff::1",
        "64:ff9b:1::1",
        "2002::1",
        "255.255.255.255",
    ],
)
def test_nonpublic(raw):
    assert check(raw).status == "private"


def test_paste_and_canonicalization(cfg):
    rows = pasted(
        " 8.8.8.8,::ffff:8.8.8.8;\t2606:4700:4700::1111\r\n2606:4700:4700:0:0:0:0:1111  bad 10.0.0.1",
        cfg,
    )
    batch = clean(rows, cfg, log=False)
    assert [masked(x) for x in batch.addresses] == ["8.8.8.0/24", "2606:4700:4700::/48"]
    assert [x.duplicate_of for x in batch.outcomes] == [None, 1, None, 1, None, None]
    assert not batch.visits and len(batch.outcomes) == 6
    assert "8.8.8.8" not in repr(batch)


@pytest.mark.parametrize("text", [" ", "1 2 3"])
def test_paste_limits(cfg, text):
    with pytest.raises(ValueError):
        pasted(text, cfg.model_copy(update={"max_pasted": 2}))


def workbook(rows, extra=False):
    book = Workbook()
    for row in rows:
        book.active.append(row)
    if extra:
        book.create_sheet("Other").append(["1.1.1.1"])
    stream = BytesIO()
    book.save(stream)
    return stream.getvalue()


@pytest.mark.parametrize(
    "name,data",
    [
        ("plain.TXT", b"8.8.8.8 1.1.1.1\nbad-ip"),
        ("plain.csv", b"\xef\xbb\xbf8.8.8.8,1.1.1.1\nbad-ip"),
        ("plain.xlsx", workbook([["IPADDRESS"], ["8.8.8.8"], ["1.1.1.1"], ["bad-ip"]])),
    ],
)
def test_plain_files(cfg, name, data):
    upload = parse_file(name, data, cfg)
    assert not upload.log
    assert [r.values["ipAddress"] for r in upload.rows] == ["8.8.8.8", "1.1.1.1", "bad-ip"]


def test_mapping(cfg):
    data = b"network;url;agent\n8.8.8.8;/pricing;Windows"
    with pytest.raises(MappingRequired) as exc:
        parse_file("x.txt", data, cfg)
    assert exc.value.headers == ["network", "url", "agent"]
    file = parse_file("x.txt", data, cfg, mapping={"ipAddress": "network", "userAgent": "agent"})
    assert file.log and file.rows[0].values["request"] == "/pricing"


def test_sheet_choice(cfg):
    data = workbook([["8.8.8.8"]], extra=True)
    with pytest.raises(MappingRequiredSheets):
        parse_file("x.xlsx", data, cfg)
    assert parse_file("x.xlsx", data, cfg, sheet="Other").rows[0].values["ipAddress"] == "1.1.1.1"


@pytest.mark.parametrize(
    "name,data",
    [
        ("x.exe", b"hello"),
        ("x.xlsx", b"bad"),
        ("x.csv", b"\0data"),
        ("x.txt", b"\xff"),
        ("x.csv", b"ip,ip\n1,2"),
        ("x.xlsx", workbook([["=2+1"]])),
        ("x.csv", workbook([["8.8.8.8"]])),
        ("x.csv", b'"unclosed'),
        ("x.txt", b""),
    ],
)
def test_unsafe_or_malformed(cfg, name, data):
    with pytest.raises(ValueError):
        parse_file(name, data, cfg)


@pytest.mark.parametrize(
    "limit", ["max_bytes", "max_expanded_bytes", "max_rows", "max_columns", "max_cell"]
)
def test_limits(cfg, limit):
    data = workbook([["ipAddress", "status"], ["8.8.8.8", 200], ["1.1.1.1", 200]])
    with pytest.raises(ValueError):
        parse_file("x.xlsx", data, cfg.model_copy(update={limit: 1}))


def test_visitor_log(cfg):
    upload = parse_file(
        "traffic.csv",
        b"""STATUS,IpAddress,HOST,REQUEST,userAgent,countryCode,sizeBytes,durationMs,timestamp
200,8.8.8.8,x,GET /b?token=secret HTTP/1.1,iPhone,in,25,2,2026-01-01T00:30:00Z
200,8.8.8.8,x,/a#details,iPhone,IN,25,2,2026-01-01T00:00:00Z
200,8.8.8.8,x,/c,iPhone,IN,25,2,2026-01-01T01:00:01Z
200,8.8.8.8,x,/c,Windows,IN,25,2,2026-01-01T01:00:02Z
404,8.8.8.8,x,/a
200,8.8.8.8,x,/logo.SVG?v=2
200,8.8.8.8,x,/,Googlebot
200,8.8.8.8,x,/,Windows,IN,0
200,8.8.8.8,x,/,Windows,IN,2,1,bad
""",
        cfg,
    )
    batch = clean(upload.rows, cfg, log=upload.log)
    assert [o.reason for o in batch.outcomes] == ["accepted"] * 4 + [
        "http_status",
        "asset",
        "bot",
        "small_response",
        "accepted",
    ]
    assert batch.outcomes[-1].warnings == ["invalid_timestamp"]
    assert batch.addresses == {IP: {"IN"}}
    assert [v.device for v in batch.visits[IP]] == ["mobile", "mobile", "desktop"]
    assert batch.visits[IP][0].pages == ["/a", "/b"]
    assert len(batch.pages[IP]) == 5
    cfg.visit_minutes = 29
    assert len(clean(upload.rows, cfg, log=True).visits[IP]) == 4


def test_configurable_bot(cfg):
    cfg.bot_patterns = ("audit",)
    batch = clean([Row(2, {"ipAddress": str(IP), "userAgent": "Audit"})], cfg, log=True)
    assert batch.outcomes[0].bot and not batch.addresses


@pytest.mark.parametrize(
    "changes,other,codes,expected",
    [
        ({}, {}, {"IN"}, "high"),
        ({}, {}, set(), "medium"),
        ({}, {}, {"US"}, "low"),
        ({}, {}, {"IN", "FR"}, "low"),
        ({"accuracy_radius": 51}, {}, {"IN"}, "medium"),
        ({"accuracy_radius": 150}, {}, {"IN"}, "medium"),
        ({"accuracy_radius": 151}, {}, {"IN"}, "low"),
        ({"accuracy_radius": None}, {}, {"IN"}, "low"),
        ({}, {"region": "Delhi"}, {"IN"}, "low"),
        ({}, {"city": "Mumbai"}, {"IN"}, "medium"),
        ({}, {"country": "US"}, {"IN"}, "low"),
        ({}, {"city": None}, {"IN"}, "low"),
    ],
)
def test_confidence(cfg, changes, other, codes, expected):
    assert confidence(replace(CITY, **changes), replace(CITY, **other), codes, cfg)[0] == expected


@pytest.mark.parametrize(
    "address,broad,narrow",
    [
        ("8.8.8.8", "8.8.0.0/16", "8.8.8.0/24"),
        ("2606:4700:4700::1111", "2606:4700::/32", "2606:4700:4700::/48"),
    ],
)
def test_override(cfg, address, broad, narrow):
    other = replace(CITY, city="Mumbai")
    overrides = Overrides([(narrow, CITY), (broad, other)])
    provider = Mock()
    provider.lookup.return_value = other
    result = Engine(cfg, provider, provider, overrides).lookup(ip_address(address), set())
    assert result.location == CITY and result.confidence == "verified"
    assert result.sources["geolite"] == other


def test_dedup_and_prefix_collision(cfg):
    primary, secondary = Mock(), Mock()
    primary.lookup.return_value = CITY
    secondary.lookup.return_value = replace(CITY, city="Mumbai")
    batch = clean(pasted("8.8.8.8 8.8.8.9 8.8.8.8 127.0.0.1", cfg), cfg, log=False)
    results = Engine(cfg, primary, secondary).analyze(batch)
    assert len(results) == primary.lookup.call_count == secondary.lookup.call_count == 2
    assert results[IP].sources["dbip"].city == "Mumbai"


def test_missing_and_corrupt(cfg, tmp_path):
    cfg.geolite_path = tmp_path / "absent.mmdb"
    cfg.dbip_path = tmp_path / "bad.mmdb"
    cfg.dbip_path.write_bytes(b"not a real database")
    with configured_engine(cfg) as engine:
        with pytest.raises(Unavailable, match="GEO_GEOLITE_PATH.*GEO_DBIP_PATH"):
            engine.lookup(IP, set())
    fallback = Mock(stale=False)
    fallback.lookup.return_value = CITY
    result = Engine(cfg, GeoLite(cfg), fallback).lookup(IP, {"IN"})
    assert result.confidence == "low" and "geolite" in result.warnings


def test_missing_city_and_no_match(cfg):
    provider = Mock(stale=False)
    provider.lookup.return_value = replace(CITY, city=None)
    engine = Engine(cfg, provider, provider)
    result = engine.lookup(IP, set())
    assert result.precision == "region" and result.location.lat is None
    provider.lookup.return_value = None
    assert engine.lookup(IP, set()).status == "not_found"
    assert MlGeoProvider().lookup(IP) is None


def test_reader_adapters(cfg, tmp_path, monkeypatch):
    cfg.geolite_path = cfg.dbip_path = tmp_path / "fixture.mmdb"
    cfg.geolite_path.touch()
    for adapter in (GeoLite, DBIP):
        reader = Mock()
        reader.metadata.return_value = SimpleNamespace(build_epoch=1, database_type="Fixture-City")
        from geoip2.models import City

        reader.get.return_value = {
            "country": {"iso_code": "IN"},
            "city": {"names": {"en": "Pune"}},
            "subdivisions": [{"names": {"en": "Maharashtra"}}],
            "postal": {"code": "411001"},
            "location": {
                "latitude": 18.5,
                "longitude": 73.85,
                "accuracy_radius": 50,
                "time_zone": "Asia/Kolkata",
            },
        }
        reader.city.return_value = City(["en"], **reader.get.return_value)
        monkeypatch.setattr(adapter, "open_reader", Mock(return_value=reader))
        db = adapter(cfg)
        assert db.lookup(IP) == CITY and db.stale
        db.close()
        reader.close.assert_called_once()


def test_ipinfo_opt_in(cfg, monkeypatch):
    from pydantic import SecretStr

    connect = Mock()
    monkeypatch.setattr("app.modules.geo_locator.providers.HTTPSConnection", connect)
    assert IPinfoLite(cfg).lookup(IP) is None
    cfg.ipinfo_enabled = True
    cfg.ipinfo_token = SecretStr("test")
    info = IPinfoLite(cfg)
    assert info.lookup(ip_address("10.0.0.1")) is None
    connect.assert_not_called()
    response = connect.return_value.getresponse.return_value
    response.status = 200
    response.read.return_value = b'{"asn":"AS1","as_name":"Example","city":"Fake","country_code":"US"}'
    provider = Mock(stale=False)
    provider.lookup.return_value = CITY
    result = Engine(cfg, provider, provider, enrichment=info).lookup(IP, {"IN"})
    assert result.location == replace(CITY, asn="AS1", organisation="Example")
    response.status = 403
    with pytest.raises(Unavailable, match="unavailable"):
        info.lookup(IP)


def test_mixed_failure_preserves_success(cfg):
    batch = clean(pasted("8.8.8.8 1.1.1.1", cfg), cfg, log=False)
    provider = Mock(stale=False)
    provider.lookup.side_effect = [CITY, Unavailable("temporary error")]
    results = Engine(cfg, provider, Overrides()).analyze(batch)
    assert results[IP].location == CITY
    assert isinstance(results[ip_address("1.1.1.1")], Unavailable)


def test_first_invalid_row_preserved(cfg):
    file = parse_file("plain.txt", b"invalid\n10.0.0.1\n8.8.8.8", cfg)
    rows = clean(file.rows, cfg, log=False).outcomes
    assert [r.ip_status for r in rows] == ["invalid", "private", "ok"]


def test_log_without_optional_columns(cfg):
    file = parse_file("visits.csv", b"ipAddress,countryCode\n8.8.8.8,in", cfg)
    batch = clean(file.rows, cfg, log=True)
    assert not batch.visits and batch.addresses[IP] == {"IN"}
    assert "missing_status" in batch.outcomes[0].warnings


def test_confidence_threshold_configuration(cfg):
    cfg.high_km = 49
    assert confidence(CITY, CITY, {"IN"}, cfg)[0] == "medium"
    with pytest.raises(ValueError):
        GeoSettings(_env_file=None, high_km=100, medium_km=99)


def test_no_override_ambiguity():
    with pytest.raises(ValueError):
        Overrides([("8.8.8.8/24", CITY)])
    with pytest.raises(ValueError):
        Overrides([("8.8.8.0/24", CITY)] * 2)
