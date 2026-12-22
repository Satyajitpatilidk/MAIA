"""Owner-private Geo Locator endpoints."""

from collections import Counter
from datetime import date, datetime, time, timezone
from io import BytesIO
from ipaddress import ip_network
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    Form,
    HTTPException,
    Query,
    Response,
    UploadFile,
)
from openpyxl import Workbook
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import delete, func, inspect, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.modules.identity.keyring import runtime_keys
from app.api.v1.deps import CurrentUserAccount, has_feature_permission, require_feature
from app.db.revision13.base import utc_now
from app.db.revision13.models import CompanyContext, geo_predictions, geo_visits, geo_traffic
from app.db.revision13.models import geo_overrides as rules
from app.db.revision13.models import geo_results as results
from app.db.revision13.models import geo_runs as runs
from app.db.session import get_db
from app.modules.geo_locator import jobs, reports, traffic_reports
from app.modules.geo_locator.addresses import check, masked
from app.modules.geo_locator.clean import clean, pasted
from app.modules.geo_locator.config import GeoSettings
from app.modules.geo_locator.files import (
    FIELDS,
    MappingRequired,
    MappingRequiredSheets,
    parse_file,
)
from app.modules.identity.access import authorize_owner_access

DB = Annotated[Session, Depends(get_db)]
Manage = Annotated[object, Depends(require_feature("geo", "manage"))]


def settings():
    return GeoSettings()


