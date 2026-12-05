"""Bounded rebuildable cache for authorized extracted text (SPEC-P4.2)."""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import time
from contextlib import closing
from dataclasses import asdict, dataclass
from pathlib import Path

from ..db import PRAGMAS, SchemaTooNew
from .text import ExtractionLimits

_SCHEMA_VERSION = 1
_APPLICATION_ID = 0x414F4343  # AOCC: refuse to write to a different SQLite database.
_KEY = re.compile(r"[0-9a-f]{64}\Z")
_PRAGMA_RETRY_S = 5.0
_PRAGMA_RETRY_DELAY_S = 0.02


@dataclass(frozen=True, slots=True)
class CacheOptions:
    """Maximum stored text payload, excluding SQLite and WAL overhead."""

    max_entries: int = 1_000
    max_bytes: int = 64 * 1024 * 1024

    def __post_init__(self) -> None:
        if self.max_entries < 1 or self.max_bytes < 1:
            raise ValueError("Cache limits must be positive")


def cache_key(data: bytes, kind: str, revision: str, limits: ExtractionLimits) -> str:
    """Hash source and settings; bump revision whenever parser behavior or dependency versions change."""
    settings = {"content_sha256": hashlib.sha256(data).hexdigest(), "kind": kind,
                "revision": revision, "limits": asdict(limits)}
    return hashlib.sha256(json.dumps(settings, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def _validate_key(key: str) -> None:
    if not _KEY.fullmatch(key):
        raise ValueError("Invalid content cache key")


def _verify_database(conn: sqlite3.Connection) -> None:
    version, app_id, tables = conn.execute(
        "SELECT (SELECT user_version FROM pragma_user_version), "
        "(SELECT application_id FROM pragma_application_id), "
        "(SELECT COUNT(*) FROM sqlite_master WHERE type='table')"
    ).fetchone()
    if version > _SCHEMA_VERSION:
        raise SchemaTooNew("Content cache schema is newer than this application")
    if app_id not in (0, _APPLICATION_ID):
        raise ValueError("The selected database is not a content cache")
    if app_id == 0 and (version != 0 or tables):
        raise ValueError("The selected database is not an empty content cache")


def _configure(conn: sqlite3.Connection) -> None:
    """WAL setup can race with another initial connection even with SQLite's busy timeout."""
    deadline = time.monotonic() + _PRAGMA_RETRY_S
    for name, value in PRAGMAS:
        while True:
            try:
                conn.execute(f"PRAGMA {name}={value}")
                break
            except sqlite3.OperationalError as error:
                code = getattr(error, "sqlite_errorcode", 0) & 0xFF
                if code not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED) or time.monotonic() >= deadline:
                    raise
                time.sleep(_PRAGMA_RETRY_DELAY_S)


class ContentCache:
    """Cache only authorized text in its own private, rebuildable SQLite file.

    Operations block on SQLite and belong in a worker thread or process, not an event loop.
    """

    def __init__(self, path: Path, options: CacheOptions | None = None) -> None:
        self._path = Path(path)
        self._options = options or CacheOptions()
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._open(initialized=False)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            _verify_database(conn)
            conn.execute("CREATE TABLE IF NOT EXISTS entries (key TEXT PRIMARY KEY, value TEXT NOT NULL, "
                         "bytes INTEGER NOT NULL, last_used INTEGER NOT NULL)")
            conn.execute("CREATE INDEX IF NOT EXISTS entries_lru ON entries(last_used)")
            conn.execute(f"PRAGMA application_id={_APPLICATION_ID}")
            conn.execute(f"PRAGMA user_version={_SCHEMA_VERSION}")

    def _open(self, *, initialized: bool) -> sqlite3.Connection:
        target = self._path.resolve().as_uri() + ("?mode=rw" if initialized else "?mode=rwc")
        conn = sqlite3.connect(target, uri=True, isolation_level=None)
        try:
            # Check the same connection before changing any database settings or data.
            _verify_database(conn)
            if initialized and conn.execute("PRAGMA application_id").fetchone()[0] != _APPLICATION_ID:
                raise ValueError("The selected database is not an initialized content cache")
            _configure(conn)
            return conn
        except BaseException:
            conn.close()
            raise

    def get(self, key: str) -> str | None:
        """Return cached text, refreshing its LRU position, or None on a miss."""
        _validate_key(key)
        with closing(self._open(initialized=True)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT value FROM entries WHERE key = ?", (key,)).fetchone()
            if row is None:
                return None
            conn.execute("UPDATE entries SET last_used = (SELECT COALESCE(MAX(last_used), 0) + 1 FROM entries) "
                         "WHERE key = ?", (key,))
            return row[0]

    def put(self, key: str, value: str) -> bool:
        """Store text and evict least-recently-used entries; return False if the value is too large."""
        _validate_key(key)
        size = len(value.encode("utf-8"))
        if size > self._options.max_bytes:
            return False
        with closing(self._open(initialized=True)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("INSERT OR REPLACE INTO entries (key, value, bytes, last_used) "
                         "VALUES (?, ?, ?, (SELECT COALESCE(MAX(last_used), 0) + 1 FROM entries))", (key, value, size))
            self._evict(conn)
        return True

    def _evict(self, conn: sqlite3.Connection) -> None:
        (count, size) = conn.execute("SELECT COUNT(*), COALESCE(SUM(bytes), 0) FROM entries").fetchone()
        victims: list[tuple[str]] = []
        for key, entry_size in conn.execute("SELECT key, bytes FROM entries ORDER BY last_used, key"):
            if count <= self._options.max_entries and size <= self._options.max_bytes:
                break
            victims.append((key,))
            count -= 1
            size -= entry_size
        conn.executemany("DELETE FROM entries WHERE key = ?", victims)
