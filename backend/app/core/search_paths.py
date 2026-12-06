"""Where the search databases live (SPEC-P4.3, P4.5): shared by the core and the extension context."""
from __future__ import annotations

from pathlib import Path

from app.platform import Platform, current

SEARCH_DB = "search.db"     # filename index of every fixed drive (P4.1)
CONTENT_DB = "content.db"   # chunks + embeddings of the chosen folders (P4.3)


def search_db_path(platform: Platform | None = None) -> Path:
    return (platform or current()).ensure_dirs() / SEARCH_DB


def content_db_path(platform: Platform | None = None) -> Path:
    return (platform or current()).ensure_dirs() / CONTENT_DB
