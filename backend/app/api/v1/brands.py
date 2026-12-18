"""Private Company Context brand profiles, media and recommendations."""

import uuid
import json
from datetime import timedelta
from hashlib import sha256
from typing import Annotated, Literal
from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    UploadFile,
    BackgroundTasks,
    Form,
    Query,
    Response,
)
from sqlalchemy import select, update, delete
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from pydantic import BaseModel, Field, ConfigDict
from app.api.v1.deps import CurrentUserAccount as User
from app.db.session import get_db
from app.db.revision13.models import (
    BrandJob,
    BrandProfile,
    BrandVersion,
    BrandSource,
    BrandEvidence,
    BrandSet,
    BrandIdea,
    CompanyContext,
    FileAsset,
)
from app.db.revision13.base import utc_now
from app.core.config import get_settings
from app.modules.files.storage import get_file_storage
from app.modules.brand_intelligence import jobs, media, providers, profiles
from app.modules.brand_intelligence.service import (
    owned,
    save,
    path,
    revision,
    version_info,
    status,
    audit,
)
from app.modules.companies import evidence, claim_review, post_recommendations as posts
from app.api.v1.explorer import (
    approved_urls,
    require_research_feature,
    require_competitor_feature,
    require_context_feature,
)

DB = Annotated[Session, Depends(get_db)]
ID = uuid.UUID
router = APIRouter(prefix="/api/v1", tags=["Brand intelligence"])


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Create(Body):
    name: str = Field(min_length=1, max_length=200)
    description: str = ""


class Edit(Body):
    expected_version: int
    markdown: str = Field(max_length=200000)


class Paste(Body):
    text: str = Field(min_length=1)


class Request(Body):
    request_id: str = Field(pattern="^[a-zA-Z0-9_-]{8,80}$")


class Analysis(Request):
    reuse: bool = False
    source_ids: list[ID] = Field(min_length=1)
    keep_frames: bool = False
    frame_interval_seconds: int | None = Field(default=None, ge=1, le=60)


def info(p):
    return dict(
        id=p.id,
        name=p.name,
        description=p.description,
        archived=bool(p.archived_at), updated=p.updated_at,
        is_default=p.is_default,
        version=p.lock_version,
        approved=p.current_approved_version_id,
        refinement_enabled=get_settings().BRAND_REFINEMENT_ENABLED,
    )


def job_info(j):
    return dict(
        job_id=j.id,
        status=j.status,
        stage=j.stage,
        progress_percent=j.progress_percent,
        coverage=j.coverage_json,
        error=j.error_message,
        created_at=j.created_at,
    )


@router.get("/companies/{company}/brand-profiles")
def listing(company: ID, user: User, db: DB):
    owned(db, CompanyContext, company, user)
    return [
        info(p)
        for p in db.scalars(
            select(BrandProfile)
            .filter_by(owner_user_id=user.id, company_context_id=company)
            .order_by(BrandProfile.is_default.desc(), BrandProfile.created_at)
        )
    ]


@router.post("/companies/{company}/brand-profiles")
def create(company: ID, body: Create, user: User, db: DB):
    owned(db, CompanyContext, company, user, "manage")
    unique_guide(db, company, user, body.name)
    p = BrandProfile(
        **body.model_dump(),
        company_context_id=company,
        owner_user_id=user.id,
        is_default=not any(x["is_default"] for x in listing(company, user, db)),
    )
    db.add(p)
    db.commit()
    return info(p)


@router.post("/brand-profiles/{pid}/default")
def default(pid: ID, user: User, db: DB):
    p = owned(db, BrandProfile, pid, user, "manage")
    db.execute(
        update(BrandProfile)
        .filter_by(owner_user_id=user.id, company_context_id=p.company_context_id)
        .values(is_default=False)
    )
    db.refresh(p)
    p.is_default = True
    db.commit()
    return info(p)


@router.get("/brand-profiles/{pid}/versions")
def versions(pid: ID, user: User, db: DB):
    p = owned(db, BrandProfile, pid, user, grant="brand_profile:read")
    return [
        version_info(v)
        for v in db.scalars(
            select(BrandVersion)
            .filter_by(brand_profile_id=p.id, owner_user_id=p.owner_user_id)
            .order_by(BrandVersion.version_number.desc())
        )
    ]


@router.get("/brand-profiles/{pid}")
def details(pid: ID, user: User, db: DB):
    p = owned(db, BrandProfile, pid, user, grant="brand_profile:read")
    return dict(**info(p), versions=versions(pid, user, db))


def get_version(db, p, vid):
    v = db.get(BrandVersion, vid)
    if not v or v.brand_profile_id != p.id or v.owner_user_id != p.owner_user_id:
        raise HTTPException(404, "Version unavailable.")
    return v


