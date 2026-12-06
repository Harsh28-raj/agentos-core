"""The content index (SPEC-P4.3): chunks of the chosen folders' documents in their own `content.db`.

Keyword search is FTS5 BM25 (`unicode61` + `porter`); meaning search is cosine over cached embeddings. Vectors are
keyed by the chunk text's hash and the model, so re-indexing an unchanged chunk (or the same paragraph in two files)
never embeds it twice. One writer (the indexer job); readers open their own connections. Blocking: use threads.
"""
from __future__ import annotations

import hashlib
import os
import sqlite3
import threading
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from ..db import connect
from .fts import quote_fts
from .vectors import pack, top_k_cosine

SCHEMA_VERSION = 1
_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY, path TEXT NOT NULL UNIQUE, size INTEGER NOT NULL, mtime_ns INTEGER NOT NULL,
    kind TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS chunks (
    id INTEGER PRIMARY KEY, doc_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    ord INTEGER NOT NULL, start INTEGER NOT NULL, "end" INTEGER NOT NULL, text TEXT NOT NULL, text_hash TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS chunks_doc ON chunks(doc_id);
CREATE INDEX IF NOT EXISTS chunks_hash ON chunks(text_hash);
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
    text, content='chunks', content_rowid='id', tokenize='porter unicode61 remove_diacritics 2');
CREATE TRIGGER IF NOT EXISTS chunks_ai AFTER INSERT ON chunks BEGIN
    INSERT INTO chunks_fts(rowid, text) VALUES (new.id, new.text); END;
CREATE TRIGGER IF NOT EXISTS chunks_ad AFTER DELETE ON chunks BEGIN
    INSERT INTO chunks_fts(chunks_fts, rowid, text) VALUES ('delete', old.id, old.text); END;
CREATE TABLE IF NOT EXISTS vectors (
    text_hash TEXT NOT NULL, model TEXT NOT NULL, blob BLOB NOT NULL, PRIMARY KEY (text_hash, model)) WITHOUT ROWID;
