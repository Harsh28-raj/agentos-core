"""search.db: connection settings, schema and migrations (SPEC-P4.1 "Data model").

The search package owns this SQLite file (SPEC-000 storage layout); the host injects its path. The pragmas are the
SPEC-000 values, copied rather than imported from `app.db` so the package stays self-contained (D-33).
"""
from __future__ import annotations

import os
import sqlite3
from collections.abc import Callable, Mapping

PRAGMAS: tuple[tuple[str, str], ...] = (
    ("journal_mode", "WAL"),
    ("synchronous", "NORMAL"),
    ("busy_timeout", "5000"),
    ("foreign_keys", "ON"),
    ("temp_store", "MEMORY"),
)

SCHEMA_VERSION = 2

Migration = Callable[[sqlite3.Connection], None]


class SearchUnavailable(RuntimeError):
    """The SQLite library has no FTS5 trigram tokenizer (needs SQLite >= 3.34 built with FTS5)."""


class SchemaTooNew(RuntimeError):
    """search.db was written by a newer version of this package."""


def connect(path: str | os.PathLike[str]) -> sqlite3.Connection:
    """Opens a tuned connection in autocommit mode (transactions are explicit: `BEGIN IMMEDIATE` … `COMMIT`).

    `check_same_thread=False` only so `FileIndex.close()` can close connections it handed to other threads; each
    connection is still used by one thread at a time.
    """
    conn = sqlite3.connect(os.fspath(path), check_same_thread=False, isolation_level=None)
    for name, value in PRAGMAS:
        conn.execute(f"PRAGMA {name}={value}")
    return conn


def require_trigram(conn: sqlite3.Connection) -> None:
    try:
        conn.execute("CREATE VIRTUAL TABLE temp._trigram_probe USING fts5(x, tokenize='trigram')")
        conn.execute("DROP TABLE temp._trigram_probe")
    except sqlite3.OperationalError as e:
        raise SearchUnavailable(
            f"file search needs SQLite >= 3.34 with FTS5 (found {sqlite3.sqlite_version})") from e


# External-content FTS: the text lives once, in `files`; the FTS table only holds the trigram index, kept in sync by
# triggers. Only `name` is indexed: a path is its folders' names, and every file repeats its folder's path, so path
# trigrams cost +375 B/row and made broad queries slow; "path contains" is answered through matching folders instead
# (SPEC-P4.1 "Design", measured there).
_FTS_TRIGGERS = (
    """CREATE TRIGGER files_ai AFTER INSERT ON files BEGIN
        INSERT INTO files_fts(rowid, name) VALUES (new.id, new.name);
    END""",
    """CREATE TRIGGER files_ad AFTER DELETE ON files BEGIN
        INSERT INTO files_fts(files_fts, rowid, name) VALUES ('delete', old.id, old.name);
    END""",
    """CREATE TRIGGER files_au AFTER UPDATE OF name ON files BEGIN
        INSERT INTO files_fts(files_fts, rowid, name) VALUES ('delete', old.id, old.name);
        INSERT INTO files_fts(rowid, name) VALUES (new.id, new.name);
    END""",
)

_V1 = (
    """CREATE TABLE roots (
        id INTEGER PRIMARY KEY,
        path TEXT NOT NULL UNIQUE,
        added_at REAL NOT NULL,
        last_scan_at REAL,
        last_scan_seconds REAL,
        last_scan_errors INTEGER
    )""",
    """CREATE TABLE files (
        id INTEGER PRIMARY KEY,
        root_id INTEGER NOT NULL REFERENCES roots(id) ON DELETE CASCADE,
        parent_id INTEGER,  -- the folder's row id; NULL for a root's direct children (a root is not a row)
        name TEXT NOT NULL COLLATE NOCASE,
        ext TEXT NOT NULL,
        path TEXT NOT NULL UNIQUE,
        size INTEGER NOT NULL,
        mtime_ns INTEGER NOT NULL,
        is_dir INTEGER NOT NULL
    )""",
    "CREATE INDEX ix_files_parent ON files(parent_id)",
    # Name lookups (exact, prefix) evaluate the ext/mtime filters inside this index, without reading table rows.
    "CREATE INDEX ix_files_name ON files(name, ext, mtime_ns)",
    # Scan bookkeeping, apart from the searchable rows: a directory's mtime when it was last fully listed.
    """CREATE TABLE dir_state (
        path TEXT PRIMARY KEY,
        root_id INTEGER NOT NULL REFERENCES roots(id) ON DELETE CASCADE,
        mtime_ns INTEGER NOT NULL,
        scanned_at REAL NOT NULL
    ) WITHOUT ROWID""",
    """CREATE VIRTUAL TABLE files_fts USING fts5(
        name, content='files', content_rowid='id', tokenize='trigram', detail=full
    )""",
    *_FTS_TRIGGERS,
)


# Filter-only searches ("pdfs from last month", SPEC-P4.4) list the newest matches: without these they sorted the whole
# index, which on a 1.6M-file index ran out of its time budget before returning anything.
_V2 = (
    "CREATE INDEX ix_files_ext_mtime ON files(ext, mtime_ns)",
    "CREATE INDEX ix_files_mtime ON files(mtime_ns)",
)


def _run(statements: tuple[str, ...]) -> Migration:
    def migration(conn: sqlite3.Connection) -> None:
        for statement in statements:
            conn.execute(statement)
    return migration


MIGRATIONS: Mapping[int, Migration] = {1: _run(_V1), 2: _run(_V2)}


def migrate(conn: sqlite3.Connection, migrations: Mapping[int, Migration] = MIGRATIONS,
            target: int = SCHEMA_VERSION) -> int:
    """Brings the schema to `target`, one numbered migration at a time, in one transaction. Returns the version."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL)")
        row = conn.execute("SELECT version FROM schema_version").fetchone()
        current = row[0] if row else 0
        if current > target:
            raise SchemaTooNew(f"search.db schema v{current} is newer than this code (v{target})")
        for version in range(current + 1, target + 1):
            migrations[version](conn)
        if row is None:
            conn.execute("INSERT INTO schema_version (version) VALUES (?)", (target,))
        elif current != target:
            conn.execute("UPDATE schema_version SET version = ?", (target,))
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    return target


def wipe_files(conn: sqlite3.Connection) -> None:
    """Removes every indexed row (roots stay). Drops the per-row FTS triggers so this is one bulk operation."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        for trigger in ("files_ai", "files_ad", "files_au"):
            conn.execute(f"DROP TRIGGER IF EXISTS {trigger}")
        conn.execute("DELETE FROM files")
        conn.execute("DELETE FROM dir_state")
        conn.execute("INSERT INTO files_fts(files_fts) VALUES ('delete-all')")
        for statement in _FTS_TRIGGERS:
            conn.execute(statement)
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