@router.get("/brand-profiles/{pid}/versions/{vid}")
def read(pid: ID, vid: ID, user: User, db: DB):
    p = owned(db, BrandProfile, pid, user, grant="brand_profile:read")
    v = get_version(db, p, vid)
    return dict(**version_info(v), markdown=path(db, v).read_text("utf8"))


@router.get("/brand-profiles/{pid}/versions/{vid}/download")
def download(pid: ID, vid: ID, user: User, db: DB):
    return Response(
        read(pid, vid, user, db)["markdown"],
        media_type="text/markdown",
        headers={"Content-Disposition": 'attachment; filename="brand.md"'},
    )


@router.post("/brand-profiles/{pid}/versions")
@router.post("/brand-profiles/{pid}/import")
def edit(pid: ID, body: Edit, user: User, db: DB):
    p = owned(db, BrandProfile, pid, user, "manage")
    v = revision(db, p, user, status(body.markdown, "draft"), body.expected_version, "manual")
    db.commit()
    return version_info(v)


@router.post("/brand-profiles/{pid}/versions/{vid}/approve")
def approve(pid: ID, vid: ID, user: User, db: DB):
    p = owned(db, BrandProfile, pid, user, "approve")
    v = get_version(db, p, vid)
    if v.status != "draft" or v.version_number != p.lock_version:
        raise HTTPException(409, "Review the latest draft first.")
    approved = revision(db, p, user, path(db, v).read_text("utf8"), v.version_number, "approval")
    db.commit()
    return version_info(approved)


# Validate the entire batch before committing any files.
def upload(db, p, items, region):
    try:
        kinds = [media.validate(name, data) for name, data in items]
    except OverflowError:
        raise HTTPException(413, "File exceeds the configured type limit.") from None
    except Exception as exc:
        raise HTTPException(
            415,
            str(exc) if type(exc) == ValueError else "Unreadable file or wrong format.",
        ) from None
    ids = []
    try:
        for (name, data), kind in zip(items, kinds):
            a = save(db, p, name, data, "BRAND_SOURCE")
            s = BrandSource(
                owner_user_id=p.owner_user_id,
                brand_profile_id=p.id,
                file_asset_id=a.id,
                source_type=kind,
                processing_status="UPLOADED",
                metadata_json={"region": region},
                content_sha256=sha256(data).hexdigest(),
            )
            db.add(s)
            db.flush()
            ids.append(s.id)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return dict(source_ids=ids)


@router.post("/brand-profiles/{pid}/sources")
def files(pid: ID, user: User, db: DB, files: list[UploadFile], region: str = Form("")):
    p = owned(db, BrandProfile, pid, user, "manage")
    cfg = get_settings()
    if len(files) > cfg.BRAND_FILES:
        raise HTTPException(413, "Too many files.")
    try:
        crop = list(map(float, region.split(","))) if region else None
        if crop and not (
            len(crop) == 4 and 0 <= crop[0] < crop[2] <= 1 and 0 <= crop[1] < crop[3] <= 1
        ):
            raise ValueError
    except ValueError:
        raise HTTPException(422, "Use left,top,right,bottom fractions between zero and one.")
    items = []
    remaining = cfg.BRAND_BATCH_MB * 1048576
    for file in files:
        name = file.filename or ""
        kind = media.TYPES.get(name.lower().split(".")[-1])
        if not kind:
            raise HTTPException(415, "Use PDF, PNG, JPG, JPEG, WebP, MP4, MOV, WebM, TXT or MD.")
        data = file.file.read(
            min(remaining, getattr(cfg, "BRAND_" + kind.upper() + "_MB") * 1048576) + 1
        )
        remaining -= len(data)
        if remaining < 0:
            raise HTTPException(413, "Batch too large.")
        items.append((name, data))
    return upload(db, p, items, crop)


@router.post("/brand-profiles/{pid}/sources/text")
def paste(pid: ID, body: Paste, user: User, db: DB):
    p = owned(db, BrandProfile, pid, user, "manage")
    if len(body.text) > get_settings().BRAND_PASTE:
        raise HTTPException(413, "Pasted text too long.")
    return upload(db, p, [("pasted.txt", body.text.encode())], None)


@router.get("/brand-profiles/{pid}/sources")
def sources(pid: ID, user: User, db: DB):
    owned(db, BrandProfile, pid, user)
    return [
        dict(
            id=s.id,
            name=a.original_filename,
            type=s.source_type,
            size=a.size_bytes,
            region=s.metadata_json.get("region"),
        )
        for s, a in db.execute(
            select(BrandSource, FileAsset)
            .join(FileAsset, BrandSource.file_asset_id == FileAsset.id)
            .where(
                BrandSource.brand_profile_id == pid,
                BrandSource.owner_user_id == user.id,
                FileAsset.owner_user_id == user.id,
                BrandSource.removed_at == None,
            )
        )
    ]


