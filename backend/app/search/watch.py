"""Live filename-index updates (SPEC-P4.1b): one watchdog observer per root turns file system events into writer ops.

Events only mark paths dirty. After a debounce window the dirty paths are reconciled with what is on disk *now*
(missing → DELETE_TREE, file → UPSERT, folder → UPSERT + walk of its subtree), so bursts coalesce, event order does not
matter and changes held back during a scan are still correct when applied after it. Lost events (watchdog
`EventsLostEvent`), a full buffer, a too-large new folder or a dead observer fall back to an incremental scan of that
root. Writes go through `FileIndex.apply()`, i.e. the same single writer and scan lock as `FileIndex.scan()`.

Self-contained (D-33): stdlib + watchdog. The host creates one `IndexWatcher` per `FileIndex` (P4.5).
"""
from __future__ import annotations

import logging
import os
import stat
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol

from watchdog.events import EVENT_TYPE_EVENTS_LOST, EVENT_TYPE_MOVED, FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer
from watchdog.observers.api import BaseObserver

from .denylist import DEFAULT_DENYLIST, DenyList
from .index import Root, ScanBusy, ScanReport
from .scanner import _descendable, _ext, _storable
from .writer import DELETE_TREE, UPSERT, Op, WriterFailed, WriterStats

logger = logging.getLogger(__name__)

# watchdog's emitters hand events over once per read timeout (default 1 s): 0.2 s cuts event→row from ~1.5 s to ~0.75 s
# for 5 wake-ups/s per root (measured, SPEC-P4.1b).
EMITTER_TIMEOUT_S = 0.2
_IGNORED_EVENTS = frozenset({"opened", "closed", "closed_no_write", "attrib"})  # no change to name/size/mtime


@dataclass(frozen=True, slots=True)
class WatchOptions:
    debounce_s: float = 0.5  # events within this window after the first one are applied together
    max_pending: int = 10_000  # distinct dirty paths held in memory; more → rescan that root instead
    walk_limit: int = 20_000  # entries walked for one new/moved-in folder; more → rescan that root instead
    retry_s: float = 1.0  # wait after ScanBusy / a failed write before trying again
    health_check_s: float = 5.0  # how often dead observers are detected and replaced


@dataclass(slots=True)
class WatchStats:
    events: int = 0
    flushes: int = 0
    ops: int = 0
    rescans: int = 0
    last_flush_ms: float = 0.0


class Indexable(Protocol):
    """The part of `FileIndex` the watcher uses."""

    def roots(self) -> list[Root]: ...
    def apply(self, ops: Sequence[Op]) -> WriterStats: ...
    def scan(self, roots: Sequence[int] | None = None, *, cancel: threading.Event | None = None) -> ScanReport: ...


def relative_parts(root: str, path: str) -> list[str] | None:
    """Components of `path` below `root` ([] for the root itself), None when outside it."""
    prefix = root.rstrip(os.sep) + os.sep
    if os.path.normcase(path).rstrip(os.sep) == os.path.normcase(root).rstrip(os.sep):
        return []
    if not os.path.normcase(path).startswith(os.path.normcase(prefix)):
        return None
    return [p for p in path[len(prefix):].split(os.sep) if p]


def is_denied(deny: DenyList, root: str, parts: list[str], *, is_dir: bool) -> bool:
    """True when the entry or any folder between it and the root is on the deny-list."""
    path = root.rstrip(os.sep)
    for i, name in enumerate(parts):
        path = path + os.sep + name
        last = i == len(parts) - 1
        if (deny.skip_file(name) if last and not is_dir else deny.skip_dir(name, path)):
            return True
    return False


