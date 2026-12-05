"""File search, part 1 (SPEC-P4.1): a filename + path index of whole drives in its own SQLite file (`search.db`),
FTS5 trigram for substring matches, a parallel `os.scandir` scanner with incremental rescans, and a ranked query API.

Self-contained package (D-33): imports only itself and the standard library (tests/test_package_boundaries.py). The
host app injects everything: the search.db path, the deny-list, the clock and the drive listing. Wiring into the app
(scheduler job, extension, UI) is P4.1b / P4.5.

    index = FileIndex(data_dir / "search.db")
    for drive in discover_roots():
        index.add_root(drive)
    index.scan(progress=print)            # blocking: run it in a worker thread
    index.query("invoice", filters=SearchFilters(ext="pdf"))
"""
from __future__ import annotations

from .db import SCHEMA_VERSION, SchemaTooNew, SearchUnavailable
from .denylist import DEFAULT_DENYLIST, DenyList
from .drives import discover_roots
from .index import FileIndex, IndexEnvironment, IndexOptions, IndexStats, Root, ScanBusy, ScanReport, SearchFilters
from .query import SearchResult
from .scanner import Progress, RootScan

__all__ = [
    "DEFAULT_DENYLIST", "SCHEMA_VERSION", "DenyList", "FileIndex", "IndexEnvironment", "IndexOptions", "IndexStats",
    "Progress", "Root", "RootScan", "ScanBusy", "ScanReport", "SchemaTooNew", "SearchFilters", "SearchResult",
    "SearchUnavailable", "discover_roots",
]