def ready(db: DB, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    if not inspect(db.connection()).has_table(runs.name):
        raise HTTPException(503, "Geo Locator needs migration r13_0017. Contact your database operator.")


router = APIRouter(
    prefix="/api/v1/geo",
    tags=["Geo Locator"],
    dependencies=[Depends(require_feature("geo", "read")), Depends(ready)],
)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Lookup(Strict):
    ips: list[str]
    company_id: UUID | None = None
    preview: bool = False


class Options(Strict):
    mapping: dict[str, str] | None = None
    sheet: str | None = None
    header: bool | None = None
    company_id: UUID | None = None
    preview: bool = False


class Rule(Strict):
    ip_prefix: str
    country: str = Field(pattern="^[a-zA-Z]{2}$")
    city: str | None = Field(None, max_length=160)
    region: str | None = Field(None, max_length=160)
    lat: float | None = Field(None, ge=-90, le=90)
    lon: float | None = Field(None, ge=-180, le=180)
    note: str = Field("", max_length=500)


def owned(db, actor, table, key, action="read"):
    row = db.execute(select(table).where(table.c.id == key)).first()
    if not row:
        raise HTTPException(404, "Record not found")
    authorize_owner_access(
        db,
        actor=actor,
        target_owner_id=row.owner,
        scope="geo." + action,
        entity_type=table.name,
        entity_id=key,
    )
    return row


def summary(row):
    return {k: v for k, v in row._mapping.items() if k not in ("issues", "owner")}


@router.get("/settings")
def limits(db: DB):
    cfg = settings()
    return dict(
        traffic=cfg.traffic_enabled and inspect(db.connection()).has_table(geo_traffic.name),
        max_bytes=cfg.max_bytes,
        max_rows=cfg.max_rows,
        max_pasted=cfg.max_pasted,
        keep_raw=cfg.keep_raw,
        retention_days=cfg.retention_days,
        ipinfo=cfg.ipinfo_enabled,
    )


@router.get("/template")
def template():
    book = Workbook()
    book.active.title = "Visitor log"
    book.active.append(list(FIELDS))
    book.active.append(
        ["192.0.2.1", 200, "example.org", "/pricing", "Example", "IN", 1500, 120, "2026-01-01T00:00:00Z"]
    )
    output = BytesIO()
    book.save(output)
    return Response(
        output.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="visitor-log.xlsx"'},
    )


def submit(db, actor, tasks, rows, source, company, log=False):
    cfg = runtime_keys(settings(), db)
    if company and (
        not has_feature_permission(db, actor, "company_context", "read")
        or not db.scalar(
            select(CompanyContext.id).where(
                CompanyContext.id == company, CompanyContext.owner_user_id == actor.id
            )
        )
    ):
        raise HTTPException(404, "Company not found")
    key = uuid4()
    if not jobs.queue_capacity.acquire(blocking=False):
        raise HTTPException(429, "Geo Locator is busy. Retry after a current run finishes.")
    try:
        db.execute(
            runs.insert().values(
                id=key,
                owner=actor.id,
                source_type=source,
                company_id=company,
                status="queued",
                counts={"total": len(rows)},
                issues=[],
            )
        )
        db.commit()
    except Exception:
        jobs.queue_capacity.release()
        raise
    args = (key, actor.id, rows, log, cfg)
    if source in ("csv", "xlsx", "txt") or len(rows) >= cfg.background_threshold or cfg.ipinfo_enabled:
        tasks.add_task(jobs.queued, *args)
    else:
        jobs.queued(*args)
    return summary(owned(db, actor, runs, key))


def preview(rows, log, cfg):
    batch = clean(rows, cfg, log=log)
    return dict(
        total=len(rows),
        public=len(batch.addresses),
        duplicates=sum(o.duplicate_of is not None for o in batch.outcomes),
        outcomes=dict(Counter(o.reason for o in batch.outcomes)),
        examples=[
            dict(row=r.number, value=masked(a.address) if a.address else "—", status=o.reason)
            for r, o in zip(rows[:5], batch.outcomes)
            for a in [check(r.values.get("ipAddress", ""))]
        ],
    )


@router.post("/lookup")
def lookup(body: Lookup, actor: Manage, tasks: BackgroundTasks, db: DB):
    cfg = settings()
    try:
        if any(not value.strip() for value in body.ips):
            raise ValueError("Remove empty IP entries")
        rows = pasted("\n".join(body.ips), cfg)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    if body.preview:
        return preview(rows, False, cfg)
    return submit(db, actor, tasks, rows, "single" if len(rows) == 1 else "list", body.company_id)


@router.post("/upload")
def upload(file: UploadFile, actor: Manage, tasks: BackgroundTasks, db: DB, options: str = Form("{}")):
    cfg = settings()
    try:
        opts = Options.model_validate_json(options)
        parsed = parse_file(
            file.filename or "",
            file.file.read(cfg.max_bytes + 1),
            cfg,
            mapping=opts.mapping,
            sheet=opts.sheet,
            header=opts.header,
        )
    except MappingRequired as exc:
        return dict(required="mapping", headers=exc.headers)
    except MappingRequiredSheets as exc:
        return dict(required="sheet", sheets=exc.sheets)
    except ValidationError:
        raise HTTPException(422, "Invalid mapping options")
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    finally:
        file.file.close()
    if opts.preview:
        return dict(
            **preview(parsed.rows, parsed.log, cfg),
            headers=parsed.headers,
            sheets=parsed.sheets,
            mapping=parsed.mapping,
            log=parsed.log,
        )
    return submit(
        db,
        actor,
        tasks,
        parsed.rows,
        file.filename.rsplit(".", 1)[-1].lower(),
        opts.company_id,
        parsed.log,
    )


def collection_page(db, query, offset, limit, serialize):
    total = db.scalar(select(func.count()).select_from(query.order_by(None).subquery()))
    offset = min(offset, max(0, total - 1) // limit * limit)
    return dict(
        total=total,
        offset=offset,
        items=[serialize(r) for r in db.execute(query.offset(offset).limit(limit))],
    )


@router.get("/runs")
def history(
    actor: CurrentUserAccount,
    db: DB,
    offset: int = Query(0, ge=0),
    company_id: UUID | None = None,
    day: date | None = None,
    limit: int | None = Query(None, ge=1, le=200),
):
    q = select(*[c for c in runs.c if c.name != "issues"]).where(runs.c.owner == actor.id)
    if company_id:
        q = q.where(runs.c.company_id == company_id)
    if day:
        q = q.where(
            runs.c.created_at.between(
                datetime.combine(day, time.min, timezone.utc),
                datetime.combine(day, time.max, timezone.utc),
            )
        )
    q = q.order_by(runs.c.created_at.desc(), runs.c.id)
    if limit is None:  # Preserve the original list response for existing clients.
        return [summary(r) for r in db.execute(q.offset(offset).limit(50))]
    return collection_page(db, q, offset, limit, summary)


def searched_results(key, search):
    q = select(results).where(results.c.run_id == key)
    if search:
        q = q.where(
            or_(
                *(
                    func.lower(c).contains(search.lower(), autoescape=True)
                    for c in (results.c.ip_prefix, results.c.city, results.c.region, results.c.country)
                )
            )
        )
    return q


def filter_counts(db, key, search, confidence, status):
    """Count intersections once. Each menu keeps the other menu's selection."""
    levels = dict.fromkeys(("all", "verified", "high", "medium", "low", "unknown"), 0)
    states = dict.fromkeys(("all", "ok", "not_found", "unavailable"), 0)
    matched = 0
    pair = (results.c.confidence, results.c.status)
    grouped = searched_results(key, search).with_only_columns(*pair, func.count()).group_by(*pair)
    for level, state, count in db.execute(grouped):
        matches_level = not confidence or level == confidence
        matches_state = not status or state == status
        if matches_state:
            levels[level] += count
            levels["all"] += count
        if matches_level:
            states[state] += count
            states["all"] += count
        if matches_level and matches_state:
            matched += count
    return matched, {"confidence": levels, "status": states}


def result_query(key, search, confidence, status, sort, desc):
    """One deterministic ordering for both the visible page and downloaded rows."""
    allowed = {
        "ip_prefix",
        "city",
        "country",
        "region",
        "visit_count",
        "confidence",
        "status",
        "last_seen",
    }
    if sort not in allowed:
        raise HTTPException(422, "Invalid sort")
    q = searched_results(key, search)
    if confidence:
        q = q.where(results.c.confidence == confidence)
    if status:
        q = q.where(results.c.status == status)
    field = results.c[sort]
    return q.order_by(field.desc() if desc else field, results.c.id)


@router.get("/runs/{key}")
def detail(
    key: UUID,
    actor: CurrentUserAccount,
    db: DB,
    search: str = Query("", max_length=150),
    confidence: str = "",
    status: str = "",
    sort: str = "visit_count",
    desc: bool = True,
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    issue_offset: int = Query(0, ge=0),
    issue_limit: int = Query(100, ge=1, le=200),
):
    run = owned(db, actor, runs, key)
    q = result_query(key, search, confidence, status, sort, desc)
    count, counts = filter_counts(db, key, search, confidence, status)
    cfg = settings()
    data = db.execute(q.offset(offset).limit(limit))
    return dict(
        **summary(run),
        results=[reports.display(r, cfg) for r in data],
        matched=count,
        filter_counts=counts,
        issues=run.issues[issue_offset : issue_offset + issue_limit],
        issue_count=len(run.issues),
    )


def require_traffic(run):
    if not settings().traffic_enabled or not (run.counts or {}).get("traffic"):
        raise HTTPException(404, "Traffic analysis is unavailable for this run.")


@router.get("/runs/{key}/audience")
def audience(key: UUID, actor: CurrentUserAccount, db: DB, confidence: str = "", human: bool = False):
    run = owned(db, actor, runs, key)
    if human:
        require_traffic(run)
    return reports.audience(db, key, confidence.split(",") if confidence else [], human)


@router.get("/runs/{key}/traffic")
def traffic(
    key: UUID, actor: CurrentUserAccount, db: DB, filters: Annotated[traffic_reports.Filters, Depends()]
):
    require_traffic(owned(db, actor, runs, key))
    return traffic_reports.report(db, key, filters)


@router.get("/runs/{key}/traffic/export")
def export_traffic(
    key: UUID,
    actor: Annotated[object, Depends(require_feature("geo", "export"))],
    db: DB,
    filters: Annotated[traffic_reports.Filters, Depends()],
    format: Literal["csv", "xlsx"],
):
    require_traffic(owned(db, actor, runs, key, "export"))
    return Response(
        traffic_reports.export(db, key, filters, format),
        media_type="text/csv"
        if format == "csv"
        else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="traffic-{filters.unit}.{format}"',
            "Cache-Control": "private, no-store",
        },
    )


@router.get("/runs/{key}/export")
def download(
    key: UUID,
    actor: Annotated[object, Depends(require_feature("geo", "export"))],
    db: DB,
    format: Literal["csv", "xlsx"],
    scope: Literal["all", "filtered", "page"] = "all",
    search: str = Query("", max_length=150),
    confidence: str = "",
    status: str = "",
    sort: str = "visit_count",
    desc: bool = True,
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
):
    owned(db, actor, runs, key, "export")
    if scope == "all":
        search = confidence = status = ""
    q = result_query(key, search, confidence, status, sort, desc)
    if scope == "page":
        q = q.offset(offset).limit(limit)
    data = reports.export(db.execute(q), settings(), format)
    return Response(
        data,
        media_type="text/csv"
        if format == "csv"
        else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="geo-{key}.{format}"',
            "Cache-Control": "private, no-store",
        },
    )


