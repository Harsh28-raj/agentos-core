"""`FileIndex`: the package's one entry point (roots, scan, rebuild, query). Everything external is injected."""
from __future__ import annotations

import logging
import os
import sqlite3
import threading
import time
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from . import db
from .denylist import DEFAULT_DENYLIST, DenyList
from .drives import is_within, normalize_root
from .query import QueryOptions, SearchResult, search, to_epoch
from .scanner import Progress, ProgressTracker, RootScan, RootScanner, ScanDir, ScannerContext
from .writer import BatchWriter, Op, WriterOptions, WriterStats

logger = logging.getLogger(__name__)


class ScanBusy(RuntimeError):
    """A scan, rebuild or root removal is already running on this index."""


@dataclass(frozen=True, slots=True)
class IndexOptions:
    """Bounds and timing for the index writer, parallel scanner, and query engine."""

    batch_rows: int = 5000
    flush_seconds: float = 1.0
    max_workers: int = 8
    query_cap: int = 500
    query_budget_s: float = 0.04


@dataclass(frozen=True, slots=True)
class IndexEnvironment:
    """External services used by the index, replaceable in tests."""

    deny: DenyList = DEFAULT_DENYLIST
    clock: Callable[[], float] = time.time
    scandir: ScanDir = os.scandir


@dataclass(frozen=True, slots=True)
class SearchFilters:
    """Optional restrictions applied to filename search results."""

    ext: str | Iterable[str] | None = None
    modified_after: datetime | float | None = None
    modified_before: datetime | float | None = None  # exclusive (SPEC-P4.4)
    root: int | str | None = None


@dataclass(frozen=True, slots=True)
class Root:
    id: int
    path: str
    added_at: float
    last_scan_at: float | None
    last_scan_seconds: float | None
    last_scan_errors: int | None


@dataclass(frozen=True, slots=True)
class ScanReport:
    roots: tuple[RootScan, ...]
    files_seen: int
    dirs_scanned: int
    dirs_skipped: int
    errors: int
    upserted: int
    deleted: int
    elapsed: float
    cancelled: bool


@dataclass(frozen=True, slots=True)
class IndexStats:
    files: int
    dirs: int
    roots: int


@dataclass(frozen=True, slots=True)
class _ScanPlan:
    targets: Sequence[Root]
    full: bool
    progress: Callable[[Progress], None] | None
    cancel: threading.Event
    progress_interval: float


@dataclass(frozen=True, slots=True)
class _RootScanTask:
    root: Root
    writer: BatchWriter
    tracker: ProgressTracker
    full: bool
    should_stop: Callable[[], bool]