class PendingChanges:
    """Thread-safe, bounded set of dirty paths per root plus roots that need a rescan."""

    def __init__(self, max_pending: int) -> None:
        self._max = max_pending
        self._paths: dict[str, int] = {}  # path → root id, insertion-ordered
        self._rescan: set[int] = set()
        self._first_at: float | None = None
        self.changed = threading.Condition()

    def add(self, root_id: int, root: str, parts: list[str]) -> None:
        path = root.rstrip(os.sep) + os.sep + os.sep.join(parts)
        with self.changed:
            ancestor = root.rstrip(os.sep)
            for name in parts[:-1]:  # an ancestor already dirty is reconciled with its whole subtree
                ancestor += os.sep + name
                if ancestor in self._paths:
                    return
            if path not in self._paths and len(self._paths) >= self._max:
                logger.warning("search watcher: more than %d pending changes; rescanning %s", self._max, root)
                self._drop_root(root_id)
                self._rescan.add(root_id)
            else:
                self._paths[path] = root_id
            self._mark()

    def request_rescan(self, root_id: int) -> None:
        with self.changed:
            self._rescan.add(root_id)
            self._mark()

    def _drop_root(self, root_id: int) -> None:
        self._paths = {p: r for p, r in self._paths.items() if r != root_id}

    def _mark(self) -> None:
        if self._first_at is None:
            self._first_at = time.monotonic()
        self.changed.notify_all()

    def wait(self, deadline: float, stop: threading.Event) -> None:
        """Blocks until something is pending, `stop` is set or `deadline` (monotonic) passes."""
        with self.changed:
            while not stop.is_set() and self._first_at is None and time.monotonic() < deadline:
                self.changed.wait(max(0.0, deadline - time.monotonic()))

    def first_at(self) -> float | None:
        with self.changed:
            return self._first_at

    def drain(self) -> tuple[dict[str, int], set[int]]:
        with self.changed:
            paths, rescans = self._paths, self._rescan
            self._paths, self._rescan, self._first_at = {}, set(), None
            return paths, rescans

    def restore(self, paths: dict[str, int], rescans: set[int]) -> None:
        """Puts back changes that could not be written yet (newer marks win, the bound still holds)."""
        with self.changed:
            for path, root_id in paths.items():
                if len(self._paths) < self._max:
                    self._paths.setdefault(path, root_id)
                else:
                    self._rescan.add(root_id)
            self._rescan |= rescans
            if self._paths or self._rescan:
                self._mark()


class TooLarge(Exception):
    """A walk went past `walk_limit`: rescan the root instead."""


class ChangePlanner:
    """Turns dirty paths of one root into ordered writer ops by looking at the disk now."""

    def __init__(self, root: Root, deny: DenyList, walk_limit: int) -> None:
        self._root, self._deny, self._walk_limit = root, deny, walk_limit
        self.ops: list[Op] = []
        self._upserted: set[str] = set()
        self._walked = 0

    def plan(self, paths: Sequence[str]) -> list[Op]:
        covered: list[str] = []  # deleted or walked subtrees: their descendants are already handled
        for path in sorted(paths, key=lambda p: (p.count(os.sep), p)):
            if any(path.startswith(c.rstrip(os.sep) + os.sep) for c in covered):
                continue
            if self._reconcile(path):
                covered.append(path)
        return self.ops

    def _reconcile(self, path: str) -> bool:
        """Returns True when the whole subtree below `path` was handled."""
        parts = relative_parts(self._root.path, path)
        if not parts:
            return False
        try:
            st = os.lstat(path)
        except (FileNotFoundError, NotADirectoryError):
            self.ops.append((DELETE_TREE, (path,)))
            return True
        except OSError:
            return False
        is_dir = stat.S_ISDIR(st.st_mode)
        if not _storable(parts[-1]) or is_denied(self._deny, self._root.path, parts, is_dir=is_dir):
            return True
        if not self._upsert_ancestors(parts):
            return False
        self._upsert(path, st)
        if is_dir and _descendable(st):
            self._walk(path)
            return True
        return False

    def _upsert_ancestors(self, parts: list[str]) -> bool:
        """Parents first, so `parent_id` links are right even when the scan has not reached them yet."""
        path = self._root.path.rstrip(os.sep)
        for name in parts[:-1]:
            path += os.sep + name
            if path in self._upserted:
                continue
            try:
                self._upsert(path, os.lstat(path))
            except OSError:  # vanished meanwhile: its own delete event follows
                return False
        return True

    def _upsert(self, path: str, st: os.stat_result) -> None:
        parent, name = os.path.split(path)
        is_dir = stat.S_ISDIR(st.st_mode)
        self.ops.append((UPSERT, (self._root.id, parent, name, "" if is_dir else _ext(name), path,
                                  0 if is_dir else st.st_size, st.st_mtime_ns, int(is_dir))))
        self._upserted.add(path)

    def _walk(self, top: str) -> None:
        stack = [top]
        while stack:
            folder = stack.pop()
            try:
                with os.scandir(folder) as it:
                    entries = list(it)
            except OSError:
                continue
            self._walked += len(entries)
            if self._walked > self._walk_limit:
                raise TooLarge(top)
            for entry in entries:
                if not _storable(entry.name):
                    continue
                try:
                    st = entry.stat(follow_symlinks=False)
                except OSError:
                    continue
                is_dir = stat.S_ISDIR(st.st_mode)
                if self._deny.skip_dir(entry.name, entry.path) if is_dir else self._deny.skip_file(entry.name):
                    continue
                self._upsert(entry.path, st)
                if is_dir and _descendable(st):
                    stack.append(entry.path)


