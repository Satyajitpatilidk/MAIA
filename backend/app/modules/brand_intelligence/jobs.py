"""One bounded source or synthesis per dispatch. Human review is never a worker task."""

import uuid, shutil
from fastapi import HTTPException
from sqlalchemy import update, select
from app.db.session import get_sessionmaker
from app.db.revision13.models import (
    BrandJob,
    BrandProfile,
    BrandSource,
    BrandEvidence,
    UserAccount,
)
from app.db.revision13.base import utc_now
from app.core.config import get_settings
from app.modules.files.storage import get_file_storage
from . import providers, media
from .service import owned, path, save, revision


def folder(j):
    return f"{j.owner_user_id}/brands/{j.brand_profile_id}/work/{j.dispatch_id}"


def clear(j):
    root = get_file_storage().resolve(folder(j))
    if root.is_dir():
        shutil.rmtree(root)


def queue(j, tasks=None):
    args = (str(j.id), str(j.dispatch_id))
    if get_settings().RESEARCH_TASK_MODE == "celery":
        from .worker import stage

        stage.apply_async(args=args, retry=False)
    else:
        tasks.add_task(local, *args)


def local(*args):
    while run(*args):
        pass


def run(job_id, dispatch):
    cfg = get_settings()
    key = uuid.UUID(job_id)
    # Atomic claim rejects stale and duplicate tasks.
    with get_sessionmaker()() as db:
        token = uuid.UUID(dispatch)
        if (
            db.execute(
                update(BrandJob)
                .where(
                    BrandJob.id == key,
                    BrandJob.dispatch_id == token,
                    BrandJob.status == "QUEUED",
                )
                .values(status="RUNNING", heartbeat_at=utc_now())
            ).rowcount
            != 1
        ):
            return False
        j = db.get(BrandJob, key)
        j.started_at = j.started_at or utc_now()
        ids = j.configuration_json["sources"]
        n = j.checkpoint_json.get("index", 0)
        j.stage = "MEDIA" if n < len(ids) else "ANALYSIS"
        db.commit()

        def check():
            db.refresh(j)
            if j.dispatch_id != token or j.cancel_requested:
                raise InterruptedError
            user = db.get(UserAccount, j.owner_user_id, populate_existing=True)
            owned(db, BrandProfile, j.brand_profile_id, user, "analyze")
            j.heartbeat_at = utc_now()
            db.commit()

        try:
            check()
            storage = get_file_storage()
            if n < len(ids):
                source = db.get(BrandSource, uuid.UUID(ids[n]))
                user = db.get(UserAccount, j.owner_user_id)
                if source.brand_profile_id != j.brand_profile_id or source.removed_at:
                    raise ValueError("Source unavailable.")
                target = path(db, source)
                db.commit()
                records = []
                checkpoint = dict(j.checkpoint_json.get("media", {}))
                offset = j.checkpoint_json.get("offset", 0)
                size = j.coverage_json.get("bytes", 0)
                chars = j.coverage_json.get("characters", 0)
                frames = j.coverage_json.get("frames", 0)
                truncated = j.coverage_json.get("capped", False)
                for i, (info, im) in enumerate(
                    media.extract(
                        target,
                        source.source_type,
                        j.configuration_json["interval"],
                        check,
                        checkpoint,
                    ),
                    start=offset,
                ):
                    if source.source_type == "video":
                        if frames >= cfg.BRAND_TOTAL_FRAMES:
                            raise ValueError(
                                "Video frame budget exceeded. Split the batch."
                            )
                        frames += 1
                    ref = f"{source.id}-{i}"
                    chars += len(info.get("text", ""))
                    if chars > cfg.BRAND_TEXT_CHARS:
                        raise ValueError("Text budget exceeded. Split the batch.")
                    info.update(source=str(source.id), ref=ref, kind=source.source_type)
                    truncated |= info.get("capped", False)
                    if im:
                        raw = media.jpeg(im)
                        size += len(raw)
                        if size > 12 * 1048576:
                            raise ValueError(
                                "Decoded media exceeds model budget. Split the batch."
                            )
                        info["palette"] = media.palette(
                            im, source.metadata_json.get("region")
                        )
                        storage.save_bytes(folder(j) + "/" + ref + ".jpg", raw)
                    records.append(
                        BrandEvidence(
                            owner_user_id=user.id,
                            analysis_job_id=key,
                            source_id=source.id,
                            reference_key=ref,
                            evidence_type=source.source_type,
                            evidence_json=info,
                        )
                    )
                check()
                db.add_all(records)
                source.processing_status = "READY"
                if source.source_type == "video":
                    source.sampled_frame_count = offset + len(records)
                    if records:
                        source.duration_seconds = records[0].evidence_json["duration"]
                if source.source_type == "pdf":
                    source.page_count = offset + len(records)
                if checkpoint:
                    source.processing_status = "PROCESSING"
                    j.checkpoint_json = {
                        "index": n,
                        "offset": offset + len(records),
                        "media": checkpoint,
                    }
                else:
                    j.checkpoint_json = {"index": n + 1}
                j.coverage_json = dict(
                    bytes=size, characters=chars, frames=frames, capped=truncated
                )
                j.progress_percent = int(60 * j.checkpoint_json["index"] / len(ids))
                j.status = "QUEUED"
                db.commit()
                return True
            # Load only this dispatch's evidence and release the DB during model calls.
            rows = db.scalars(
                select(BrandEvidence)
                .filter_by(analysis_job_id=key, owner_user_id=j.owner_user_id)
                .order_by(BrandEvidence.created_at)
            ).all()
            records = [r.evidence_json for r in rows]
            images = [
                (
                    r.reference_key,
                    storage.resolve(
                        folder(j) + "/" + r.reference_key + ".jpg"
                    ).read_bytes(),
                )
                for r in rows
                if "palette" in r.evidence_json
            ]
            j.progress_percent = 70
            db.commit()
            adapter = providers.provider()
            if adapter.model != j.model:
                raise ValueError("Model changed. Start another analysis.")
            md = providers.analyze(adapter, records, images, check)
            check()
            user = db.get(UserAccount, j.owner_user_id)
            p = owned(db, BrandProfile, j.brand_profile_id, user, "analyze")
            if (
                db.execute(
                    update(BrandJob)
                    .where(
                        BrandJob.id == key,
                        BrandJob.dispatch_id == token,
                        BrandJob.cancel_requested == False,
                    )
                    .values(progress_percent=95)
                ).rowcount
                != 1
            ):
                raise InterruptedError
            revision(db, p, user, md, j.configuration_json["expected"], "analysis", j)
            if j.keep_frames:
                lookup = dict(images)
                for row in rows:
                    if row.evidence_type == "video":
                        row.retained_asset_id = save(
                            db, p, "frame.jpg", lookup[row.reference_key], "BRAND_FRAME"
                        ).id
            j.status = "COMPLETED"
            j.progress_percent = 100
            j.model = adapter.model
        except Exception as e:
            db.rollback()
            j = db.get(BrandJob, key)
            if j.dispatch_id != token:
                return False
            j.status = "CANCELLED" if j.cancel_requested else "FAILED"
            j.error_code = type(e).__name__
            j.error_message = (
                e.detail
                if isinstance(e, HTTPException)
                else (
                    str(e)[:240]
                    if type(e) == ValueError
                    else "Media processing failed. Check the source and worker dependencies."
                )
            )
        clear(j)
        j.checkpoint_json = {}
        j.stage = j.status
        j.completed_at = utc_now()
        db.commit()
        return False
