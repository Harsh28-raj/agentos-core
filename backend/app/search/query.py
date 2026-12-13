"""Ranked filename/path search over search.db (SPEC-P4.1 "Query").

Candidates come from four bounded lookups so no query ever ranks every match (an FTS `ORDER BY bm25` over a broad
term costs hundreds of ms on 200k rows; computing bm25 only on capped rows costs < 1 ms):

    tier 0  exact name          `name = ?` on the NOCASE name index
    tier 1  name prefix         range scan on the same index
    tier 2  name contains       FTS5 trigram on names, newest rows first, capped
    tier 3  path contains       only if tiers 0-2 found fewer than `limit`: folders whose name matches a word (FTS),
                                then rows below them (range on the `path` index) whose full path has every word

Words are split on whitespace and path separators. Order: tier, then shorter name (tiers 0-1) or bm25 (tier 2) or the
matching folder's bm25 (tier 3), then most recently modified.
"""
from __future__ import annotations

import os
import re
import sqlite3
import time
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

TIER_EXACT, TIER_PREFIX, TIER_NAME, TIER_PATH = 0, 1, 2, 3
MIN_TRIGRAM = 3
_COLUMNS = "f.id, f.path, f.name, f.ext, f.size, f.mtime_ns, f.is_dir, f.root_id"
_FOLDER_CAP = 50  # tier 3: matching folders whose subtrees are read
_CHECK_EVERY = 1000  # SQLite VM steps between deadline checks
_WORDS = re.compile(r"[\s/\\]+")


@dataclass(frozen=True, slots=True)
class SearchResult:
    path: str
    name: str
    ext: str
    size: int
    modified: float  # epoch seconds
    is_dir: bool
    root_id: int
    tier: int
    score: float  # -bm25 of the name (tier 2) or of the matching folder (tier 3), higher is better; 0.0 for tiers 0-1
    highlights: tuple[tuple[int, int], ...]  # [start, end) spans of `path` that matched
    snippet: str  # the path, shortened around the first match, matches wrapped in [ ]


@dataclass(slots=True)
class _Candidate:
    row: tuple[Any, ...]
    tier: int
    bm25: float = 0.0


@dataclass(frozen=True, slots=True)
class QueryOptions:
    """Filters and work limits for a search."""

    limit: int = 10
    ext: Iterable[str] | None = None
    modified_after: float | None = None
    modified_before: float | None = None  # exclusive (SPEC-P4.4)
    root_id: int | None = None
    cap: int = 500
    budget_s: float = 0.04


@dataclass(frozen=True, slots=True)
class _PathQuery:
    fts_terms: list[str]
    terms: list[str]
    where: str
    params: list[Any]
    cap: int


def _phrase(term: str) -> str:
    return '"' + term.replace('"', '""') + '"'


