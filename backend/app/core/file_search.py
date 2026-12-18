"""AgentOS wiring for filename search (SPEC-P4.5): `search.db` over every fixed drive, the live watcher, the first
scan and the P4.1b rescan job.

Desktop + scheduler only: on a server it would index the server's own disks.
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import threading
from collections.abc import AsyncIterator, Callable, Iterable
from dataclasses import dataclass, field
from typing import Any

import anyio

from app.collectors import ScheduledJob
from app.core.search_paths import search_db_path
from app.platform import Platform, current
from app.search import FileIndex, SearchFilters, SearchResult, discover_roots
from app.search.jobs import RESCAN_INTERVAL_S, RESCAN_JITTER_S, RESCAN_JOB_NAME, FullScanMarker, RescanJob
from app.search.watch import IndexWatcher

logger = logging.getLogger(__name__)

MARKER_FILE = "search-full-scan.txt"


@dataclass(slots=True)
class FileSearch:
    index: FileIndex
    marker: FullScanMarker
    first_scan: asyncio.Task[None] | None = None
    _cancel: threading.Event = field(default_factory=threading.Event)

    @property
    def scanning(self) -> bool:
        return self.first_scan is not None and not self.first_scan.done()

    async def search(self, query: str, limit: int = 50, filters: SearchFilters | None = None) -> list[SearchResult]:
        return await anyio.to_thread.run_sync(lambda: self.index.query(query, limit, filters))

    def status(self) -> dict[str, Any]:
        stats = self.index.stats()
        return {"files": stats.files, "folders": stats.dirs, "scanning": self.scanning,
                "roots": [{"path": r.path, "last_scan_at": r.last_scan_at} for r in self.index.roots()]}

    def job(self) -> ScheduledJob:
        return ScheduledJob(RESCAN_JOB_NAME, RescanJob(self.index, self.marker), RESCAN_INTERVAL_S, RESCAN_JITTER_S)

    def start_first_scan(self) -> None:
        """Indexes everything now when the index is empty (a new install), instead of after the rescan jitter."""
        if self.index.stats().files == 0 and self.first_scan is None:
            self.first_scan = asyncio.create_task(self._scan(), name="search-first-scan")

    async def _scan(self) -> None:
        try:
            report = await anyio.to_thread.run_sync(lambda: self.index.scan(cancel=self._cancel))
            logger.info("filename index: first scan saw %d files in %.0f s (%d errors)", report.files_seen,
                        report.elapsed, report.errors)
        except Exception:  # noqa: BLE001 - the rescan job retries later; the app keeps running
            logger.exception("filename index: first scan failed")

    async def stop_first_scan(self) -> None:
        self._cancel.set()  # the scan stops after the current folder
        if self.first_scan is not None:
            with contextlib.suppress(asyncio.CancelledError):
                await self.first_scan


@contextlib.asynccontextmanager
async def open_file_search(platform: Platform | None = None, *,
                           list_roots: Callable[[], Iterable[str]] | None = None,
                           watch: bool = True) -> AsyncIterator[FileSearch]:
    """Opens the index, registers the fixed drives once, starts the watcher and (if empty) the first scan."""
    platform = platform or current()
    db_path = await anyio.to_thread.run_sync(search_db_path, platform)
    index = await anyio.to_thread.run_sync(FileIndex, db_path)
    search = FileSearch(index, FullScanMarker(db_path.parent / MARKER_FILE))
    watcher = IndexWatcher(index) if watch else None
    watcher_start: asyncio.Task[None] | None = None
    try:
        await anyio.to_thread.run_sync(_register_roots, index, list_roots)
        if watcher is not None:
            # In the background: on Linux, inotify adds one watch per folder of the whole drive before start() returns,
            # which can take minutes and would hold up the app's startup (the shell gives up after 60 s).
            watcher_start = asyncio.create_task(anyio.to_thread.run_sync(watcher.start), name="search-watch-start")
        search.start_first_scan()
        yield search
    finally:
        await search.stop_first_scan()
        if watcher is not None:
            if watcher_start is not None:
                with contextlib.suppress(Exception):  # a failed start leaves nothing to stop but the observers
                    await watcher_start
            await anyio.to_thread.run_sync(watcher.stop)
        await anyio.to_thread.run_sync(index.close)


def _register_roots(index: FileIndex, list_roots: Callable[[], Iterable[str]] | None) -> None:
    if index.roots():
        return  # the user's roots are kept as they are (a removed drive stays removed)
    for root in discover_roots(list_roots):
        try:
            index.add_root(root)
        except ValueError as e:  # a drive that vanished between listing and adding
            logger.warning("filename index: skipped root %s: %s", root, e)
