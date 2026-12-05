"""Walks one root with `os.scandir` (iterative, no recursion limit) and sends ordered row changes to the writer.

Incremental rule (SPEC-P4.1 "Incremental rescan"): a directory's mtime changes when an entry is created, deleted or
renamed directly inside it (NTFS, ext4, APFS). If the mtime equals the one recorded when the directory was last fully
listed, and that recording was not "racy" (mtime too close to the listing time for coarse clocks), its children are
taken from the index and only its subdirectories are visited. A full scan lists everything.
"""
from __future__ import annotations

import logging
import os
import sqlite3
import stat
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager
from dataclasses import dataclass

from .denylist import DenyList
from .writer import DELETE_PATH, DELETE_TREE, DIR_DONE, ROOT_DONE, UPSERT, Op

logger = logging.getLogger(__name__)

# A recorded mtime closer than this to its listing time is not trusted (FAT has 2 s resolution).
RACY_SECONDS = 2.0
_FILE_ATTRIBUTE_REPARSE_POINT = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)

ScanDir = Callable[[str], AbstractContextManager[Iterator[os.DirEntry[str]]]]


@dataclass(frozen=True, slots=True)
class Progress:
    files_seen: int
    dirs_scanned: int
    dirs_skipped: int
    errors: int
    elapsed: float
    rate: float  # entries seen per second
    done: bool


@dataclass(frozen=True, slots=True)
class RootScan:
    root_id: int
    path: str
    files_seen: int
    dirs_scanned: int
    dirs_skipped: int
    errors: int
    cancelled: bool


class ProgressTracker:
    """Aggregates counts from every scan thread; calls `callback` at most every `interval` seconds, plus at the end."""

    def __init__(self, callback: Callable[[Progress], None] | None, interval: float) -> None:
        self._callback = callback
        self._interval = interval
        self._lock = threading.Lock()
        self._start = time.monotonic()
        self._last = self._start
        self.files = self.dirs = self.skipped = self.errors = 0

    def add(self, *, files: int = 0, dirs: int = 0, skipped: int = 0, errors: int = 0) -> None:
        with self._lock:
            self.files += files
            self.dirs += dirs
            self.skipped += skipped
            self.errors += errors
            now = time.monotonic()
            if self._callback is not None and now - self._last >= self._interval:
                self._last = now
                self._emit(now, done=False)

    def finish(self) -> Progress:
        with self._lock:
            return self._emit(time.monotonic(), done=True)

    def _emit(self, now: float, *, done: bool) -> Progress:
        elapsed = now - self._start
        progress = Progress(self.files, self.dirs, self.skipped, self.errors, elapsed,
                            self.files / elapsed if elapsed > 0 else 0.0, done)
        if self._callback is not None:
            try:
                self._callback(progress)
            except Exception:  # a broken progress display must not stop indexing
                logger.exception("search progress callback failed")
        return progress


def _descendable(st: os.stat_result) -> bool:
    """Real directories only: never follow symlinks or Windows junctions/reparse points (loops, duplicates)."""
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
        return False
    return not getattr(st, "st_file_attributes", 0) & _FILE_ATTRIBUTE_REPARSE_POINT


def _storable(name: str) -> bool:
    """Names with lone surrogates (undecodable bytes on POSIX) cannot be stored as UTF-8 text."""
    if name.isascii():
        return True
    try:
        name.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _ext(name: str) -> str:
    return os.path.splitext(name)[1][1:].lower()


@dataclass(frozen=True, slots=True)
class ScannerContext:
    """Dependencies and per-root state supplied to a scanner by the index."""

    root_id: int
    root_path: str
    reader: sqlite3.Connection
    send: Callable[[list[Op]], None]
    deny: DenyList
    scandir: ScanDir
    clock: Callable[[], float]
    full: bool
    should_stop: Callable[[], bool]
    tracker: ProgressTracker
    ops_per_send: int = 500
    send_seconds: float = 0.5