def _like_escape(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _filters(ext: Iterable[str] | None, modified_after: float | None, root_id: int | None,
             modified_before: float | None = None) -> tuple[str, list[Any]]:
    """Post-filters. The unary `+` keeps SQLite from driving the lookup with the ext/mtime indexes instead of the
    name index or FTS (measured: an exact-name lookup with an ext filter went 0.4 → 60 ms on 200k rows)."""
    sql, params = "", []
    if ext is not None:
        exts = sorted({e.lower().lstrip(".") for e in ext})
        sql += f" AND +f.ext IN ({','.join('?' * len(exts))})" if exts else " AND 0"
        params += exts
    if modified_after is not None:
        sql += " AND +f.mtime_ns >= ?"
        params.append(int(modified_after * 1e9))
    if modified_before is not None:
        sql += " AND +f.mtime_ns < ?"
        params.append(int(modified_before * 1e9))
    if root_id is not None:
        sql += " AND +f.root_id = ?"
        params.append(root_id)
    return sql, params


def to_epoch(value: datetime | float | None) -> float | None:
    if value is None or isinstance(value, int | float):
        return value
    return value.timestamp()


def _highlights(path: str, terms: list[str]) -> tuple[tuple[int, int], ...]:
    spans = sorted(m.span() for t in terms for m in re.finditer(re.escape(t), path, re.IGNORECASE))
    merged: list[list[int]] = []
    for start, end in spans:
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return tuple((s, e) for s, e in merged)


def snippet(path: str, spans: tuple[tuple[int, int], ...], width: int = 96) -> str:
    start = 0
    if len(path) > width:
        anchor = spans[0][0] if spans else len(path)
        start = max(0, min(anchor - width // 3, len(path) - width))
    end = start + width
    out, pos = [], start
    for s, e in spans:
        s, e = max(s, start), min(e, end)
        if s >= e:
            continue
        out += [path[pos:s], "[", path[s:e], "]"]
        pos = e
    out.append(path[pos:end])
    return ("…" if start > 0 else "") + "".join(out) + ("…" if end < len(path) else "")


class _Budget:
    """Runs statements until a deadline. A statement cut short keeps the rows it already produced: tiers 2-3 stream
    newest rows first, so a broad query on a huge index returns the newest matches instead of taking seconds."""

    def __init__(self, conn: sqlite3.Connection, seconds: float) -> None:
        self._conn = conn
        self._deadline = time.perf_counter() + seconds
        self.exhausted = False

    def _expired(self) -> int:
        if time.perf_counter() >= self._deadline:
            self.exhausted = True
        return int(self.exhausted)

    def rows(self, sql: str, params: list[Any]) -> list[tuple[Any, ...]]:
        if self._expired():
            return []
        out: list[tuple[Any, ...]] = []
        self._conn.set_progress_handler(self._expired, _CHECK_EVERY)
        try:
            for row in self._conn.execute(sql, params):
                out.append(row)
        except sqlite3.OperationalError:
            if not self.exhausted:  # a real error, not our interrupt
                raise
        finally:
            self._conn.set_progress_handler(None, _CHECK_EVERY)
        return out


def search(conn: sqlite3.Connection, text: str, options: QueryOptions) -> list[SearchResult]:
    """The time budget bounds tiers 1-3; exact-name lookup always runs (SPEC-P4.1)."""
    limit, cap = options.limit, options.cap
    if limit < 1:
        raise ValueError("limit must be at least 1")
    text = " ".join(text.split())
    where, params = _filters(options.ext, options.modified_after, options.root_id, options.modified_before)
    terms = [t for t in _WORDS.split(text) if t]
    if not terms:
        return _listing(conn, options) if where else []
    long_terms = [t for t in terms if len(t) >= MIN_TRIGRAM]
    found: dict[int, _Candidate] = {}

    def add(rows: Iterable[tuple[Any, ...]], tier: int, bm25: float | None = None) -> None:
        """Keeps each row's best tier. bm25 comes from the row's 9th column unless given (tier 3: the folder's)."""
        for row in rows:
            score = bm25 if bm25 is not None else (row[8] if len(row) > 8 else 0.0)
            candidate = _Candidate(row[:8], tier, score)
            if row[0] not in found or found[row[0]].tier > tier:
                found[row[0]] = candidate

    add(conn.execute(f"SELECT {_COLUMNS} FROM files f WHERE f.name = ?{where} LIMIT ?",
                     [text, *params, limit]), TIER_EXACT)
    timer = _Budget(conn, options.budget_s)
    add(timer.rows(f"SELECT {_COLUMNS} FROM files f WHERE f.name >= ? AND f.name < ?{where} LIMIT ?",
                     [text, text + "\U0010ffff", *params, cap]), TIER_PREFIX)
    if len(text) >= MIN_TRIGRAM:
        phrases = [_phrase(t) for t in long_terms] or [_phrase(text)]
        fts_terms = long_terms or [text]
        short_terms = [t for t in terms if len(t) < MIN_TRIGRAM] if long_terms else []
        short_sql = "".join(" AND f.name LIKE ? ESCAPE '\\'" for _ in short_terms)
        short_params = [f"%{_like_escape(t)}%" for t in short_terms]
        add(timer.rows(
            f"SELECT {_COLUMNS}, bm25(files_fts) FROM files_fts JOIN files f ON f.id = files_fts.rowid "
            f"WHERE files_fts MATCH ?{short_sql}{where} ORDER BY files_fts.rowid DESC LIMIT ?",
            [" AND ".join(phrases), *short_params, *params, cap]), TIER_NAME)
        if len(found) < limit:
            _add_path_matches(timer, add, _PathQuery(fts_terms, terms if long_terms else [text], where, params, cap))
    ranked = sorted(found.values(), key=lambda c: (
        c.tier, len(c.row[2]) if c.tier <= TIER_PREFIX else c.bm25, -c.row[5], c.row[1]))
    marks = terms if long_terms else [text]
    return [_result(c, marks) for c in ranked[:limit]]


LISTING_BUDGET_S = 0.25


def _listing(conn: sqlite3.Connection, options: QueryOptions) -> list[SearchResult]:
    """No name words, only filters ("pdfs from last week", SPEC-P4.4): the newest matching rows. Each file type is read
    newest-first from the (ext, mtime) index, so the work is `limit` rows per type however big the index is; without a
    type the (mtime) index is walked the same way. The budget still bounds a slow disk."""
    limit = options.limit
    dates, date_params = _filters(None, None, options.root_id)
    if options.modified_after is not None:
        dates += " AND f.mtime_ns >= ?"
        date_params.append(int(options.modified_after * 1e9))
    if options.modified_before is not None:
        dates += " AND f.mtime_ns < ?"
        date_params.append(int(options.modified_before * 1e9))
    timer = _Budget(conn, LISTING_BUDGET_S)
    if options.ext is None:
        found = timer.rows(f"SELECT f.id, f.mtime_ns FROM files f INDEXED BY ix_files_mtime WHERE 1{dates} "
                           "ORDER BY f.mtime_ns DESC LIMIT ?", [*date_params, limit])
    else:
        found = []
        for ext in sorted({e.lower().lstrip(".") for e in options.ext}):
            found += timer.rows(f"SELECT f.id, f.mtime_ns FROM files f INDEXED BY ix_files_ext_mtime WHERE f.ext = ?"
                                f"{dates} ORDER BY f.mtime_ns DESC LIMIT ?", [ext, *date_params, limit])
    ids = [row[0] for row in sorted(found, key=lambda r: -r[1])[:limit]]
    if not ids:
        return []
    rows = conn.execute(f"SELECT {_COLUMNS} FROM files f WHERE f.id IN ({','.join('?' * len(ids))})", ids).fetchall()
    rows.sort(key=lambda r: (-r[5], r[1]))
    return [_result(_Candidate(row, TIER_PATH), []) for row in rows]


def _add_path_matches(timer: _Budget, add: Any, query: _PathQuery) -> None:
    """Tier 3: rows below a folder whose name matches one of the words, keeping those whose path has every word."""
    folders = timer.rows(
        "SELECT f.path, bm25(files_fts) FROM files_fts JOIN files f ON f.id = files_fts.rowid "
        "WHERE files_fts MATCH ? AND f.is_dir = 1 ORDER BY files_fts.rowid DESC LIMIT ?",
        [" OR ".join(_phrase(t) for t in query.fts_terms), _FOLDER_CAP])
    wanted = [t.casefold() for t in query.terms]
    remaining = query.cap
    for folder, bm25 in sorted(folders, key=lambda f: f[1]):
        low, high = folder + os.sep, folder + chr(ord(os.sep) + 1)
        rows = timer.rows(f"SELECT {_COLUMNS} FROM files f WHERE f.path >= ? AND f.path < ?{query.where} LIMIT ?",
                          [low, high, *query.params, remaining])
        add((r for r in rows if all(t in r[1].casefold() for t in wanted)), TIER_PATH, bm25)
        remaining -= len(rows)
        if remaining <= 0:
            break


def _result(candidate: _Candidate, terms: list[str]) -> SearchResult:
    _, path, name, ext, size, mtime_ns, is_dir, root_id = candidate.row
    spans = _highlights(path, terms)
    return SearchResult(path=path, name=name, ext=ext, size=size, modified=mtime_ns / 1e9, is_dir=bool(is_dir),
                        root_id=root_id, tier=candidate.tier, score=-candidate.bm25, highlights=spans,
                        snippet=snippet(path, spans))