@router.delete("/brand-profiles/{pid}/sources/{sid}")
def remove(pid: ID, sid: ID, user: User, db: DB):
    s = owned(db, BrandSource, sid, user, "manage")
    if s.brand_profile_id != pid:
        raise HTTPException(404, "Source unavailable.")
    if db.scalar(
        select(BrandJob)
        .filter_by(brand_profile_id=pid)
        .where(BrandJob.status.in_(["RUNNING", "QUEUED"]))
    ):
        raise HTTPException(409, "Finish active analysis first.")
    keys = [db.get(FileAsset, s.file_asset_id).storage_key]
    for r in db.scalars(select(BrandEvidence).filter_by(source_id=sid, owner_user_id=user.id)):
        if r.retained_asset_id:
            keys.append(db.get(FileAsset, r.retained_asset_id).storage_key)
        db.delete(r)
    s.removed_at = utc_now()
    db.commit()
    for key in keys:
        get_file_storage().delete(key)
    return {"removed": True}


def enqueue(j, db, tasks):
    db.commit()
    try:
        jobs.queue(j, tasks)
    except Exception:
        j.status = "FAILED"
        j.error_message = "Unable to submit analysis. Check the worker."
        db.commit()
    return job_info(j)


@router.post("/brand-profiles/{pid}/analysis", status_code=202)
def analyze(pid: ID, body: Analysis, user: User, db: DB, tasks: BackgroundTasks):
    p = owned(db, BrandProfile, pid, user, "analyze")
    cfg = get_settings()
    ids = list(dict.fromkeys(str(i) for i in body.source_ids))
    existing = db.scalar(
        select(BrandJob).filter_by(owner_user_id=user.id, request_id=body.request_id)
    )
    if existing:
        if existing.brand_profile_id != pid or existing.configuration_json["sources"] != ids:
            raise HTTPException(409, "Request ID already used.")
        return job_info(existing)
    available = {str(s["id"]): s["size"] for s in sources(pid, user, db)}
    if not set(ids) <= available.keys():
        raise HTTPException(404, "Source unavailable.")
    if len(ids) > cfg.BRAND_FILES or sum(available[k] for k in ids) > cfg.BRAND_BATCH_MB * 1048576:
        raise HTTPException(413, "Analysis batch too large.")
    adapter = providers.provider()
    if getattr(body, "reuse", False):
        prior = db.scalars(select(BrandJob).filter_by(owner_user_id=user.id, brand_profile_id=pid, status="COMPLETED",
                           model=adapter.model, prompt_version="brand_analyzer_v1", keep_frames=body.keep_frames).order_by(BrandJob.created_at.desc()))
        for prev in prior:
            if sorted(prev.configuration_json["sources"]) == sorted(ids) and prev.configuration_json["interval"] == (body.frame_interval_seconds or cfg.BRAND_INTERVAL):
                version = db.scalar(select(BrandVersion).filter_by(analysis_job_id=prev.id))
                if version:
                    return dict(**job_info(prev), cached_version=version.id)
    j = BrandJob(
        owner_user_id=user.id,
        brand_profile_id=pid,
        request_id=body.request_id,
        provider=adapter.name,
        model=adapter.model,
        prompt_version="brand_analyzer_v1",
        status="QUEUED",
        stage="QUEUED",
        keep_frames=body.keep_frames,
        configuration_json=dict(
            sources=ids,
            expected=p.lock_version,
            interval=body.frame_interval_seconds or cfg.BRAND_INTERVAL,
        ),
    )
    db.add(j)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Request already submitted. Refresh analysis history.") from None
    return enqueue(j, db, tasks)


@router.get("/brand-profiles/{pid}/analysis")
def history(pid: ID, user: User, db: DB):
    owned(db, BrandProfile, pid, user)
    return [
        job_info(j)
        for j in db.scalars(
            select(BrandJob)
            .filter_by(owner_user_id=user.id, brand_profile_id=pid)
            .order_by(BrandJob.created_at.desc())
            .limit(50)
        )
    ]


@router.get("/brand-analysis/{jid}")
def progress(jid: ID, user: User, db: DB):
    return job_info(owned(db, BrandJob, jid, user))


@router.get("/brand-analysis/{jid}/evidence")
def inventory(jid: ID, user: User, db: DB):
    owned(db, BrandJob, jid, user)
    return [
        r.evidence_json
        for r in db.scalars(
            select(BrandEvidence).filter_by(owner_user_id=user.id, analysis_job_id=jid)
        )
    ]