class RootScanner:
    """Scans one root on the calling thread. `send` hands ordered operations to the writer."""

    def __init__(self, context: ScannerContext) -> None:
        self.root_id, self.root_path = context.root_id, context.root_path
        self._reader, self._send, self._deny, self._scandir = context.reader, context.send, context.deny, context.scandir
        self._clock, self._full = context.clock, context.full
        self._should_stop, self._tracker = context.should_stop, context.tracker
        self._ops_per_send, self._send_seconds = context.ops_per_send, context.send_seconds
        self._ops: list[Op] = []
        self._last_send = time.monotonic()
        self._visited: set[tuple[int, int]] = set()
        self.files = self.dirs = self.skipped = self.errors = 0

    def run(self) -> RootScan:
        started = time.monotonic()
        cancelled = False
        try:
            root_stat = os.stat(self.root_path)
            if not stat.S_ISDIR(root_stat.st_mode):
                raise NotADirectoryError(self.root_path)
        except OSError as e:  # missing drive or folder: keep its rows, report the error
            logger.warning(f"search root not available: {self.root_path}: {e.__class__.__name__}")
            self._error()
            return self._result(cancelled=False)
        stack: list[tuple[str, int | None]] = [(self.root_path, root_stat.st_mtime_ns)]
        self._first_visit(root_stat)
        while stack:
            if self._should_stop():
                cancelled = True
                break
            path, mtime_ns = stack.pop()
            if mtime_ns is None:
                mtime_ns = self._dir_mtime(path)
                if mtime_ns is None:
                    continue
            if self._unchanged(path, mtime_ns):
                self._visit_known(path, stack)
            else:
                self._list(path, mtime_ns, stack, is_root=path == self.root_path)
            self._flush()
        if not cancelled:
            self._ops.append((ROOT_DONE, (self.root_id, self._clock(), time.monotonic() - started, self.errors)))
        self._flush(force=True)
        return self._result(cancelled=cancelled)

    def _result(self, *, cancelled: bool) -> RootScan:
        return RootScan(self.root_id, self.root_path, self.files, self.dirs, self.skipped, self.errors, cancelled)

    def _error(self, count: int = 1) -> None:
        self.errors += count
        self._tracker.add(errors=count)

    def _first_visit(self, st: os.stat_result) -> bool:
        """Loop guard for bind mounts and similar (Windows DirEntry.stat has no inode: junctions are not followed)."""
        if not st.st_ino:
            return True
        key = (st.st_dev, st.st_ino)
        if key in self._visited:
            return False
        self._visited.add(key)
        return True

    def _dir_mtime(self, path: str) -> int | None:
        """From the directory itself: on NTFS the copy in the parent's listing (`DirEntry.stat`) is updated lazily,
        so it can differ from scan to scan while nothing changed (GOTCHAS "Search")."""
        try:
            return os.stat(path, follow_symlinks=False).st_mtime_ns
        except FileNotFoundError:
            self._ops.append((DELETE_TREE, (path,)))
        except OSError:
            self._error()
        return None

    def _unchanged(self, path: str, mtime_ns: int) -> bool:
        if self._full:
            return False
        row = self._reader.execute("SELECT mtime_ns, scanned_at FROM dir_state WHERE path = ?", (path,)).fetchone()
        return row is not None and row[0] == mtime_ns and mtime_ns / 1e9 < row[1] - RACY_SECONDS

    def _children(self, path: str, columns: str, *, dirs_only: bool = False) -> list[tuple]:
        """The indexed children of a folder (committed rows: a folder new in this scan has none yet, correctly)."""
        if path == self.root_path:
            where, params = "parent_id IS NULL AND root_id = ?", (self.root_id,)
        else:
            row = self._reader.execute("SELECT id FROM files WHERE path = ?", (path,)).fetchone()
            if row is None:
                return []
            where, params = "parent_id = ?", (row[0],)
        sql = f"SELECT {columns} FROM files WHERE {where}" + (" AND is_dir = 1" if dirs_only else "")
        return self._reader.execute(sql, params).fetchall()

    def _visit_known(self, path: str, stack: list[tuple[str, int | None]]) -> None:
        """Unchanged directory: same children as last time; only its subdirectories need a visit."""
        self.skipped += 1
        self._tracker.add(skipped=1)
        for (child,) in self._children(path, "path", dirs_only=True):
            try:
                st = os.stat(child, follow_symlinks=False)
            except FileNotFoundError:
                self._ops.append((DELETE_TREE, (child,)))
                continue
            except OSError:
                self._error()
                continue
            if _descendable(st) and self._first_visit(st):
                stack.append((child, st.st_mtime_ns))

    def _list(self, path: str, mtime_ns: int, stack: list[tuple[str, int | None]], *, is_root: bool) -> None:
        try:
            with self._scandir(path) as it:
                entries = list(it)
        except FileNotFoundError:
            if not is_root:  # vanished since its parent was read
                self._ops.append((DELETE_TREE, (path,)))
            else:
                self._error()
            return
        except OSError:  # permission denied, long path, I/O error: count it, keep what we had
            self._error()
            return
        current = self._read_entries(path, entries, stack)
        self._diff(path, current)
        self._ops.append((DIR_DONE, (path, self.root_id, mtime_ns, self._clock())))
        self.dirs += 1
        self.files += len(entries)
        self._tracker.add(files=len(entries), dirs=1)

    def _read_entries(self, parent: str, entries: list[os.DirEntry[str]],
                      stack: list[tuple[str, int | None]]) -> dict[str, tuple[int, int, int]]:
        current: dict[str, tuple[int, int, int]] = {}
        errors = 0
        for entry in entries:
            name = entry.name
            if not _storable(name):
                errors += 1
                continue
            try:
                st = entry.stat(follow_symlinks=False)
            except OSError:
                errors += 1
                continue
            is_dir = stat.S_ISDIR(st.st_mode)
            if self._deny.skip_dir(name, entry.path) if is_dir else self._deny.skip_file(name):
                continue
            current[name] = (int(is_dir), 0 if is_dir else st.st_size, st.st_mtime_ns)
            if is_dir and _descendable(st) and self._first_visit(st):
                stack.append((entry.path, None))
        if errors:
            self._error(errors)
        return current

    def _diff(self, parent: str, current: dict[str, tuple[int, int, int]]) -> None:
        known = {name: (is_dir, size, mtime)
                 for name, is_dir, size, mtime in self._children(parent, "name, is_dir, size, mtime_ns")}
        for name, old in known.items():
            new = current.get(name)
            child = os.path.join(parent, name)
            if new is None:
                self._ops.append((DELETE_TREE if old[0] else DELETE_PATH, (child,)))
            elif old[0] and not new[0]:  # a directory replaced by a file: drop the old subtree first
                self._ops.append((DELETE_TREE, (child,)))
        for name, new in current.items():
            if known.get(name) != new:
                self._ops.append((UPSERT, (self.root_id, parent, name, "" if new[0] else _ext(name),
                                           os.path.join(parent, name), new[1], new[2], new[0])))

    def _flush(self, *, force: bool = False) -> None:
        if not self._ops:
            return
        if force or len(self._ops) >= self._ops_per_send or time.monotonic() - self._last_send >= self._send_seconds:
            ops, self._ops = self._ops, []
            self._send(ops)
            self._last_send = time.monotonic()