def _default_observer() -> BaseObserver:
    return Observer(timeout=EMITTER_TIMEOUT_S)


class _RootHandler(FileSystemEventHandler):
    """Runs on the observer thread: filters and records events, never touches the disk or the database."""

    def __init__(self, root: Root, deny: DenyList, pending: PendingChanges, stats: WatchStats) -> None:
        self._root, self._deny, self._pending, self._stats = root, deny, pending, stats

    def dispatch(self, event: FileSystemEvent) -> None:
        self._stats.events += 1
        if event.event_type == EVENT_TYPE_EVENTS_LOST:
            logger.warning("search watcher lost events under %s; rescanning it", self._root.path)
            self._pending.request_rescan(self._root.id)
            return
        if event.event_type in _IGNORED_EVENTS or (event.is_directory and event.event_type == "modified"):
            return  # a folder's own mtime changes with every child event; the children are reported themselves
        self._mark(event.src_path, event.is_directory)
        if event.event_type == EVENT_TYPE_MOVED:
            self._mark(event.dest_path, event.is_directory)

    def _mark(self, raw: bytes | str, is_dir: bool) -> None:
        path = os.fsdecode(raw)
        parts = relative_parts(self._root.path, path)
        if parts and not is_denied(self._deny, self._root.path, parts, is_dir=is_dir):
            self._pending.add(self._root.id, self._root.path, parts)


