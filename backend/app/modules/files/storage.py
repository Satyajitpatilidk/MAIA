"""Private file-storage interface and local development implementation."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from app.core.config import ROOT_DIR, get_settings


class FileStorage(Protocol):
    def save_bytes(self, storage_key: str, content: bytes) -> Path: ...

    def resolve(self, storage_key: str) -> Path: ...

    def delete(self, storage_key: str) -> None: ...


class LocalPrivateFileStorage:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def resolve(self, storage_key: str) -> Path:
        target = (self.root / storage_key).resolve()
        if self.root not in target.parents:
            raise ValueError("Invalid private storage key")
        return target

    def save_bytes(self, storage_key: str, content: bytes) -> Path:
        target = self.resolve(storage_key)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(content)
        return target

    def delete(self, storage_key: str) -> None:
        target = self.resolve(storage_key)
        target.unlink(missing_ok=True)


def storage_root() -> Path:
    configured = Path(get_settings().STORAGE_LOCAL_DIR).expanduser()
    path = configured if configured.is_absolute() else ROOT_DIR / "backend" / configured
    return path.resolve()


def get_file_storage() -> FileStorage:
    return LocalPrivateFileStorage(storage_root())