@router.post("/brand-analysis/{jid}/cancel")
def cancel(jid: ID, user: User, db: DB):
    j = owned(db, BrandJob, jid, user, "analyze")
    # Lock the active dispatch while deciding whether a worker owns cleanup.
    if db.execute(
        update(BrandJob)
        .where(BrandJob.id == jid, BrandJob.status.in_(["RUNNING", "QUEUED"]))
        .values(cancel_requested=True)
    ).rowcount:
        db.refresh(j)
        if j.status == "QUEUED":
            j.status = j.stage = "CANCELLED"
            j.completed_at = utc_now()
            j.checkpoint_json = {}
            jobs.clear(j)
        db.commit()
    return job_info(j)


@router.post("/brand-analysis/{jid}/retry")
def retry(jid: ID, user: User, db: DB, tasks: BackgroundTasks):
    j = owned(db, BrandJob, jid, user, "analyze")
    if j.status == "COMPLETED" or (
        j.status in ("QUEUED", "RUNNING") and utc_now() - j.heartbeat_at < timedelta(minutes=5)
    ):
        raise HTTPException(409, "Job is active or completed.")
    jobs.clear(j)
    db.execute(delete(BrandEvidence).filter_by(analysis_job_id=jid, owner_user_id=user.id))
    j.checkpoint_json = {}
    j.coverage_json = {}
    j.cancel_requested = False
    j.dispatch_id = uuid.uuid4()
    j.configuration_json = dict(
        j.configuration_json,
        expected=db.get(BrandProfile, j.brand_profile_id).lock_version,
    )
    j.attempt_count += 1
    j.status = j.stage = "QUEUED"
    j.progress_percent = 0
    j.error_message = j.error_code = j.completed_at = None
    j.heartbeat_at = utc_now()
    return enqueue(j, db, tasks)


def unique_guide(db, company, user, name, exclude=None):
    db.execute(select(CompanyContext).where(CompanyContext.id == company).with_for_update())
    if any(x["id"] != exclude and x["name"].casefold() == name.casefold() for x in listing(company, user, db)):
        raise HTTPException(409, "A style guide with that name already exists.")


class GuideChange(Body):
    action: Literal["rename", "archive", "restore", "duplicate", "delete"]
    expected_version: int
    name: str = Field(default="", max_length=200)
    description: str = Field(default="", max_length=400)
    version_id: ID | None = None


@router.post("/brand-profiles/{pid}/manage")
def change_guide(pid: ID, body: GuideChange, user: User, db: DB):
    from app.modules.brand_intelligence.service import permission
    permission(db, user, "manage")
    p = owned(db, BrandProfile, pid, user)
    db.refresh(p, with_for_update=True)
    action = body.action
    if p.lock_version != body.expected_version or bool(p.archived_at) != (action == "restore"):
        raise HTTPException(409, "Guide changed. Reload and try again.")
    if action in ("rename", "duplicate"):
        if not body.name:
            raise HTTPException(422, "Name required.")
        unique_guide(db, p.company_context_id, user, body.name, pid if action == "rename" else None)
        if action == "duplicate":
            v = get_version(db, p, body.version_id)
            p = BrandProfile(owner_user_id=user.id, company_context_id=p.company_context_id,
                             name=body.name, description=body.description)
            db.add(p)
            db.flush()
            revision(db, p, user, status(path(db, v).read_text("utf8"), "draft"), 0, "manual")
        else:
            p.name, p.description = body.name, body.description
    elif action == "restore":
        p.archived_at = None
    else:
        if db.scalar(select(BrandJob.id).filter_by(brand_profile_id=pid).where(BrandJob.status.in_(["QUEUED", "RUNNING"]))):
            raise HTTPException(409, "Wait for the active analysis first.")
        if action == "delete":
            if p.current_approved_version_id or any(db.scalar(select(model.id).filter_by(brand_profile_id=pid)) for model in (BrandJob, BrandSource)):
                raise HTTPException(409, "This guide has history. Archive it instead.")
            assets = []
            for v in db.scalars(select(BrandVersion).filter_by(brand_profile_id=pid)):
                asset = db.get(FileAsset, v.file_asset_id)
                assets.append(asset.storage_key)
                db.delete(v)
                db.delete(asset)
            db.flush()
            audit(db, user, p, "delete")
            db.delete(p)
            db.commit()
            for key in assets:
                get_file_storage().delete(key)
            return {"deleted": True}
        p.is_default = False
        p.archived_at = utc_now()
    audit(db, user, p, action)
    db.commit()
    return info(p)


class Survey(Body):
    markdown: str = Field(default="", max_length=200000)
    values: dict | None = None


@router.post("/companies/{company}/style-questionnaire")
def questionnaire(company: ID, body: Survey, user: User, db: DB):
    from app.modules.brand_intelligence.survey import render
    ctx = owned(db, CompanyContext, company, user, "manage")
    try:
        return render(body.markdown, body.values)
    except (ValueError, KeyError, TypeError, AttributeError, IndexError):
        raise HTTPException(
            422, "Check the original Markdown, complete all required fields and use valid colours and scores.") from None
