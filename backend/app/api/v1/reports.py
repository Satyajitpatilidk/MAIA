"""Owner-scoped reports and private Files & Downloads APIs."""

from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.deps import CurrentUserAccount, require_feature
from app.api.v1.report_schemas import (
    ReportCreateRequest,
    ReportType,
    ReportVersionCreateRequest,
)
from app.db.revision13.models import FileAsset, ReportVersionFile, UserAccount
from app.db.session import get_db
from app.modules.reports.service import (
    create_report,
    create_report_version,
    download_file_response,
    get_file_asset,
    get_report,
    get_report_version,
    list_files,
    list_reports,
    preview_file,
    serialize_file,
    serialize_report_options,
)


router = APIRouter(prefix="/api/v1", tags=["Reports and Files"])


@router.get("/reports/options", dependencies=[Depends(require_feature("reports", "read"))])
def report_options(
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict:
    return serialize_report_options(db, actor)


@router.get("/reports", dependencies=[Depends(require_feature("reports", "read"))])
def reports_list(
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
    search: str | None = Query(default=None, max_length=200),
    report_type: ReportType | None = None,
    status_filter: Literal["GENERATING", "READY", "FAILED"] | None = Query(default=None, alias="status"),
    sort_by: Literal["created_at", "updated_at", "title", "report_type", "status"] = "updated_at",
    sort_order: Literal["asc", "desc"] = "desc",
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> dict:
    return list_reports(
        db,
        actor,
        search=search,
        report_type=report_type,
        status_filter=status_filter,
        sort_by=sort_by,
        sort_order=sort_order,
        limit=limit,
        offset=offset,
    )


@router.post("/reports", status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_feature("reports", "read")), Depends(require_feature("reports", "create"))])
def report_create(
    body: ReportCreateRequest,
    background_tasks: BackgroundTasks,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict:
    return create_report(db, actor, body, background_tasks)


@router.get("/reports/{report_id}", dependencies=[Depends(require_feature("reports", "read"))])
def report_detail(
    report_id: uuid.UUID,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict:
    return get_report(db, actor, report_id)


@router.post("/reports/{report_id}/versions", status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_feature("reports", "read")), Depends(require_feature("reports", "create"))])
def report_new_version(
    report_id: uuid.UUID,
    body: ReportVersionCreateRequest,
    background_tasks: BackgroundTasks,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict:
    return create_report_version(db, actor, report_id, body, background_tasks)


@router.get("/reports/{report_id}/versions/{version_id}/preview", dependencies=[Depends(require_feature("reports", "read"))])
def report_version_preview(
    report_id: uuid.UUID,
    version_id: uuid.UUID,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict:
    report, version = get_report_version(db, actor, report_id, version_id)
    return {
        "report_id": str(report.id),
        "version_id": str(version.id),
        "version_number": version.version_number,
        "status": version.status,
        "content": version.content,
        "files": _version_files(db, actor, version.id),
    }


def _version_files(
    db: Session,
    actor: UserAccount,
    version_id: uuid.UUID,
) -> list[dict]:
    rows = db.execute(
        select(ReportVersionFile, FileAsset)
        .join(FileAsset, FileAsset.id == ReportVersionFile.file_asset_id)
        .where(
            ReportVersionFile.owner_user_id == actor.id,
            ReportVersionFile.report_version_id == version_id,
            FileAsset.owner_user_id == actor.id,
        )
    ).all()
    return [serialize_file(asset, version_file) for version_file, asset in rows]


@router.get("/files", dependencies=[Depends(require_feature("files", "read"))])
def files_list(
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
    search: str | None = Query(default=None, max_length=200),
    category: Literal["COMPANY_DOCUMENT", "GENERATED_REPORT"] | None = None,
    sort_by: Literal["created_at", "filename", "category"] = "created_at",
    sort_order: Literal["asc", "desc"] = "desc",
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> dict:
    return list_files(
        db,
        actor,
        search=search,
        category=category,
        sort_by=sort_by,
        sort_order=sort_order,
        limit=limit,
        offset=offset,
    )


@router.get("/files/{file_id}", dependencies=[Depends(require_feature("files", "read"))])
def file_detail(
    file_id: uuid.UUID,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict:
    asset = get_file_asset(db, actor, file_id)
    return {"file": serialize_file(asset)}


@router.get("/files/{file_id}/preview", dependencies=[Depends(require_feature("files", "read"))])
def file_preview(
    file_id: uuid.UUID,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
) -> dict:
    return preview_file(db, actor, file_id)


@router.get("/files/{file_id}/download", dependencies=[Depends(require_feature("files", "read")), Depends(require_feature("files", "download"))])
def file_download(
    file_id: uuid.UUID,
    actor: CurrentUserAccount,
    db: Session = Depends(get_db),
):
    return download_file_response(db, actor, file_id)
