"""Owner-scoped permanent local file storage and bounded text extraction."""
from __future__ import annotations

import hashlib
import io
import re
import uuid
from datetime import timezone
from html.parser import HTMLParser
from pathlib import Path

from fastapi import HTTPException, UploadFile

from app.core.config import get_settings
from app.db.revision13.base import utc_now
from app.db.revision13.models import CompanyDocument, CompanyContext, FileAsset, UserAccount
from app.modules.files.storage import get_file_storage, storage_root as configured_storage_root
from sqlalchemy.orm import Session

MAX_DOCUMENT_BYTES = 25 * 1024 * 1024
SUPPORTED_EXTENSIONS = {".txt", ".md", ".csv", ".pdf", ".docx"}


def storage_root() -> Path:
    path = configured_storage_root()
    path.mkdir(parents=True, exist_ok=True)
    return path


def _safe_filename(filename: str | None) -> tuple[str, str]:
    normalized = (filename or "upload").replace("\\", "/").split("/")[-1]
    normalized = re.sub(r"[^A-Za-z0-9._() -]", "_", normalized).strip(" .")[:300]
    if not normalized:
        normalized = "upload.txt"
    extension = Path(normalized).suffix.casefold()
    if extension not in SUPPORTED_EXTENSIONS:
        raise HTTPException(status_code=415, detail="Supported document types: TXT, Markdown, CSV, PDF and DOCX")
    return normalized, extension


async def save_company_document(
    db: Session,
    *,
    actor: UserAccount,
    context: CompanyContext,
    upload: UploadFile,
) -> tuple[FileAsset, CompanyDocument]:
    filename, extension = _safe_filename(upload.filename)
    max_bytes = get_settings().FILE_MAX_UPLOAD_BYTES
    content = await upload.read(max_bytes + 1)
    if not content:
        raise HTTPException(status_code=422, detail="Uploaded document is empty")
    if len(content) > max_bytes:
        raise HTTPException(status_code=413, detail="Document exceeds the configured upload limit")
    if extension == ".pdf" and not content.startswith(b"%PDF-"):
        raise HTTPException(status_code=415, detail="The uploaded file is not a valid PDF")
    now = utc_now()
    batch = now.strftime("%Y%m%dT%H%M%S%fZ")
    asset_id = uuid.uuid4()
    relative = Path(str(actor.id)) / batch / "permanent" / f"{asset_id.hex}{extension}"
    storage_key = relative.as_posix()
    storage = get_file_storage()
    storage.save_bytes(storage_key, content)
    asset = FileAsset(
        id=asset_id,
        owner_user_id=actor.id,
        company_context_id=context.id,
        category="COMPANY_DOCUMENT",
        original_filename=filename,
        content_type=upload.content_type,
        size_bytes=len(content),
        storage_key=storage_key,
        created_at=now,
    )
    document = CompanyDocument(
        file_asset_id=asset.id,
        owner_user_id=actor.id,
        company_context_id=context.id,
        processing_status="READY",
        content_sha256=hashlib.sha256(content).hexdigest(),
        created_at=now,
    )
    try:
        db.add(asset)
        db.flush()
        db.add(document)
        db.flush()
        return asset, document
    except Exception:
        storage.delete(storage_key)
        raise


def file_path(asset: FileAsset) -> Path:
    try:
        return get_file_storage().resolve(asset.storage_key)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Document not found") from exc


def extract_document_text(asset: FileAsset) -> str:
    path = file_path(asset)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Stored document bytes are unavailable")
    suffix = Path(asset.original_filename).suffix.casefold()
    try:
        if suffix in {".txt", ".md", ".csv"}:
            return path.read_text(encoding="utf-8-sig")[:200000]
        if suffix == ".pdf":
            from pypdf import PdfReader
            reader = PdfReader(str(path), strict=True)
            return "\n".join(page.extract_text() or "" for page in reader.pages)[:200000]
        if suffix == ".docx":
            from docx import Document
            doc = Document(str(path))
            content = [p.text for p in doc.paragraphs]
            for table in doc.tables:
                content.extend(" | ".join(cell.text for cell in row.cells) for row in table.rows)
            return "\n".join(content)[:200000]
    except Exception as exc:
        raise HTTPException(status_code=422, detail="The stored document could not be read") from exc
    raise HTTPException(status_code=415, detail="Unsupported document type")


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip_depth = 0

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag.casefold() in {"script", "style", "noscript", "svg"}:
            self.skip_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag.casefold() in {"script", "style", "noscript", "svg"} and self.skip_depth:
            self.skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if not self.skip_depth and data.strip():
            self.parts.append(data.strip())


def parse_website_html(source: str) -> tuple[str | None, str]:
    title_match = re.search(r"<title[^>]*>(.*?)</title\s*>", source, flags=re.I | re.S)
    title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", title_match.group(1))).strip() if title_match else None
    parser = _TextExtractor()
    parser.feed(source[:1000000])
    return title[:500] if title else None, "\n".join(parser.parts)[:200000]