@router.post("/runs/{key}/cancel")
def cancel(key: UUID, actor: Manage, db: DB):
    owned(db, actor, runs, key, "manage")
    db.execute(
        update(runs).where(runs.c.id == key, runs.c.status.in_(jobs.ACTIVE)).values(status="cancelled")
    )
    db.commit()
    return summary(owned(db, actor, runs, key, "manage"))


@router.delete("/runs/{key}")
def remove(key: UUID, actor: Manage, db: DB):
    owned(db, actor, runs, key, "manage")
    ids = select(results.c.id).where(results.c.run_id == key)
    for table in (geo_predictions, geo_visits):
        db.execute(delete(table).where(table.c.result_id.in_(ids)))
    if inspect(db.connection()).has_table(geo_traffic.name):
        db.execute(delete(geo_traffic).where(geo_traffic.c.run_id == key))
    db.execute(delete(results).where(results.c.run_id == key))
    db.execute(delete(runs).where(runs.c.id == key))
    db.commit()
    return {"deleted": True}


@router.get("/overrides")
def overrides(
    actor: CurrentUserAccount,
    db: DB,
    offset: int = Query(0, ge=0),
    limit: int | None = Query(None, ge=1, le=200),
):
    q = select(rules).where(rules.c.owner == actor.id).order_by(rules.c.confirmed_at.desc(), rules.c.id)
    if limit is None:
        return [dict(r._mapping) for r in db.execute(q)]
    return collection_page(db, q, offset, limit, lambda row: dict(row._mapping))


