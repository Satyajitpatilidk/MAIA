import io
import json
from contextlib import contextmanager
from datetime import timedelta

import pytest
from openpyxl import load_workbook
from sqlalchemy import func, select, update

from app.api.v1 import geo
from app.api.v1.deps import get_current_account
from app.db.revision13.base import utc_now
from app.db.revision13.models import UserAccount, geo_results, geo_visits
from app.modules.geo_locator import jobs
from app.modules.geo_locator.config import GeoSettings
from app.modules.geo_locator.engine import Engine
from app.modules.geo_locator.providers import Answer, Overrides

BASE = "/api/v1/geo"


@pytest.fixture
def context(client, db_session, monkeypatch):
    users = [
        UserAccount(username=name, login_id=name, password_hash="unused", user_role="USER")
        for name in ("alice", "ben")
    ]
    db_session.add_all(users)
    db_session.commit()
    client.app.dependency_overrides[get_current_account] = lambda: users[0]
    cfg = GeoSettings(_env_file=None, keep_raw=False, ipinfo_enabled=False)
    monkeypatch.setattr(geo, "settings", lambda: cfg)

    @contextmanager
    def fake(cfg, rules):
        provider = Overrides([("8.8.8.0/24", Answer("IN", "MH", "Pune", 18, 73, 12, "Asia/Kolkata"))])
        yield Engine(cfg, provider, provider, Overrides(rules))

    monkeypatch.setattr(jobs, "configured_engine", fake)
    try:
        yield client, users, cfg
    finally:
        client.app.dependency_overrides.pop(get_current_account)


def test_auth(client):
    assert client.get(BASE + "/runs").status_code == 401


def test_lookup(context):
    c, users, cfg = context
    assert (
        c.post(BASE + "/lookup", json={"ips": ["8.8.8.8"], "owner": str(users[1].id)}).status_code == 422
    )
    assert (
        c.post(BASE + "/lookup", json={"ips": ["8.8.8.8"], "company_id": str(users[1].id)}).status_code
        == 404
    )
    run = c.post(
        BASE + "/lookup", json={"ips": ["8.8.8.8", "bad", "10.0.0.1", "1.1.1.1", "8.8.8.8"]}
    ).json()
    path = BASE + "/runs/" + run["id"]
    data = c.get(path).json()
    assert data["counts"]["not_found"] == 1 and data["counts"]["private"] == 1
    assert data["issue_count"] == 3 and "8.8.8.8" not in str(data)
    assert c.get(BASE + "/overrides/impact", params={"prefix": "8.8.0.0/16"}).json() == {"matches": 1}
    assert c.get(BASE + "/runs?day=2001-01-01").json() == []
    assert c.get(path + "?search=pune&sort=city").json()["matched"] == 1
    assert c.get(path + "/audience").json()["unit"] == "located IPs"
    assert c.get(path + "/export?format=csv").content.startswith(b"\xef\xbb\xbf")
    users.reverse()
    assert c.get(BASE + "/runs").json() == []
    for method, suffix in [
        ("get", ""),
        ("get", "/audience"),
        ("get", "/export?format=csv"),
        ("post", "/cancel"),
        ("delete", ""),
    ]:
        assert getattr(c, method)(path + suffix).status_code == 404


def test_upload(context, db_session):
    c, users, cfg = context
    template = c.get(BASE + "/template").content
    assert load_workbook(io.BytesIO(template)).active["A1"].value == "ipAddress"
    content = (
        "ip,status,userAgent,request,timestamp,countryCode,sizeBytes\n"
        "8.8.8.8,200,iPhone,/products?key=secret,2026-12-15T23:00:00Z,IN,32\n"
        "8.8.8.8,200,iPhone,/products,2026-12-15T23:15:00Z,IN,32"
    )
    files = {"file": ("log.csv", content)}
    preview = c.post(
        BASE + "/upload", files=files, data={"options": json.dumps({"preview": True})}
    ).json()
    assert preview["total"] == 2 and preview["log"] and "secret" not in str(preview)
    run = c.post(BASE + "/upload", files=files).json()
    assert run["status"] == "queued"
    path = BASE + "/runs/" + run["id"]
    data = c.get(path).json()
    assert data["counts"]["visits"] == 1 and data["counts"]["pages"] == 2
    assert "secret" not in str(data)
    groups = c.get(path + "/audience?confidence=high").json()["groups"]
    assert groups["Local hour"] == [["04:00", 1]] and groups["Pages"] == [["/products", 1]]
    assert groups["Device"] == [["mobile", 1]]
    book = load_workbook(io.BytesIO(c.get(path + "/export?format=xlsx").content))
    assert book.active["A2"].value == "8.8.8.0/24"
    assert c.delete(path).status_code == 200
    for table in (geo_visits, geo_results):
        assert db_session.scalar(select(func.count()).select_from(table)) == 0


