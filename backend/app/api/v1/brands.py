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
from app.modules.brand_intelligence import ideas, refinement, evaluation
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
    from app.api.v1.deps import has_feature_permission
    profile = owned(db, BrandProfile, pid, user)
    if not all(has_feature_permission(db, user, "files", action) for action in ("read", "download")):
        raise HTTPException(403, "File download permission required.")
    return Response(
        path(db, get_version(db, profile, vid)).read_text("utf8"),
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


class Generate(Request):
    use_performance: bool = False
    stage: Literal["concept", "draft"] = "draft"
    format: str = Field("mixed", min_length=1, max_length=40)
    objective: str = Field("", max_length=240)
    action: Literal["generate", "expand", "improve", "convert", "another", "restore", "section"] = (
        "generate"
    )
    parent_id: ID | None = None
    section: Literal["hook", "cta", "hashtags", "caption", "visual_direction", "beat"] | None = None
    beat: int | None = Field(None, ge=1, le=30)
    profile_version_id: ID
    platform: Literal["linkedin", "instagram"]
    topic: str = Field(default="", max_length=600)
    count: int = Field(default=3, ge=1, le=4)
    supporting_source_ids: list[str] = Field(default_factory=list, max_length=80)


class Feedback(Body):
    verdict: Literal["useful", "revise", "dismiss"]


class Decision(Body):
    approve: Literal[True]


def selected(db, user, p, ids):
    if not ids:
        return {}
    # Match original recommendations' source permissions and content-addressed IDs.
    require_context_feature(db, user, "read")
    require_research_feature(db, user, "read")
    require_competitor_feature(db, user, "read")
    ctx = owned(db, CompanyContext, p.company_context_id, user)
    catalog, _ = evidence.catalog(db, ctx, approved_urls)
    if not set(ids) <= catalog.keys():
        raise HTTPException(409, "Evidence changed. Review the selection again.")
    return {key: catalog[key] for key in ids}


def result(db, run, rows=None):
    meta = refinement.metadata(run)
    if rows is None:
        rows = db.scalars(
            select(BrandIdea)
            .filter_by(owner_user_id=run.owner_user_id, idea_set_id=run.id)
            .order_by(BrandIdea.position)
        )
    return dict(
        idea_set_id=run.id,
        status=run.status,
        requested_count=run.requested_count,
        refinement_enabled=get_settings().BRAND_REFINEMENT_ENABLED,
        brief={k: v for k, v in meta.items() if k != "usage"},
        usage=meta.get("usage"),
        platform=run.platform,
        topic=run.topic,
        profile_version_id=run.profile_version_id,
        prompt_version=run.prompt_version,
        created_at=run.created_at,
        ideas=[
            dict(
                r.idea_json,
                quality=r.quality_checks_json,
                approved_at=r.approved_at,
                feedback=r.feedback,
                review=r.claim_review_json,
            )
            for r in rows
        ],
    )


@router.get("/brand-profiles/{pid}/idea-sets")
def runs(pid: ID, user: User, db: DB, offset: Annotated[int, Query(ge=0)] = 0):
    owned(db, BrandProfile, pid, user)
    recent = db.scalars(
        select(BrandSet)
        .join(BrandVersion, BrandVersion.id == BrandSet.profile_version_id)
        .where(BrandVersion.brand_profile_id == pid, BrandSet.owner_user_id == user.id)
        .order_by(BrandSet.created_at.desc(), BrandSet.id.desc())
        .offset(offset)
        .limit(20)
    ).all()
    groups = {run.id: [] for run in recent}
    if groups:
        for item in db.scalars(
            select(BrandIdea)
            .where(BrandIdea.idea_set_id.in_(list(groups)), BrandIdea.owner_user_id == user.id)
            .order_by(BrandIdea.position)
        ):
            groups[item.idea_set_id].append(item)
    return [result(db, run, groups[run.id]) for run in recent]


@router.get("/brand-idea-sets/{rid}")
def show(rid: ID, user: User, db: DB):
    return result(db, owned(db, BrandSet, rid, user, grant="brand_idea:read"))


@router.post("/brand-profiles/{pid}/idea-sets")
def generate(pid: ID, body: Generate, user: User, db: DB):
    from .deps import require_operation
    require_operation(db, user, "brand_ideas", "generation." + body.action)
    p = owned(db, BrandProfile, pid, user, "generate")
    v = get_version(db, p, body.profile_version_id)
    if v.status != "approved" or p.current_approved_version_id != v.id:
        raise HTTPException(409, "Select the current approved Brand Profile.")
    refined = get_settings().BRAND_REFINEMENT_ENABLED
    if not refined and (
        body.stage != "draft"
        or body.format != "mixed"
        or body.action != "generate"
        or body.parent_id
        or body.objective
    ):
        raise HTTPException(409, "Format controls are currently disabled.")
    fingerprint = sha256(body.model_dump_json(exclude=set() if body.use_performance else {
                         "use_performance"}).encode()).hexdigest()
    old = db.scalar(select(BrandSet).filter_by(owner_user_id=user.id, request_id=body.request_id))
    if old:
        if old.request_fingerprint != fingerprint:
            raise HTTPException(409, "Request ID already used.")
        return result(db, old)
    _, summary, parts = profiles.parse(path(db, v).read_text("utf8"), "approved")
    sources = selected(db, user, p, body.supporting_source_ids)
    parent = None
    tip = None
    root = None
    revision_number = 1
    if body.parent_id:
        ancestor = owned(db, BrandIdea, body.parent_id, user, "generate")
        original = owned(db, BrandSet, ancestor.idea_set_id, user, "generate")
        prior = refinement.metadata(original)
        if original.profile_version_id != v.id or original.company_context_id != p.company_context_id:
            raise HTTPException(409, "Guide changed. Use the brief again with the approved guide.")
        if (
            body.topic != original.topic
            or body.objective != prior["objective"]
            or set(sources) != set(prior["sources"])
        ):
            raise HTTPException(
                409, "Use the saved brief and supporting evidence for this revision.")
        parent = ancestor.idea_json
        tip = (ancestor.quality_checks_json or {}).get("improvement")
        if body.action != "another":
            root = prior.get("root") or str(ancestor.id)
            revision_number = prior["version"] + 1
    try:
        refinement.check_options(body, parent)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    recent = runs(pid, user, db)
    if root:
        revision_number = max(
            [revision_number]
            + [
                r["brief"]["version"] + 1
                for r in recent
                if r["brief"].get("root") == root and r["status"] == "COMPLETED"
            ]
        )
    previous = [
        i
        for r in recent
        if r["platform"] == body.platform
        for i in r["ideas"]
        if not root or (r["brief"].get("root") or i["id"]) != root
    ]
    if body.action == "another" and not any(i["id"] == str(body.parent_id) for i in previous):
        previous.insert(0, parent)
    history = []
    if body.use_performance and refined:
        from .publications import performance
        history = performance(db, p.company_context_id, user, p, body.platform, body.objective)
    meta = dict(
        history=history, use_performance=body.use_performance, cutoff=utc_now().isoformat(),
        sources=list(sources),
        stage=body.stage,
        format=body.format,
        objective=body.objective,
        action=body.action,
        topic=body.topic,
        version=revision_number,
        root=root,
        parent=str(body.parent_id) if body.parent_id else None,
        section=body.section,
        beat=body.beat,
    )
    if root:
        meta["parent_set"] = str(original.id)
        meta["parent_score"] = (
            (ancestor.quality_checks_json or {}).get("score")
            if prior["stage"] == body.stage
            and (ancestor.quality_checks_json or {}).get("rubric") == "v1"
            else None
        )
    adapter = providers.provider()
    run = BrandSet(
        owner_user_id=user.id,
        company_context_id=p.company_context_id,
        profile_version_id=v.id,
        profile_content_sha256=v.content_sha256,
        platform=body.platform,
        topic=body.topic,
        requested_count=body.count,
        source_references_json=meta,
        request_id=body.request_id,
        request_fingerprint=fingerprint,
        provider=adapter.name,
        model=adapter.model,
        prompt_version="brand_ideas_v2" if refined else ideas.STRATEGIES[body.platform].template,
        status="RUNNING",
    )
    db.add(run)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Request already submitted. Refresh saved ideas.") from None

    def refresh():
        db.expire_all()
        db.refresh(user)
        current = owned(db, BrandProfile, pid, user, "generate")
        if current.current_approved_version_id != body.profile_version_id:
            raise HTTPException(409, "Profile changed during generation.")
        selected(db, user, current, body.supporting_source_ids)
        db.commit()

    records = []
    token = evaluation.active.set(records)
    try:
        if refined:
            if history:
                parts = dict(parts)
                parts[6] = parts.get(6, "")+"\nOrganic 7-day historical medians for editorial context only. Never cite or override the requested format. " + \
                    json.dumps([{k: x[k] for k in ("format", "count", "median", "metric")}
                               for x in history[:6]])
            batch = refinement.generate(adapter, body, summary, parts,
                                        sources, previous, parent, tip)
        else:
            batch = ideas.generate(adapter, body, summary, parts, sources, previous)
        public_fields = refinement.public if refined else ideas.public
        copies = [dict(public_fields(i), source_ids=list(sources)) for i in batch]
        if refined:
            reviews, grades = evaluation.review(
                copies,
                sources,
                summary.brand_name,
                refresh,
                evaluation.material(batch, meta, summary, previous),
            )
        else:
            reviews = claim_review.review(copies, sources, summary.brand_name, refresh)
            grades = [None] * len(batch)
        refresh()
        saved = 0
        for n, (item, checks, grade) in enumerate(zip(batch, reviews, grades, strict=True)):
            if any(c["status"] not in ("VERIFIED", "OPINION") for c in checks):
                continue
            saved += 1
            key = uuid.uuid4()
            item["id"] = str(key)
            db.add(
                BrandIdea(
                    id=key,
                    owner_user_id=user.id,
                    idea_set_id=run.id,
                    position=n,
                    platform=body.platform,
                    format=item["format"],
                    pillar=item["pillar"],
                    title=item["title"],
                    idea_json=item,
                    quality_checks_json=evaluation.assess(item, grade),
                    claim_review_json=checks,
                )
            )
        if not saved:
            raise ValueError("Unsupported claim. Add approved evidence or revise the brief.")
        run.source_references_json = dict(
            meta, usage=evaluation.usage(records), omitted=body.count - saved
        )
        run.status = "COMPLETED"
        run.completed_at = utc_now()
        db.commit()
    except Exception as exc:
        db.rollback()
        run.source_references_json = dict(meta, usage=evaluation.usage(records))
        run.status = "FAILED"
        run.error_code = type(exc).__name__
        run.completed_at = utc_now()
        db.commit()
        if isinstance(exc, HTTPException):
            raise
        if type(exc) == ValueError:
            raise HTTPException(422, str(exc)) from None
        raise HTTPException(503, "Could not complete brand recommendations.") from None
    finally:
        evaluation.active.reset(token)
    return result(db, run)


@router.post("/brand-ideas/{iid}/score")
def rescore(iid: ID, user: User, db: DB):
    row = owned(db, BrandIdea, iid, user, "generate")
    run = owned(db, BrandSet, row.idea_set_id, user, "generate")
    meta = refinement.metadata(run)
    if not get_settings().BRAND_REFINEMENT_ENABLED:
        raise HTTPException(409, "Scoring is disabled.")
    if (row.quality_checks_json or {}).get("score") is not None:
        return row.quality_checks_json
    v = owned(db, BrandVersion, run.profile_version_id, user, "generate")
    profile = owned(db, BrandProfile, v.brand_profile_id, user, "generate")
    if profile.current_approved_version_id != v.id:
        raise HTTPException(409, "Use the current approved guide.")
    selected(db, user, profile, meta["sources"])
    _, summary, _ = profiles.parse(path(db, v).read_text("utf8"), "approved")
    prior = [
        item
        for historic in runs(profile.id, user, db)
        if historic["platform"] == run.platform and historic["created_at"] < run.created_at
        for item in historic["ideas"]
        if (historic["brief"].get("root") or item["id"]) != meta.get("root")
    ]
    context = evaluation.material([row.idea_json], dict(meta, topic=run.topic), summary, prior)
    db.commit()
    records = []
    token = evaluation.active.set(records)
    try:
        grade = evaluation.retry(context)
    finally:
        evaluation.active.reset(token)
    db.expire_all()
    row = owned(db, BrandIdea, iid, user, "generate")
    selected(db, user, profile, meta["sources"])
    if profile.current_approved_version_id != v.id:
        raise HTTPException(409, "Profile changed during review.")
    quality = evaluation.assess(row.idea_json, grade)
    quality["retry_usage"] = evaluation.usage(
        ((row.quality_checks_json or {}).get("retry_usage") or {}).get("calls", []) + records
    )
    row.quality_checks_json = quality
    db.commit()
    return quality


@router.post("/brand-ideas/{iid}/feedback")
def feedback(iid: ID, body: Feedback, user: User, db: DB):
    row = owned(db, BrandIdea, iid, user, "review")
    row.feedback = body.verdict
    db.commit()
    return body


def ready(db, user, row):
    # Re-resolve proof permissions even for an already approved idea.
    run = owned(db, BrandSet, row.idea_set_id, user, "export")
    meta = refinement.metadata(run)
    if meta["stage"] == "concept":
        raise HTTPException(409, "Expand this concept into a draft before copying.")
    sources = selected(db, user, run, meta["sources"])
    i = row.idea_json
    copy = dict(
        (refinement.public(i) if run.prompt_version == "brand_ideas_v2" else ideas.public(i)),
        source_ids=list(sources),
        claims=row.claim_review_json,
    )
    warning = posts.check_draft(copy, sources)
    if warning or i["evidence_needed"] or "[DATA NEEDED]" in json.dumps(i):
        raise HTTPException(409, warning or "Resolve missing evidence first.")
    return "\n\n".join([i["hook"], i["caption"], i["cta"], " ".join(i["hashtags"])])


@router.post("/brand-ideas/{iid}/copy")
def copy(iid: ID, body: Decision, user: User, db: DB):
    row = owned(db, BrandIdea, iid, user, "review")
    text = ready(db, user, row)
    row.approved_by = user.id
    row.approved_at = utc_now()
    audit(db, user, row, "copy")
    db.commit()
    return dict(
        text=text,
        script=row.idea_json["script_or_slides"],
        visual=row.idea_json["visual_direction"],
    )


@router.get("/brand-idea-sets/{rid}/export")
def export(rid: ID, user: User, db: DB, format: Literal["json", "md"] = "json"):
    run = owned(db, BrandSet, rid, user, "export")
    rows = db.scalars(
        select(BrandIdea)
        .filter_by(idea_set_id=run.id, owner_user_id=user.id)
        .order_by(BrandIdea.position)
    ).all()
    if not rows or any(not r.approved_at for r in rows):
        raise HTTPException(409, "Approve each idea before exporting.")
    rendered = []
    for row in rows:
        copy_text = ready(db, user, row)
        rendered.append(ideas.markdown(row.idea_json, copy_text))
    if format == "json":
        return [r.idea_json for r in rows]
    return "\n\n---\n\n".join(rendered)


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
    from .deps import require_operation
    require_operation(db, user, "brand_profiles", "guide." + body.action)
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
