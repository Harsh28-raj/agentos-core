"""The single writer of search.db: scanner threads put ordered operation batches on a bounded queue, one thread applies
them inside transactions and commits every `batch_rows` rows or `flush_seconds` seconds (SPEC-000 "SQLite settings").
"""
from __future__ import annotations

import itertools
import logging
import queue
import sqlite3
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)

# Operation kinds and their arguments, applied strictly in the order they were put.
UPSERT = "upsert"            # (root_id, parent_path, name, ext, path, size, mtime_ns, is_dir)
DELETE_PATH = "delete_path"  # (path,)
DELETE_TREE = "delete_tree"  # (path,): the entry and everything below it
DIR_DONE = "dir_done"        # (path, root_id, mtime_ns, scanned_at)
ROOT_DONE = "root_done"      # (root_id, scanned_at, seconds, errors)

Op = tuple[str, tuple[Any, ...]]

_UPSERT_SQL = """
INSERT INTO files (root_id, parent_id, name, ext, path, size, mtime_ns, is_dir)
VALUES (?, (SELECT id FROM files WHERE path = ?), ?, ?, ?, ?, ?, ?)
ON CONFLICT(path) DO UPDATE SET root_id = excluded.root_id, size = excluded.size, mtime_ns = excluded.mtime_ns,
    is_dir = excluded.is_dir
"""
_DIR_DONE_SQL = """
INSERT INTO dir_state (path, root_id, mtime_ns, scanned_at) VALUES (?, ?, ?, ?)
ON CONFLICT(path) DO UPDATE SET root_id = excluded.root_id, mtime_ns = excluded.mtime_ns,
    scanned_at = excluded.scanned_at
"""
_ROOT_DONE_SQL = "UPDATE roots SET last_scan_at = ?, last_scan_seconds = ?, last_scan_errors = ? WHERE id = ?"


class WriterFailed(RuntimeError):
    """The writer thread stopped on an error; the scan cannot continue."""


def subtree_bounds(path: str, sep: str) -> tuple[str, str]:
    """[low, high) range of every path strictly below `path`, usable on the BINARY `path` index."""
    prefix = path if path.endswith(sep) else path + sep
    return prefix, prefix[:-1] + chr(ord(prefix[-1]) + 1)


@dataclass(slots=True)
class WriterStats:
    upserted: int = 0
    deleted: int = 0
    commits: int = 0


@dataclass(frozen=True, slots=True)
class WriterOptions:
    """Bounded batching and memory settings for one writer."""

    batch_rows: int = 5000
    flush_seconds: float = 1.0
    max_queue: int = 64
    cache_kib: int = 65536


_STOP = object()


class BatchWriter:
    """Owns one connection on its own thread. `put()` blocks while the queue is full (back-pressure)."""

    def __init__(self, connect: Callable[[], sqlite3.Connection], *, sep: str,
                 options: WriterOptions | None = None) -> None:
        options = options or WriterOptions()
        self._connect = connect
        self._sep = sep
        self._batch_rows = options.batch_rows
        self._flush_seconds = options.flush_seconds
        self._cache_kib = options.cache_kib  # page cache for this connection only: index inserts +20 % (SPEC-P4.1)
        self._queue: queue.Queue[object] = queue.Queue(maxsize=options.max_queue)
        self._failed = threading.Event()
        self._error: BaseException | None = None
        self._thread = threading.Thread(target=self._run, name="search-writer", daemon=True)
        self.stats = WriterStats()

    def start(self) -> None:
        self._thread.start()

    def put(self, ops: Sequence[Op]) -> None:
        if not ops:
            return
        while True:
            if self._failed.is_set():
                raise WriterFailed("search index writer stopped") from self._error
            try:
                self._queue.put(list(ops), timeout=0.2)
                return
            except queue.Full:
                continue

    def close(self) -> None:
        """Flushes what is queued, commits and stops. Re-raises a writer error."""
        if self._thread.is_alive():
            while not self._failed.is_set():
                try:
                    self._queue.put(_STOP, timeout=0.2)
                    break
                except queue.Full:
                    continue
            self._thread.join()
        if self._error is not None:
            raise WriterFailed("search index writer stopped") from self._error

    def _run(self) -> None:
        conn = self._connect()
        conn.execute(f"PRAGMA cache_size=-{int(self._cache_kib)}")
        in_tx, pending, started = False, 0, 0.0
        try:
            while True:
                try:
                    item = self._queue.get(timeout=self._flush_seconds)
                except queue.Empty:
                    item = None
                if item is _STOP:
                    break
                if item is not None:
                    if not in_tx:
                        conn.execute("BEGIN IMMEDIATE")
                        in_tx, started = True, time.monotonic()
                    pending += self._apply(conn, item)  # type: ignore[arg-type]
                if in_tx and (pending >= self._batch_rows or time.monotonic() - started >= self._flush_seconds):
                    self._commit(conn)
                    in_tx, pending = False, 0
            if in_tx:
                self._commit(conn)
        except BaseException as e:  # the scan threads must learn about it, so store and signal, never swallow
            logger.exception("search index writer failed")
            self._error = e
            self._failed.set()
            if conn.in_transaction:
                conn.execute("ROLLBACK")
        finally:
            conn.close()

    def _commit(self, conn: sqlite3.Connection) -> None:
        conn.execute("COMMIT")
        self.stats.commits += 1

    def _apply(self, conn: sqlite3.Connection, ops: list[Op]) -> int:
        rows = 0
        for kind, group in itertools.groupby(ops, key=lambda op: op[0]):
            args = [op[1] for op in group]
            rows += len(args)
            if kind == UPSERT:
                conn.executemany(_UPSERT_SQL, args)
                self.stats.upserted += len(args)
            elif kind == DELETE_PATH:
                self.stats.deleted += conn.executemany("DELETE FROM files WHERE path = ?", args).rowcount
            elif kind == DELETE_TREE:
                for (path,) in args:
                    self._delete_tree(conn, path)
            elif kind == DIR_DONE:
                conn.executemany(_DIR_DONE_SQL, args)
            elif kind == ROOT_DONE:
                conn.executemany(_ROOT_DONE_SQL, [(at, seconds, errors, root_id)
                                                  for root_id, at, seconds, errors in args])
            else:
                raise ValueError(f"unknown search index operation {kind!r}")
        return rows

    def _delete_tree(self, conn: sqlite3.Connection, path: str) -> None:
        low, high = subtree_bounds(path, self._sep)
        deleted = conn.execute("DELETE FROM files WHERE path = ? OR (path >= ? AND path < ?)",
                               (path, low, high)).rowcount
        conn.execute("DELETE FROM dir_state WHERE path = ? OR (path >= ? AND path < ?)", (path, low, high))
        self.stats.deleted += deleted