def test_corrections(context):
    c, users, cfg = context
    url = BASE + "/overrides"
    body = dict(ip_prefix="8.8.8.0/24", city="=1+1", country="in")
    assert c.post(url, json=body).is_success
    assert c.post(url, json=body).status_code == 409
    assert c.post(url, json=dict(body, ip_prefix="8.8.8.8/32")).status_code == 422
    key = c.get(url).json()[0]["id"]
    path = BASE + "/runs/" + c.post(BASE + "/lookup", json={"ips": ["8.8.8.8"]}).json()["id"]
    assert c.get(path).json()["results"][0]["confidence"] == "verified"
    assert "'=1+1" in c.get(path + "/export?format=csv").text
    users.reverse()
    assert c.patch(url + "/" + key, json={"city": "Delhi"}).status_code == 404
    assert c.delete(url + "/" + key).status_code == 404
    users.reverse()
    assert c.patch(url + "/" + key, json={"city": "Delhi"}).is_success
    assert c.delete(url + "/" + key).is_success


def test_retention(context, db_session):
    c, users, cfg = context
    cfg.keep_raw = True
    run = c.post(BASE + "/lookup", json={"ips": ["8.8.8.8"]}).json()
    path = BASE + "/runs/" + run["id"]
    assert c.get(path).json()["results"][0]["ip"] == "8.8.8.8"
    db_session.execute(update(geo_results).values(expires_at=utc_now() - timedelta(hours=1)))
    db_session.commit()
    assert c.get(path).json()["results"][0]["ip"] == "8.8.8.0/24"
    jobs.purge(db_session)
    assert db_session.scalar(select(geo_results.c.raw_ip)) is None


