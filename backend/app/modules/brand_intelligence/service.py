"""Owner authorization and immutable storage shared by routes and workers."""

from hashlib import sha256
import uuid, re
from fastapi import HTTPException
from sqlalchemy import select, update, event
from sqlalchemy.orm import Session
from app.api.v1.deps import has_feature_permission
from app.db.revision13.models import BrandProfile, BrandVersion, FileAsset, AuditEvent
from app.db.revision13.base import utc_now
from app.modules.files.storage import get_file_storage
from app.modules.identity.access import authorize_owner_access
from .profiles import parse, approvable


def permission(db, user, action):
    feature = (
        "brand_ideas"
        if action in ("generate", "review", "export")
        else "brand_profiles"
    )
    if not user.is_active or not has_feature_permission(db, user, feature, action):
        raise HTTPException(403, "Brand permission required.")


def owned(db, model, key, user, action="read", grant=None):
    permission(db, user, action)
    row = db.get(model, key)
    if not row:
        raise HTTPException(404, "Record unavailable.")
    if row.owner_user_id != user.id:
        if not grant:
            raise HTTPException(404, "Record unavailable.")
        authorize_owner_access(
            db,
            actor=user,
            target_owner_id=row.owner_user_id,
            scope=grant,
            entity_type=model.__table__.name,
            entity_id=key,
        )
    if isinstance(row, BrandProfile) and row.archived_at and action != "read":
        raise HTTPException(409, "Restore this style guide first.")
    return row


def audit(db, user, row, action):
    db.add(
        AuditEvent(
            actor_user_id=user.id,
            subject_owner_id=row.owner_user_id,
            action="brand." + action,
            entity_type=row.__table__.name,
            entity_id=row.id,
            details={},
        )
    )


@event.listens_for(Session, "after_rollback")
def rollback_files(db):
    for storage, key in db.info.pop("brand_files", []):
        storage.delete(key)


@event.listens_for(Session, "after_commit")
def saved_files(db):
    db.info.pop("brand_files", None)


def save(db, p, name, data, category):
    # Generate private keys independently of client filenames.
    name = re.sub("[^a-zA-Z0-9._ -]", "_", name.replace("\\", "/").split("/")[-1])[
        -200:
    ]
    storage = get_file_storage()
    key = f'{p.owner_user_id}/brands/{p.id}/{uuid.uuid4().hex}.{name.split(".")[-1].lower()}'
    try:
        storage.save_bytes(key, data)
    except OSError:
        storage.delete(key)
        raise HTTPException(503, "Unable to store private file.") from None
    db.info.setdefault("brand_files", []).append((storage, key))
    asset = FileAsset(
        owner_user_id=p.owner_user_id,
        company_context_id=p.company_context_id,
        category=category,
        original_filename=name,
        size_bytes=len(data),
        storage_key=key,
        created_at=utc_now(),
    )
    db.add(asset)
    db.flush()
    return asset


def path(db, row):
    asset = db.get(FileAsset, row.file_asset_id)
    if not asset or asset.owner_user_id != row.owner_user_id:
        raise HTTPException(404, "File unavailable.")
    target = get_file_storage().resolve(asset.storage_key)
    if (
        not target.is_file()
        or sha256(target.read_bytes()).hexdigest() != row.content_sha256
    ):
        raise HTTPException(409, "File missing or changed.")
    return target


def status(md, value):
    return re.sub(
        r"(?m)^status:[^\n]*",
        'status: "' + value + '"',
        md.replace("\r\n", "\n").strip(),
        count=1,
    )


def revision(db, p, user, md, expected, kind, job=None):
    # Approval creates a fresh immutable snapshot, preserving the reviewed draft.
    approving = kind == "approval"
    try:
        h, s, parts = parse(md)
        if approving:
            approvable(s, parts)
            md = status(md, "approved")
            parse(md, "approved")
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    if (
        db.execute(
            update(BrandProfile)
            .where(BrandProfile.id == p.id, BrandProfile.lock_version == expected)
            .values(lock_version=expected + 1)
            .execution_options(synchronize_session=False)
        ).rowcount
        != 1
    ):
        raise HTTPException(409, "Brand changed. Reload before saving.")
    raw = md.encode()
    asset = save(db, p, f"brand-v{expected+1}.md", raw, "BRAND_PROFILE")
    v = BrandVersion(
        owner_user_id=user.id,
        brand_profile_id=p.id,
        file_asset_id=asset.id,
        version_number=expected + 1,
        source_type=kind,
        status="approved" if approving else "draft",
        summary_json=s.model_dump(),
        confidence=h.confidence,
        content_sha256=sha256(raw).hexdigest(),
        created_by=user.id,
        approved_by=user.id if approving else None,
        approved_at=utc_now() if approving else None,
        analysis_job_id=job.id if job else None,
        prompt_version=job.prompt_version if job else None,
    )
    db.add(v)
    db.flush()
    if approving:
        p.current_approved_version_id = v.id
    audit(db, user, v, kind)
    db.expire(p, ["lock_version"])
    return v


def version_info(v):
    return dict(
        id=v.id,
        version_number=v.version_number,
        status=v.status,
        confidence=v.confidence,
        created_at=v.created_at,
        approved_at=v.approved_at,
        source_type=v.source_type,
    )
