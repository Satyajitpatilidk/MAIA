from __future__ import annotations

import re
from pathlib import Path

from app.core.config import Settings
from app.db.revision13.disposable_sqlserver import TEST_DATABASES
from app.db.revision13.base import (
    ALEMBIC_VERSION_TABLE,
    APPLICATION_TABLE_PREFIX,
    MISA_NAMING_CONVENTION,
    Revision13Base,
)
import app.db.revision13.models  # noqa: F401


ROOT = Path(__file__).resolve().parents[2]
OBSOLETE_BRANDING = re.compile(r"(?i)\bm[i]a(?:[_:-]|\b)|\bm[i]a.?web\b")


def test_revision13_schema_uses_misa_prefix_and_metadata_convention() -> None:
    assert APPLICATION_TABLE_PREFIX == "misa_"
    assert ALEMBIC_VERSION_TABLE == "misa_alembic_version"
    assert Revision13Base.metadata.naming_convention == MISA_NAMING_CONVENTION
    assert Revision13Base.metadata.tables
    assert all(name.startswith(APPLICATION_TABLE_PREFIX) for name in Revision13Base.metadata.tables)


def test_application_and_disposable_sqlserver_database_branding_is_misa() -> None:
    settings = Settings(_env_file=None, APP_SIGNING_SECRET="test-signing-secret-value-32-characters")
    assert settings.APP_NAME == "MISA"
    assert "APP_NAME=MISA" in (ROOT / ".env.example").read_text(encoding="utf-8")
    assert "<title>MISA</title>" in (ROOT / "frontend" / "src" / "index.html").read_text(encoding="utf-8")
    assert '"misa-web"' in (ROOT / "frontend" / "package.json").read_text(encoding="utf-8")
    assert TEST_DATABASES["TEST_SQLSERVER_URL"] == "misa_phase1_test_sqlserver"
    assert all(name.startswith("misa_") and name.casefold() != "misa" for name in TEST_DATABASES.values())


def test_no_obsolete_branding_remains_in_project_owned_source_or_docs() -> None:
    roots = (
        ROOT / "backend" / "app",
        ROOT / "backend" / "alembic_revision13",
        ROOT / "backend" / "scripts",
        ROOT / "backend" / "tests",
        ROOT / "frontend" / "src",
        ROOT / "frontend" / "angular.json",
        ROOT / "frontend" / "package.json",
        ROOT / "docs",
        ROOT / ".github" / "workflows",
        ROOT / ".env.example",
        ROOT / "README.md",
    )
    text_suffixes = {".py", ".sql", ".md", ".csv", ".ps1", ".yml", ".yaml", ".ts", ".html", ".scss", ".json", ".example"}
    matches: list[str] = []
    for root in roots:
        paths = root.rglob("*") if root.is_dir() else (root,)
        for path in paths:
            if not path.is_file() or path.suffix.casefold() not in text_suffixes:
                continue
            content = path.read_text(encoding="utf-8")
            if OBSOLETE_BRANDING.search(content):
                matches.append(str(path.relative_to(ROOT)))
    assert matches == []