class IndexWatcher:
    """Keeps a `FileIndex` current between scans. `start()`/`stop()` are idempotent; `stop()` joins every thread."""

    def __init__(self, index: Indexable, *, deny: DenyList = DEFAULT_DENYLIST, options: WatchOptions | None = None,
                 observer_factory: Callable[[], BaseObserver] | None = None) -> None:
        self._index, self._deny = index, deny
        self._options = options or WatchOptions()
        self._new_observer = observer_factory or _default_observer
        self._pending = PendingChanges(self._options.max_pending)
        self._observers: dict[int, tuple[Root, BaseObserver]] = {}
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.stats = WatchStats()

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        with self._lock:
            if self.is_running:
                return
            self._stop.clear()
            self.sync_roots()
            self._thread = threading.Thread(target=self._run, name="search-watch", daemon=True)
            self._thread.start()

    def stop(self, timeout_s: float = 10.0) -> None:
        with self._lock:
            self._stop.set()
            with self._pending.changed:
                self._pending.changed.notify_all()
            if self._thread is not None:
                self._thread.join(timeout_s)
                self._thread = None
            for root_id in list(self._observers):
                self._unwatch(root_id)

    def sync_roots(self) -> None:
        """Watches roots added to the index since the last call and stops watching removed ones (P4.5 calls it
        after `add_root` / `remove_root`)."""
        roots = {r.id: r for r in self._index.roots()}
        for root_id in set(self._observers) - set(roots):
            self._unwatch(root_id)
        for root in roots.values():
            if root.id not in self._observers:
                self._watch(root)

    # observers ---------------------------------------------------------------------------------------------------
    def _watch(self, root: Root) -> None:
        observer = self._new_observer()
        try:
            observer.schedule(_RootHandler(root, self._deny, self._pending, self.stats), root.path, recursive=True)
            observer.start()
        except OSError as e:  # missing drive or folder: the next health check tries again
            logger.warning("search watcher cannot watch %s: %s", root.path, e.__class__.__name__)
        self._observers[root.id] = (root, observer)

    def _unwatch(self, root_id: int) -> None:
        _, observer = self._observers.pop(root_id)
        if observer.is_alive():
            observer.stop()
            observer.join()

    def _replace_dead_observers(self) -> None:
        for root_id, (root, observer) in list(self._observers.items()):
            if observer.is_alive() and all(e.is_alive() for e in observer.emitters):
                continue
            logger.warning("search watcher for %s stopped; restarting it and rescanning", root.path)
            self._unwatch(root_id)
            self._watch(root)
            self._pending.request_rescan(root_id)

    # flush loop --------------------------------------------------------------------------------------------------
    def _run(self) -> None:
        next_health = time.monotonic() + self._options.health_check_s
        while not self._stop.is_set():
            self._wait_for_window(next_health)
            if self._stop.is_set():
                return
            if time.monotonic() >= next_health:
                self._replace_dead_observers()
                next_health = time.monotonic() + self._options.health_check_s
            if self._pending.first_at() is not None and not self._flush():
                self._stop.wait(self._options.retry_s)

    def _wait_for_window(self, deadline: float) -> None:
        """Sleeps until `debounce_s` after the first pending change (or the next health check)."""
        self._pending.wait(deadline, self._stop)
        first = self._pending.first_at()
        if first is not None:
            self._stop.wait(max(0.0, first + self._options.debounce_s - time.monotonic()))

    def _flush(self) -> bool:
        """Applies pending changes; False when they were put back for a retry."""
        paths, rescans = self._pending.drain()
        started = time.perf_counter()
        roots = {root_id: root for root_id, (root, _) in self._observers.items()}
        by_root: dict[int, list[str]] = {}
        for path, root_id in paths.items():
            by_root.setdefault(root_id, []).append(path)
        failed_paths: dict[str, int] = {}
        for root_id in list(rescans):
            if root_id not in roots or self._rescan(root_id):
                rescans.discard(root_id)
        for root_id, root_paths in by_root.items():
            if root_id in roots and not self._apply(roots[root_id], root_paths, rescans):
                failed_paths.update({p: root_id for p in root_paths})
        self.stats.flushes += 1
        self.stats.last_flush_ms = (time.perf_counter() - started) * 1000
        if failed_paths or rescans:
            self._pending.restore(failed_paths, rescans)
            return False
        return True

    def _apply(self, root: Root, paths: list[str], rescans: set[int]) -> bool:
        try:
            ops = ChangePlanner(root, self._deny, self._options.walk_limit).plan(paths)
        except TooLarge as e:
            logger.info("search watcher: %s is too large to walk live; rescanning %s", e, root.path)
            rescans.add(root.id)
            return True
        if not ops:
            return True
        try:
            self._index.apply(ops)
        except ScanBusy:  # a scan holds the writer: keep the paths, reconcile them after it
            return False
        except WriterFailed:
            logger.exception("search watcher could not write %d change(s) under %s", len(ops), root.path)
            return False
        self.stats.ops += len(ops)
        return True

    def _rescan(self, root_id: int) -> bool:
        try:
            self._index.scan([root_id], cancel=self._stop)
        except ScanBusy:
            return False
        except ValueError:  # the root was removed meanwhile
            return True
        self.stats.rescans += 1
        return True