class FileIndex:
    """Filename + path index in its own SQLite file. Thread-safe: queries use one connection per calling thread;
    scans, rebuilds and root removal are serialized (a second one raises `ScanBusy`)."""

    def __init__(self, db_path: str | os.PathLike[str], *, environment: IndexEnvironment | None = None,
                 options: IndexOptions | None = None) -> None:
        options = options or IndexOptions()
        environment = environment or IndexEnvironment()
        self._path = Path(db_path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._deny, self._clock, self._scandir = environment.deny, environment.clock, environment.scandir
        self._batch_rows, self._flush_seconds = options.batch_rows, options.flush_seconds
        self._max_workers, self._query_cap = max(1, options.max_workers), options.query_cap
        self._query_budget_s = options.query_budget_s
        self._local = threading.local()
        self._conns: list[sqlite3.Connection] = []
        self._conns_lock = threading.Lock()
        self._scan_lock = threading.Lock()
        conn = self._conn()
        db.require_trigram(conn)
        db.migrate(conn)

    # connections -------------------------------------------------------------------------------------------------
    def _open(self) -> sqlite3.Connection:
        conn = db.connect(self._path)
        with self._conns_lock:
            self._conns.append(conn)
        return conn

    def _conn(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = self._local.conn = self._open()
        return conn

    def close(self) -> None:
        """`PRAGMA optimize`, then closes every connection this index opened. Call on app shutdown."""
        with self._conns_lock:
            conns, self._conns = self._conns, []
        for i, conn in enumerate(conns):
            try:
                if i == 0:
                    conn.execute("PRAGMA optimize")
            except sqlite3.Error as e:
                logger.warning(f"search.db PRAGMA optimize failed: {e}")
            conn.close()
        self._local = threading.local()

    def __enter__(self) -> FileIndex:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    # roots -------------------------------------------------------------------------------------------------------
    def add_root(self, path: str | os.PathLike[str]) -> Root:
        """Registers a folder or drive to index (scan it with `scan()`). Raises ValueError if it is not an existing
        directory or overlaps a registered root; returns the existing root if it is already registered."""
        norm = normalize_root(os.fspath(path))
        if not os.path.isdir(norm):
            raise ValueError(f"not a directory: {norm}")
        for root in self.roots():
            if os.path.normcase(root.path) == os.path.normcase(norm):
                return root
            if is_within(root.path, norm) or is_within(norm, root.path):
                raise ValueError(f"{norm} overlaps the indexed root {root.path}")
        conn = self._conn()
        conn.execute("INSERT INTO roots (path, added_at) VALUES (?, ?)", (norm, self._clock()))
        return self._root(norm)

    def roots(self) -> list[Root]:
        rows = self._conn().execute(
            "SELECT id, path, added_at, last_scan_at, last_scan_seconds, last_scan_errors FROM roots ORDER BY path")
        return [Root(*row) for row in rows]

    def _root(self, root: int | str) -> Root:
        for r in self.roots():
            if r.id == root or (isinstance(root, str) and os.path.normcase(r.path) == os.path.normcase(
                    normalize_root(root))):
                return r
        raise ValueError(f"unknown search root: {root}")

    def remove_root(self, root: int | str) -> None:
        """Unregisters a root and deletes its rows. Raises ValueError for an unknown root, ScanBusy during a scan."""
        target = self._root(root)
        with self._exclusive():
            conn = self._conn()
            conn.execute("BEGIN IMMEDIATE")
            try:
                conn.execute("DELETE FROM roots WHERE id = ?", (target.id,))  # cascades to files and dir_state
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise

    # scanning ----------------------------------------------------------------------------------------------------
    def _exclusive(self) -> _Exclusive:
        return _Exclusive(self._scan_lock)

    def scan(self, roots: Iterable[int | str] | None = None, *,
             progress: Callable[[Progress], None] | None = None, cancel: threading.Event | None = None,
             progress_interval: float = 0.5) -> ScanReport:
        """Indexes the given roots (default: all), one thread per root, blocking until done or cancelled.

        Incremental: unchanged directories are not re-listed.
        Run it off the event loop (`anyio.to_thread`). Raises ScanBusy if another scan is running."""
        return self._locked_scan(roots, False, progress, cancel, progress_interval)

    def full_scan(self, roots: Iterable[int | str] | None = None, *,
                  progress: Callable[[Progress], None] | None = None, cancel: threading.Event | None = None,
                  progress_interval: float = 0.5) -> ScanReport:
        """Re-list every directory in the selected roots, including unchanged directories."""
        return self._locked_scan(roots, True, progress, cancel, progress_interval)

    def _locked_scan(self, roots: Iterable[int | str] | None, full: bool, progress: Callable[[Progress], None] | None,
                     cancel: threading.Event | None, progress_interval: float) -> ScanReport:
        with self._exclusive():
            targets = [self._root(r) for r in roots] if roots is not None else self.roots()
            return self._scan(_ScanPlan(targets, full, progress, cancel or threading.Event(), progress_interval))

    def rebuild(self, *, progress: Callable[[Progress], None] | None = None, cancel: threading.Event | None = None,
                progress_interval: float = 0.5) -> ScanReport:
        """Drops every indexed row and scans all roots from scratch (after a deny-list change, or a corrupt index)."""
        with self._exclusive():
            db.wipe_files(self._conn())
            return self._scan(_ScanPlan(self.roots(), True, progress, cancel or threading.Event(), progress_interval))

    def _scan(self, plan: _ScanPlan) -> ScanReport:
        tracker = ProgressTracker(plan.progress, plan.progress_interval)
        abort = threading.Event()
        writer = self._new_writer()
        writer.start()
        results: list[RootScan] = []
        try:
            if plan.targets:
                with ThreadPoolExecutor(max_workers=min(len(plan.targets), self._max_workers),
                                        thread_name_prefix="search-scan") as pool:
                    futures = [pool.submit(self._scan_root, _RootScanTask(
                        root, writer, tracker, plan.full, lambda: plan.cancel.is_set() or abort.is_set()))
                        for root in plan.targets]
                    try:
                        results = [f.result() for f in futures]
                    except BaseException:
                        abort.set()
                        raise
        finally:
            writer.close()
        final = tracker.finish()
        return ScanReport(
            roots=tuple(results), files_seen=final.files_seen, dirs_scanned=final.dirs_scanned,
            dirs_skipped=final.dirs_skipped, errors=final.errors, upserted=writer.stats.upserted,
            deleted=writer.stats.deleted, elapsed=final.elapsed, cancelled=any(r.cancelled for r in results))

    def _new_writer(self) -> BatchWriter:
        options = WriterOptions(batch_rows=self._batch_rows, flush_seconds=self._flush_seconds)
        return BatchWriter(lambda: db.connect(self._path), sep=os.sep, options=options)

    def apply(self, ops: Sequence[Op]) -> WriterStats:
        """Writes ordered writer operations outside a scan (the live watcher, SPEC-P4.1b) through the same single
        writer and scan lock as `scan()`. Raises ScanBusy while a scan, rebuild or root removal runs: the caller keeps
        its changes and retries after it."""
        with self._exclusive():
            writer = self._new_writer()
            writer.start()
            try:
                writer.put(ops)
            finally:
                writer.close()
        return writer.stats

    def _scan_root(self, task: _RootScanTask) -> RootScan:
        reader = db.connect(self._path)
        try:
            context = ScannerContext(root_id=task.root.id, root_path=task.root.path, reader=reader, send=task.writer.put,
                                     deny=self._deny, scandir=self._scandir, clock=self._clock, full=task.full,
                                     should_stop=task.should_stop, tracker=task.tracker)
            return RootScanner(context).run()
        finally:
            reader.close()

    # reading -----------------------------------------------------------------------------------------------------
    def query(self, text: str, limit: int = 10, filters: SearchFilters | None = None) -> list[SearchResult]:
        """Ranked paths whose name or path contains every word of `text` (case-insensitive). 1-2 character queries
        match name prefixes. `ext`: "pdf" or ["pdf", "docx"]; `modified_after` / `modified_before` (exclusive):
        datetime or epoch seconds. Empty text with a filter lists the newest matches (SPEC-P4.4)."""
        filters = filters or SearchFilters()
        exts = [filters.ext] if isinstance(filters.ext, str) else filters.ext
        root_id = self._root(filters.root).id if filters.root is not None else None
        options = QueryOptions(limit=limit, ext=exts, modified_after=to_epoch(filters.modified_after),
                               modified_before=to_epoch(filters.modified_before), root_id=root_id,
                               cap=self._query_cap, budget_s=self._query_budget_s)
        return search(self._conn(), text, options)

    def stats(self) -> IndexStats:
        conn = self._conn()
        files, dirs = conn.execute(
            "SELECT COALESCE(SUM(is_dir = 0), 0), COALESCE(SUM(is_dir = 1), 0) FROM files").fetchone()
        (roots,) = conn.execute("SELECT COUNT(*) FROM roots").fetchone()
        return IndexStats(files=files, dirs=dirs, roots=roots)


class _Exclusive:
    """Non-blocking hold of the scan lock: a second scan fails fast instead of queueing behind a long one."""

    def __init__(self, lock: threading.Lock) -> None:
        self._lock = lock

    def __enter__(self) -> None:
        if not self._lock.acquire(blocking=False):
            raise ScanBusy("the search index is already being updated")

    def __exit__(self, *_exc: object) -> None:
        self._lock.release()
