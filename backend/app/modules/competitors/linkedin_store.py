"""Private local LinkedIn history. Authorization always stays in the application DB."""
from contextlib import contextmanager
from datetime import timedelta
from functools import lru_cache
from threading import Lock

from fastapi import HTTPException
from sqlalchemy import Column, MetaData, Table, Index, URL, create_engine, inspect, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.db.revision13.base import utc_now
from app.db.revision13.models import CompetitorLinkedInAnalysis as Analysis
from app.modules.files.storage import get_file_storage, storage_root

RETENTION = timedelta(days=7)
_lock = Lock()


def temporary():
    return get_settings().LINKEDIN_STORAGE == "temporary"


@lru_cache(maxsize=4)
def _engine(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(URL.create("sqlite", database=str(path)), poolclass=NullPool,
                           connect_args={"timeout": 8})
    # Copy only the analysis columns. No users, competitor tables or remote foreign keys.
    table = Table(Analysis.__tablename__, MetaData(), *[
        Column(c.name, c.type, primary_key=c.primary_key, nullable=c.nullable)
        for c in Analysis.__table__.columns
    ])
    Index("ix_history", table.c.owner_user_id, table.c.competitor_id, table.c.created_at)
    table.create(engine, checkfirst=True)
    return engine


def local_session():
    with _lock:
        engine = _engine(storage_root() / "linkedin-temporary.sqlite3")
    return Session(engine, expire_on_commit=False)


@contextmanager
def history(db):
    if not temporary():
        if not inspect(db.connection()).has_table(Analysis.__tablename__):
            raise HTTPException(503, "LinkedIn database storage is unavailable. Check the migration.")
        yield db
        return
    try:
        with local_session() as local:
            yield local
    except (SQLAlchemyError, OSError) as exc:
        raise HTTPException(503, "Temporary LinkedIn storage is unavailable. Check local storage and retry.") from exc


def visible():
    query = select(Analysis)
    if temporary():
        query = query.where(Analysis.created_at > utc_now() - RETENTION)
    return query


def cleanup():
    if not temporary():
        return
    path = storage_root() / "linkedin-temporary.sqlite3"
    if not path.is_file():
        return
    now = utc_now()
    with local_session() as local:
        local.connection().exec_driver_sql("PRAGMA secure_delete=ON")
        local.execute(update(Analysis).where(
            Analysis.status.in_(["RUNNING", "QUEUED"]), Analysis.created_at < now - timedelta(minutes=15)
        ).values(status="FAILED", completed_at=now, error_message="Analysis interrupted. Please retry."))
        storage = get_file_storage()
        for row in local.scalars(select(Analysis).where(Analysis.created_at <= now - RETENTION)):
            prefix = f"linkedin-temporary/{row.owner_user_id}/{row.id}/"
            for image in row.images:
                key = image["storage_key"]
                if key.startswith(prefix) and "/" not in key[len(prefix):]:
                    storage.delete(key)
            local.delete(row)
        local.commit()