"""


class ContentSchemaTooNew(RuntimeError):
    """content.db was written by a newer version of this package."""


@dataclass(frozen=True, slots=True)
class ChunkIn:
    start: int
    end: int
    text: str


@dataclass(frozen=True, slots=True)
class ChunkHit:
    chunk_id: int
    path: str
    start: int
    end: int
    text: str
    score: float  # BM25 (lower is better, as SQLite reports it) or cosine (higher is better)


@dataclass(frozen=True, slots=True)
class PendingChunk:
    text_hash: str
    text: str


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class ContentIndex:
    def __init__(self, path: str | os.PathLike[str]) -> None:
        self._path = Path(path)
        self._lock = threading.Lock()  # guards the in-memory vector matrix cache
        self._generation = 0
        self._matrix: tuple[tuple[int, str], list[int], list[bytes]] | None = None
        with self._connect() as conn:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version > SCHEMA_VERSION:
                raise ContentSchemaTooNew(f"content.db has schema {version}; this version reads {SCHEMA_VERSION}")
            conn.executescript(_SCHEMA)
            conn.execute(f"PRAGMA user_version={SCHEMA_VERSION}")

    def _connect(self) -> _Conn:
        return _Conn(self._path)

    # --- writing (one writer: the indexer) ---------------------------------------------------------------------

    def is_current(self, path: str, size: int, mtime_ns: int) -> bool:
        with self._connect() as conn:
            row = conn.execute("SELECT size, mtime_ns FROM documents WHERE path = ?", (path,)).fetchone()
        return row is not None and tuple(row) == (size, mtime_ns)

    def replace_document(self, path: str, size: int, mtime_ns: int, kind: str, chunks: Sequence[ChunkIn]) -> None:
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("DELETE FROM documents WHERE path = ?", (path,))
            doc_id = conn.execute("INSERT INTO documents(path, size, mtime_ns, kind) VALUES (?, ?, ?, ?)",
                                  (path, size, mtime_ns, kind)).lastrowid
            conn.executemany('INSERT INTO chunks(doc_id, ord, start, "end", text, text_hash) VALUES (?, ?, ?, ?, ?, ?)',
                             [(doc_id, i, c.start, c.end, c.text, text_hash(c.text)) for i, c in enumerate(chunks)])
            conn.execute("COMMIT")
        self._changed()

    def remove_missing(self, keep: Iterable[str]) -> int:
        """Drops documents not in `keep` (deleted files, folders no longer chosen). Returns how many."""
        keep_set = set(keep)
        with self._connect() as conn:
            gone = [p for (p,) in conn.execute("SELECT path FROM documents") if p not in keep_set]
            if gone:
                conn.execute("BEGIN IMMEDIATE")
                conn.executemany("DELETE FROM documents WHERE path = ?", [(p,) for p in gone])
                conn.execute("DELETE FROM vectors WHERE text_hash NOT IN (SELECT text_hash FROM chunks)")
                conn.execute("COMMIT")
        if gone:
            self._changed()
        return len(gone)

    def chunks_without_vectors(self, model: str, limit: int) -> list[PendingChunk]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT text_hash, MIN(text) FROM chunks WHERE text_hash NOT IN "
                "(SELECT text_hash FROM vectors WHERE model = ?) GROUP BY text_hash LIMIT ?", (model, limit)).fetchall()
        return [PendingChunk(h, t) for h, t in rows]

    def put_vectors(self, model: str, items: Sequence[tuple[str, Sequence[float]]]) -> None:
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.executemany("INSERT OR REPLACE INTO vectors(text_hash, model, blob) VALUES (?, ?, ?)",
                             [(h, model, pack(v)) for h, v in items])
            conn.execute("COMMIT")
        self._changed()

    def _changed(self) -> None:
        with self._lock:
            self._generation += 1
            self._matrix = None

    # --- reading ------------------------------------------------------------------------------------------------

    def stats(self) -> dict[str, int]:
        with self._connect() as conn:
            docs, chunks = (conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("documents", "chunks"))
            vectors = conn.execute("SELECT COUNT(*) FROM vectors").fetchone()[0]
        return {"documents": docs, "chunks": chunks, "vectors": vectors}

    def keyword(self, query: str, limit: int) -> list[ChunkHit]:
        match = quote_fts(query)
        if not match:
            return []
        with self._connect() as conn:
            rows = conn.execute(
                'SELECT c.id, d.path, c.start, c."end", c.text, bm25(chunks_fts) AS rank FROM chunks_fts '
                "JOIN chunks c ON c.id = chunks_fts.rowid JOIN documents d ON d.id = c.doc_id "
                "WHERE chunks_fts MATCH ? ORDER BY rank LIMIT ?", (match, limit)).fetchall()
        return [ChunkHit(*row) for row in rows]

    def semantic(self, vector: Sequence[float], model: str, limit: int) -> list[ChunkHit]:
        chunk_ids, blobs = self._vectors_for(model)
        best = top_k_cosine(vector, blobs, limit)
        if not best:
            return []
        wanted = {chunk_ids[i]: score for i, score in best}
        marks = ",".join("?" * len(wanted))
        with self._connect() as conn:
            rows = conn.execute(f'SELECT c.id, d.path, c.start, c."end", c.text FROM chunks c '
                                f"JOIN documents d ON d.id = c.doc_id WHERE c.id IN ({marks})", list(wanted)).fetchall()
        hits = [ChunkHit(*row, wanted[row[0]]) for row in rows]
        return sorted(hits, key=lambda h: -h.score)

    def _vectors_for(self, model: str) -> tuple[list[int], list[bytes]]:
        """Every chunk's vector for `model`, cached in memory until the next write (queries stay fast)."""
        with self._lock:
            key = (self._generation, model)
            if self._matrix is not None and self._matrix[0] == key:
                return self._matrix[1], self._matrix[2]
        with self._connect() as conn:
            rows = conn.execute("SELECT c.id, v.blob FROM chunks c JOIN vectors v "
                                "ON v.text_hash = c.text_hash AND v.model = ?", (model,)).fetchall()
        ids, blobs = [r[0] for r in rows], [r[1] for r in rows]
        with self._lock:
            if self._generation == key[0]:
                self._matrix = (key, ids, blobs)
        return ids, blobs

    def release_cache(self) -> None:
        """Frees the in-memory vectors (idle RAM); the next semantic query reloads them."""
        with self._lock:
            self._matrix = None


class _Conn:
    """A tuned connection closed on exit (sqlite3's own context manager only ends transactions)."""

    def __init__(self, path: Path) -> None:
        self._conn = connect(path)
        self._conn.execute("PRAGMA foreign_keys=ON")

    def __enter__(self) -> sqlite3.Connection:
        return self._conn

    def __exit__(self, *exc: object) -> None:
        if self._conn.in_transaction:
            self._conn.execute("ROLLBACK")
        self._conn.close()