@router.get("/overrides/prefixes")
def prefixes(actor: CurrentUserAccount, db: DB):
    # Overlap checks in the editor must include networks outside the visible page.
    return [
        dict(r._mapping)
        for r in db.execute(select(rules.c.id, rules.c.ip_prefix).where(rules.c.owner == actor.id))
    ]


@router.get("/overrides/impact")
def impact(prefix: str, actor: Manage, db: DB):
    try:
        network = ip_network(prefix)
    except ValueError:
        raise HTTPException(422, "Enter the network boundary and prefix length.")
    if network.prefixlen > (24 if network.version == 4 else 48):
        raise HTTPException(422, "Choose /24 or wider for IPv4 and /48 or wider for IPv6.")
    query = (
        select(results.c.ip_prefix, func.count())
        .join(runs, results.c.run_id == runs.c.id)
        .where(runs.c.owner == actor.id)
        .group_by(results.c.ip_prefix)
    )
    return {
        "matches": sum(
            n for value, n in db.execute(query) if ip_network(value).network_address in network
        )
    }


def save_rule(db, actor, body, key=None):
    try:
        prefix = ip_network(body.ip_prefix)
        if "/" not in body.ip_prefix or prefix.prefixlen > (24 if prefix.version == 4 else 48):
            raise ValueError
        if check(str(prefix.network_address)).status != "ok":
            raise ValueError
    except ValueError:
        raise HTTPException(
            422, "Use a public network boundary, /24 or wider for IPv4, /48 or wider for IPv6."
        )
    if (body.lat is None) != (body.lon is None) or (body.lat is not None and not body.city):
        raise HTTPException(422, "Coordinates require both values and a city")
    data = body.model_dump()
    data.update(
        country=body.country.upper(),
        ip_prefix=str(prefix),
        confirmed_by=actor.id,
        confirmed_at=utc_now(),
    )
    statement = update(rules).where(rules.c.id == key) if key else rules.insert().values(owner=actor.id)
    try:
        db.execute(statement.values(**data))
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "This prefix already has a correction")
    return {"saved": True}


@router.post("/overrides")
def create(body: Rule, actor: Manage, db: DB):
    return save_rule(db, actor, body)


@router.patch("/overrides/{key}")
def edit(key: UUID, body: dict, actor: Manage, db: DB):
    row = owned(db, actor, rules, key, "manage")
    try:
        data = {k: row._mapping[k] for k in Rule.model_fields}
        return save_rule(db, actor, Rule.model_validate({**data, **body}), key)
    except ValidationError:
        raise HTTPException(422, "Invalid correction")


@router.delete("/overrides/{key}")
def drop(key: UUID, actor: Manage, db: DB):
    owned(db, actor, rules, key, "manage")
    db.execute(delete(rules).where(rules.c.id == key))
    db.commit()
    return {"deleted": True}