def test_background_responsive_and_cancellable(context, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    c, users, cfg = context
    active, release = Event(), Event()
    original = Engine.lookup

    def paused(self, addr, codes):
        active.set()
        assert release.wait(10)
        return original(self, addr, codes)

    monkeypatch.setattr(Engine, "lookup", paused)
    with ThreadPoolExecutor(max_workers=2) as pool:
        future = pool.submit(c.post, BASE + "/upload", files={"file": ("ips.txt", b"8.8.8.8")})
        try:
            assert active.wait(5)
            current = pool.submit(c.get, BASE + "/runs").result(timeout=3).json()[0]
            assert current["status"] == "running"
            path = BASE + "/runs/" + current["id"]
            assert c.post(path + "/cancel").json()["status"] == "cancelled"
        finally:
            release.set()
        assert future.result().is_success
    data = c.get(path).json()
    assert data["status"] == "cancelled" and not data["results"]


def test_expiring_admin_grant(context, db_session):
    from app.db.revision13.models import AdminAccessGrant

    c, users, cfg = context
    run = c.post(BASE + "/lookup", json={"ips": ["8.8.8.8"]}).json()
    path = BASE + "/runs/" + run["id"]
    users[1].user_role = "ADMIN"
    db_session.flush()
    issuer = UserAccount(username="Issuer", login_id="issuer", user_role="SUPER_ADMIN", password_hash="unused")
    db_session.add(issuer)
    db_session.flush()
    grant = AdminAccessGrant(
        grantee_user_id=users[1].id,
        grantee_role="ADMIN",
        target_user_id=users[0].id,
        granted_by_user_id=issuer.id,
        scopes=["geo.read"],
        expires_at=utc_now() + timedelta(hours=1),
    )
    db_session.add(grant)
    db_session.commit()
    users.reverse()
    assert c.get(path).status_code == 200
    assert c.delete(path).status_code == 404
    assert c.get(path + "/export?format=csv").status_code == 404
    grant.expires_at = utc_now() - timedelta(seconds=1)
    db_session.commit()
    assert c.get(path).status_code == 404


def test_setup_guidance(context, monkeypatch):
    from app.modules.geo_locator.engine import configured_engine

    c, users, cfg = context
    cfg.geolite_path = cfg.dbip_path = None
    monkeypatch.setattr(jobs, "configured_engine", configured_engine)
    run = c.post(BASE + "/lookup", json={"ips": ["8.8.8.8"]}).json()
    assert run["status"] == "failed"
    assert "GEO_GEOLITE_PATH" in run["error"] and "GEO_DBIP_PATH" in run["error"]
    assert run["counts"]["not_found"] == 0


def test_886_rows_and_export_scopes(context, db_session):
    import csv
    from uuid import uuid4
    from app.db.revision13.models import geo_runs

    client, users, _ = context
    key = uuid4()
    db_session.execute(
        geo_runs.insert().values(
            id=key,
            owner=users[0].id,
            counts={"unique": 886},
            issues=[{"number": i} for i in range(220)],
            status="complete",
        )
    )
    db_session.execute(
        geo_results.insert(),
        [
            dict(
                run_id=key,
                city=f"Place {i:03}",
                ip_prefix=f"8.{i // 256}.{i % 256}.0/24",
                status="ok",
                confidence="medium" if i % 2 else "low",
                details={},
                visit_count=1,
            )
            for i in range(1, 887)
        ],
    )
    db_session.commit()
    url = BASE + f"/runs/{key}"
    params = dict(sort="city", desc=False, offset=400, limit=50, issue_offset=200, issue_limit=25)
    ninth = client.get(url, params=params).json()
    assert ninth["matched"] == 886 and len(ninth["results"]) == 50
    assert ninth["filter_counts"]["confidence"] == {
        "all": 886,
        "verified": 0,
        "high": 0,
        "medium": 443,
        "low": 443,
        "unknown": 0,
    }
    assert [r["city"] for r in ninth["results"]] == [f"Place {n:03}" for n in range(401, 451)]
    assert ninth["issue_count"] == 220 and len(ninth["issues"]) == 20
    last = client.get(url, params={**params, "offset": 850}).json()
    assert len(last["results"]) == 36 and last["results"][-1]["city"] == "Place 886"
    assert last["filter_counts"] == ninth["filter_counts"]
    for n in (10, 25, 50, 100, 200):
        assert len(client.get(url, params={"limit": n}).json()["results"]) == n
    for bad in ({"limit": 201}, {"limit": 0}, {"offset": -1}, {"issue_limit": 201}):
        assert client.get(url, params=bad).status_code == 422
    filters = dict(
        sort="city", desc=True, search="place 1", confidence="medium", status="ok", offset=20, limit=10
    )
    filtered = client.get(url, params=filters).json()
    assert filtered["matched"] == 50
    assert filtered["filter_counts"]["confidence"]["all"] == 100
    assert filtered["filter_counts"]["confidence"]["low"] == 50
    assert filtered["filter_counts"]["status"]["all"] == 50
    for scope, expected in [("page", 10), ("filtered", 50), ("all", 886)]:
        for fmt in ("xlsx", "csv"):
            download = client.get(url + "/export", params={**filters, "scope": scope, "format": fmt})
            assert download.status_code == 200
            if fmt == "xlsx":
                rows = list(load_workbook(io.BytesIO(download.content), read_only=True).active.values)
            else:
                rows = list(csv.reader(io.StringIO(download.content.decode("utf-8-sig"))))
            assert len(rows) == expected + 1
            if scope == "page":
                assert [r[0] for r in rows[1:]] == [r["ip"] for r in filtered["results"]]
            if scope == "filtered":
                assert [r[2] for r in rows[1:]] == [f"Place {n}" for n in range(199, 100, -2)]
    users.reverse()
    assert client.get(url + "/export?scope=page&format=csv").status_code == 404
    assert client.get(url + "?confidence=medium").status_code == 404


@pytest.mark.parametrize("size", [0, 1, 50, 50_000])
def test_counted_filters_across_run_sizes(context, db_session, size):
    from uuid import uuid4
    from app.db.revision13.models import geo_runs

    client, users, _ = context
    key = uuid4()
    db_session.execute(
        geo_runs.insert().values(id=key, owner=users[0].id, issues=[], counts={"unique": size})
    )
    pairs = [
        ("high", "ok"),
        ("verified", "ok"),
        ("unknown", "not_found"),
        ("unknown", "unavailable"),
        ("medium", "ok"),
    ]
    for start in range(0, size, 1000):
        db_session.execute(
            geo_results.insert(),
            [
                dict(
                    run_id=key,
                    confidence=pairs[i % 5][0],
                    status=pairs[i % 5][1],
                    city="Test" if i % 5 == 0 else None,
                )
                for i in range(start, min(start + 1000, size))
            ],
        )
    db_session.commit()
    url = BASE + f"/runs/{key}"
    initial = client.get(url + "?limit=10").json()
    assert initial["matched"] == size
    levels = initial["filter_counts"]["confidence"]
    assert levels["all"] == size and levels["verified"] == size // 5
    assert levels["high"] == (size + 4) // 5
    assert initial["filter_counts"]["status"]["all"] == size
    other = client.get(url + "?confidence=unknown&status=ok").json()
    assert other["matched"] == 0 and other["results"] == []
    assert other["filter_counts"]["confidence"]["all"] == size - 2 * (size // 5)
    assert other["filter_counts"]["status"] == dict(
        all=2 * (size // 5), ok=0, not_found=size // 5, unavailable=size // 5
    )
    missing = client.get(url + "?search=absent").json()
    assert all(n == 0 for group in missing["filter_counts"].values() for n in group.values())


def test_collection_pages_owner_totals_and_last_page(context, db_session):
    from app.db.revision13.models import geo_runs, geo_overrides

    c, users, _ = context
    for i in range(13):
        owner = users[int(i == 12)].id
        db_session.execute(geo_runs.insert().values(owner=owner, counts={}, issues=[]))
        db_session.execute(geo_overrides.insert().values(owner=owner, ip_prefix=f"8.8.{i}.0/24"))
    db_session.commit()
    for path in ("/runs", "/overrides"):
        url = BASE + path
        first = c.get(url + "?limit=10").json()
        last = c.get(url + "?offset=10&limit=10").json()
        assert first["total"] == last["total"] == 12
        assert len(first["items"]) == 10 and len(last["items"]) == 2
        assert len({r["id"] for r in first["items"] + last["items"]}) == 12
        for item in last["items"]:
            assert c.delete(url + "/" + item["id"]).is_success
        assert c.get(url + "?offset=10&limit=10").json()["offset"] == 0
        assert c.get(url + "?limit=201").status_code == 422
    assert len(c.get(BASE + "/overrides/prefixes").json()) == 10
    users.reverse()
    for path in ("/runs", "/overrides"):
        assert c.get(BASE + path + "?limit=10").json()["total"] == 1
    assert len(c.get(BASE + "/overrides/prefixes").json()) == 1


def test_traffic_api(context, db_session):
    from app.db.revision13.models import geo_traffic

    c, users, cfg = context
    log = """ip,host,request,userAgent,timestamp,status
8.8.8.8,example.com,/,Chrome/120,2026-01-01T01:00:00Z,200
8.8.8.8,example.com,/about,Chrome/120,2026-01-01T01:00:07Z,200
8.8.8.8,example.com,/pricing?auth=secret,Chrome/120,2026-01-01T01:00:26Z,200
8.8.8.8,example.com,/blog,GPTBot,2026-01-01T01:00:00Z,429
8.8.8.8,other.com,/index,Googlebot,2026-01-01T02:00:00Z,200
8.8.8.8,untimed.com,/info,Chrome/120,,200
"""
    files = {"file": ("sample.csv", log)}
    path = BASE + "/runs/" + c.post(BASE + "/upload", files=files).json()["id"]
    data = c.get(path).json()
    assert data["counts"]["traffic"]["sessions"] == 3
    assert data["counts"]["traffic"]["indicators"] == 2
    assert data["counts"]["bots"] == 1
    assert c.get(path + "/audience?human=true").json()["total"] == 1
    url = path + "/traffic"
    report = c.get(url + "?kind=human&host=example.com&limit=1&offset=1").json()
    untimed = c.get(url + "?unit=sessions&host=untimed.com").json()
    assert untimed["total"] == 0 and untimed["counts"]["host"]["untimed.com"] == 0
    assert c.get(url + "?host=untimed.com").json()["total"] == 1
    assert report["total"] == 3 and len(report["items"]) == 1
    assert report["trend"] == [{"date": "2026-01-01", "counts": {"human": 3}, "total": 3}]
    assert report["counts"]["kind"]["ai"] == 1 and report["counts"]["kind"]["search"] == 0
    assert report["counts"]["verification"]["none"] == 3
    assert report["counts"]["host"]["all"] == 3
    assert c.get(url + "?unit=sessions&kind=ai").json()["total"] == 1
    assert c.get(url + "?unit=visitors").status_code == 422
    assert c.get(url + "?limit=201").status_code == 422
    assert c.get(url + "?sort=invalid").status_code == 422
    csv = c.get(url + "/export?format=csv&kind=human&limit=1").text
    assert len(csv.splitlines()) == 4 and "secret" not in csv and "8.8.8.8" not in csv
    sheet = load_workbook(io.BytesIO(c.get(url + "/export?format=xlsx&unit=sessions").content)).active
    assert sheet.max_row == 4
    users.reverse()
    assert c.get(url).status_code == 404
    assert c.get(url + "/export?format=csv").status_code == 404
    users.reverse()
    assert c.delete(path).is_success
    assert db_session.scalar(select(func.count()).select_from(geo_traffic)) == 0
    cfg.traffic_enabled = False
    old = BASE + "/runs/" + c.post(BASE + "/upload", files=files).json()["id"]
    assert c.get(old + "/traffic").status_code == 404
    assert c.get(old + "/audience").is_success
