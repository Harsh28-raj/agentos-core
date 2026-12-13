"""Filename index (SPEC-P4.1): schema/pragmas, scanner, incremental rescan, query ranking, cancellation, writer."""
from __future__ import annotations

import os
import shutil
import sqlite3
import sys
import threading
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.search import (
    DEFAULT_DENYLIST,
    FileIndex,
    IndexEnvironment,
    IndexOptions,
    ScanBusy,
    SchemaTooNew,
    SearchFilters,
    discover_roots,
)
from app.search import db as search_db
from app.search.drives import normalize_root
from app.search.writer import DELETE_TREE, UPSERT, BatchWriter, WriterOptions

LATER = 10.0  # clock offset: directories made by the test are older than the "racy" window when scanned


def _clock():
    return time.time() + LATER


def _touch(path: Path, data: bytes = b"x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


@pytest.fixture
def tree(tmp_path):
    root = tmp_path / "tree"
    _touch(root / "docs" / "Annual Report 2024.pdf")
    _touch(root / "docs" / "report.txt")
    _touch(root / "docs" / "old" / "reporting-notes.md")
    _touch(root / "src" / "main.py")
    _touch(root / "src" / "reports" / "build.py")
    return root


@pytest.fixture
def index(tmp_path):
    with FileIndex(tmp_path / "data" / "search.db", environment=IndexEnvironment(clock=_clock),
                   options=IndexOptions(flush_seconds=0.05)) as idx:
        yield idx


def _paths(index, text, **kw):
    return [Path(r.path).name for r in index.query(text, limit=50, filters=SearchFilters(**kw))]


def _indexed(index) -> set[str]:
    conn = sqlite3.connect(index._path)
    try:
        return {row[0] for row in conn.execute("SELECT name FROM files")}
    finally:
        conn.close()


# --- schema, pragmas, migrations --------------------------------------------------------------------------------

def test_store_has_spec000_pragmas_schema_and_version(index):
    conn = search_db.connect(index._path)
    pragma = lambda name: conn.execute(f"PRAGMA {name}").fetchone()[0]  # noqa: E731
    assert pragma("journal_mode") == "wal"
    assert pragma("synchronous") == 1 and pragma("busy_timeout") == 5000
    assert pragma("foreign_keys") == 1 and pragma("temp_store") == 2
    tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type IN ('table', 'index')")}
    assert {"files", "roots", "dir_state", "files_fts", "schema_version", "ix_files_name", "ix_files_parent",
            "ix_files_ext_mtime", "ix_files_mtime"} <= tables
    assert "trigram" in conn.execute("SELECT sql FROM sqlite_master WHERE name = 'files_fts'").fetchone()[0]
    assert conn.execute("SELECT version FROM schema_version").fetchone()[0] == search_db.SCHEMA_VERSION
    conn.close()


def test_migration_hook_runs_new_versions_once_and_refuses_newer_files(tmp_path):
    conn = search_db.connect(tmp_path / "s.db")
    search_db.migrate(conn)
    calls = []
    nxt = search_db.SCHEMA_VERSION + 1
    migrations = {**search_db.MIGRATIONS, nxt: lambda c: (calls.append(nxt), c.execute("CREATE TABLE extra (x)"))}
    assert search_db.migrate(conn, migrations, target=nxt) == nxt
    assert search_db.migrate(conn, migrations, target=nxt) == nxt
    assert calls == [nxt]
    with pytest.raises(SchemaTooNew):
        search_db.migrate(conn, target=nxt - 1)
    conn.close()


def test_a_v1_index_gets_the_listing_indexes_and_keeps_its_rows(tmp_path):
    conn = search_db.connect(tmp_path / "s.db")
    search_db.migrate(conn, target=1)
    conn.execute("INSERT INTO roots (id, path, added_at) VALUES (1, 'C:/r', 0)")
    conn.execute("INSERT INTO files (root_id, name, ext, path, size, mtime_ns, is_dir) "
                 "VALUES (1, 'a.pdf', 'pdf', 'C:/r/a.pdf', 1, 5, 0)")
    assert search_db.migrate(conn) == 2
    names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}
    assert {"ix_files_ext_mtime", "ix_files_mtime"} <= names
    assert conn.execute("SELECT count(*) FROM files").fetchone()[0] == 1
    conn.close()


def test_failed_migration_rolls_back(tmp_path):
    conn = search_db.connect(tmp_path / "s.db")

    def broken(c):
        c.execute("CREATE TABLE half_done (x)")
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        search_db.migrate(conn, {1: broken}, target=1)
    assert conn.execute("SELECT name FROM sqlite_master WHERE name = 'half_done'").fetchone() is None
    conn.close()


# --- roots CRUD --------------------------------------------------------------------------------------------------

def test_roots_add_list_remove_and_overlap(index, tree, tmp_path):
    root = index.add_root(tree)
    assert index.add_root(str(tree)) == root  # idempotent
    assert [r.path for r in index.roots()] == [str(tree)]
    with pytest.raises(ValueError, match="overlaps"):
        index.add_root(tree / "docs")
    with pytest.raises(ValueError, match="not a directory"):
        index.add_root(tmp_path / "missing")
    index.scan()
    assert index.stats().files == 5
    index.remove_root(root.id)
    assert index.roots() == [] and index.stats().files == 0 and _paths(index, "report") == []
    with pytest.raises(ValueError, match="unknown"):
        index.remove_root(root.id)


def test_normalize_root_and_drive_discovery_are_injectable():
    assert discover_roots(lambda: ["/", "/", ""]) == [normalize_root("/")]
    if sys.platform == "win32":
        assert normalize_root("C:") == "C:\\"
        assert all(len(d) == 3 for d in discover_roots())  # real fixed drives, e.g. C:\
    else:
        assert discover_roots() == ["/"]


# --- scanner -----------------------------------------------------------------------------------------------------

def test_scan_indexes_tree_and_skips_deny_list(index, tree):
    for secret in (".env", ".env.local", "server.pem", "id.key", "credentials.json", "token.json", "vault.kdbx",
                   "bitwarden_export_2024.json", "Chrome Passwords.csv"):
        _touch(tree / "docs" / secret)
    _touch(tree / "node_modules" / "left-pad" / "index.js")
    _touch(tree / ".git" / "HEAD")
    _touch(tree / "Windows" / "WinSxS" / "big.dll")
    _touch(tree / "Windows" / "notepad.exe")
    index.add_root(tree)
    report = index.scan()
    names = _indexed(index)
    assert {"Annual Report 2024.pdf", "report.txt", "reporting-notes.md", "main.py", "build.py",
            "notepad.exe", "Windows"} <= names
    assert not names & {".env", ".env.local", "server.pem", "id.key", "credentials.json", "token.json",
                        "vault.kdbx", "bitwarden_export_2024.json", "Chrome Passwords.csv",
                        "node_modules", "index.js", ".git", "HEAD", "WinSxS", "big.dll"}
    assert report.errors == 0 and not report.cancelled
    root = index.roots()[0]
    assert root.last_scan_at is not None and root.last_scan_errors == 0


def test_deny_list_is_configurable(tmp_path, tree):
    deny = DEFAULT_DENYLIST.extended(dir_names=("old",), file_patterns=("*.md", "*.py"))
    with FileIndex(tmp_path / "s.db", environment=IndexEnvironment(deny=deny, clock=_clock)) as idx:
        idx.add_root(tree)
        idx.scan()
        assert _indexed(idx) == {"docs", "src", "reports", "Annual Report 2024.pdf", "report.txt"}


def test_permission_error_is_counted_not_raised(tmp_path, tree):
    blocked = str(tree / "src")

    def scandir(path):
        if path == blocked:
            raise PermissionError(path)
        return os.scandir(path)

    with FileIndex(tmp_path / "s.db", environment=IndexEnvironment(scandir=scandir, clock=_clock)) as idx:
        idx.add_root(tree)
        report = idx.scan()
        assert report.errors == 1 and not report.cancelled
        names = _indexed(idx)
        assert "src" in names and "main.py" not in names and "report.txt" in names


def test_missing_root_keeps_its_rows(index, tree):
    index.add_root(tree)
    index.scan()
    moved = tree.with_name("moved")
    tree.rename(moved)
    report = index.scan()
    assert report.errors == 1 and index.stats().files == 5


def _make_dir_link(link: Path, target: Path) -> bool:
    try:
        os.symlink(target, link, target_is_directory=True)
        return True
    except (OSError, NotImplementedError):
        pass
    if sys.platform == "win32":  # symlinks need developer mode; junctions do not
        import _winapi

        _winapi.CreateJunction(str(target), str(link))
        return True
    return False


def test_symlink_or_junction_loop_is_not_followed(index, tree):
    if not _make_dir_link(tree / "src" / "loop", tree):
        pytest.skip("cannot create directory links here")
    index.add_root(tree)
    report = index.scan()
    assert not report.cancelled
    names = [r.path for r in index.query("main.py", limit=50)]
    assert names == [str(tree / "src" / "main.py")]  # once, not once per loop level
    assert "loop" in _indexed(index)  # the link itself is a searchable entry


def test_unicode_names_and_deep_nesting(index, tmp_path):
    root = tmp_path / "u"
    deep = root
    for i in range(120):  # deeper than any sane recursion would like; iterative walk does not care
        deep = deep / f"d{i}"
    try:
        _touch(deep / "deepest.txt")
    except OSError:
        deep = root / "d0" / "d1"
        _touch(deep / "deepest.txt")
    _touch(root / "résumé 履歴書 📄.txt")
    index.add_root(root)
    report = index.scan()
    assert report.errors == 0
    assert _paths(index, "履歴書") == ["résumé 履歴書 📄.txt"]
    assert _paths(index, "RÉSUMÉ") == ["résumé 履歴書 📄.txt"]  # trigram folds non-ASCII case
    assert _paths(index, "deepest") == ["deepest.txt"]


@pytest.mark.skipif(sys.platform in ("win32", "darwin"), reason="needs a filesystem that accepts non-UTF-8 names")
def test_undecodable_name_is_counted_and_skipped(index, tmp_path):
    root = tmp_path / "b"
    root.mkdir()
    try:
        (Path(os.fsencode(root).decode("utf-8")) / os.fsdecode(b"bad\xff.txt")).write_bytes(b"x")
    except OSError:
        pytest.skip("filesystem rejects the name")
    _touch(root / "good.txt")
    index.add_root(root)
    report = index.scan()
    assert report.errors == 1 and _indexed(index) == {"good.txt"}


def test_parallel_roots_each_get_a_worker(tmp_path):
    roots = []
    for i in range(3):
        _touch(tmp_path / f"r{i}" / f"file{i}.txt")
        roots.append(tmp_path / f"r{i}")
    threads: set[str] = set()
    entered = threading.Barrier(3, timeout=10)

    def scandir(path):
        if Path(path) in roots:
            threads.add(threading.current_thread().name)
            entered.wait()  # all three roots are being listed at the same time
        return os.scandir(path)

    with FileIndex(tmp_path / "s.db", environment=IndexEnvironment(scandir=scandir, clock=_clock)) as idx:
        for r in roots:
            idx.add_root(r)
        report = idx.scan()
        assert len(threads) == 3 and len(report.roots) == 3
        assert _indexed(idx) >= {"file0.txt", "file1.txt", "file2.txt"}


def test_progress_reports_counts_and_rate(index, tree):
    index.add_root(tree)
    seen = []
    report = index.scan(progress=seen.append, progress_interval=0)
    assert seen and seen[-1].done and seen[-1].files_seen == report.files_seen > 0
    assert all(p.rate >= 0 for p in seen) and seen[-1].dirs_scanned == report.dirs_scanned


def test_cancel_stops_the_scan_and_keeps_partial_rows_consistent(tmp_path):
    root = tmp_path / "big"
    for i in range(30):
        _touch(root / f"dir{i}" / f"file{i}.txt")
    cancel = threading.Event()
    listed = []

    def scandir(path):
        listed.append(path)
        if len(listed) == 5:
            cancel.set()
        return os.scandir(path)

    with FileIndex(tmp_path / "s.db", environment=IndexEnvironment(scandir=scandir, clock=_clock)) as idx:
        idx.add_root(root)
        report = idx.scan(cancel=cancel)
        assert report.cancelled and len(listed) == 5
        assert idx.roots()[0].last_scan_at is None  # an unfinished scan is not recorded as a scan
        again = idx.scan()  # finishes the job
        assert not again.cancelled and idx.stats().files == 30


def test_second_scan_while_running_raises_busy(tmp_path, tree):
    started, release = threading.Event(), threading.Event()

    def scandir(path):
        started.set()
        release.wait(10)
        return os.scandir(path)

    with FileIndex(tmp_path / "s.db", environment=IndexEnvironment(scandir=scandir, clock=_clock)) as idx:
        idx.add_root(tree)
        worker = threading.Thread(target=idx.scan)
        worker.start()
        assert started.wait(10)
        with pytest.raises(ScanBusy):
            idx.scan()
        with pytest.raises(ScanBusy):
            idx.remove_root(str(tree))
        release.set()
        worker.join(10)


# --- incremental rescan ------------------------------------------------------------------------------------------

def test_unchanged_rescan_lists_nothing_and_writes_nothing(index, tree):
    index.add_root(tree)
    first = index.scan()
    again = index.scan()
    assert again.dirs_scanned == 0 and again.dirs_skipped == first.dirs_scanned and again.upserted == 0


def test_rescan_picks_up_add_rename_delete(index, tree):
    index.add_root(tree)
    index.scan()
    _touch(tree / "src" / "new_module.py")
    (tree / "docs" / "report.txt").rename(tree / "docs" / "summary.txt")
    (tree / "docs" / "old" / "reporting-notes.md").unlink()
    (tree / "docs" / "old").rmdir()
    shutil.rmtree(tree / "src" / "reports")
    report = index.scan()
    names = _indexed(index)
    assert {"new_module.py", "summary.txt"} <= names
    assert not names & {"report.txt", "reporting-notes.md", "old", "reports", "build.py"}
    assert report.deleted >= 5 and report.dirs_skipped >= 1  # tree root re-listed, untouched dirs skipped
    assert _paths(index, "summary") == ["summary.txt"]


def test_racy_directories_are_relisted(tmp_path, tree):
    with FileIndex(tmp_path / "s.db") as idx:  # real clock: the tree was just made, so its mtimes are too recent
        idx.add_root(tree)
        first = idx.scan()
        assert idx.scan().dirs_scanned == first.dirs_scanned


def test_full_rescan_sees_in_place_edits_and_rebuild_starts_over(index, tree):
    index.add_root(tree)
    index.scan()
    target = tree / "src" / "main.py"
    target.write_bytes(b"much longer content now")
    os.utime(target, ns=(target.stat().st_atime_ns, target.stat().st_mtime_ns + 5_000_000_000))
    index.scan()  # incremental: the folder's entries did not change, so the edit waits for watchdog or a full scan
    assert index.query("main.py")[0].size == 1
    index.full_scan()
    assert index.query("main.py")[0].size == len(b"much longer content now")
    report = index.rebuild()
    assert report.upserted == 9 and index.stats().files == 5 and _paths(index, "main") == ["main.py"]


def test_directory_replaced_by_file_drops_the_old_subtree(index, tree):
    index.add_root(tree)
    index.scan()
    shutil.rmtree(tree / "src" / "reports")
    _touch(tree / "src" / "reports", b"now a file")
    index.scan()
    assert "build.py" not in _indexed(index)
    [hit] = index.query("reports")
    assert not hit.is_dir


# --- query -------------------------------------------------------------------------------------------------------

@pytest.fixture
def ranked(index, tmp_path):
    root = tmp_path / "q"
    _touch(root / "budget" / "notes.txt")             # path-only match for "budget"
    _touch(root / "misc" / "family budget.xlsx")      # name contains
    _touch(root / "misc" / "budget-2023.pdf")         # name prefix
    _touch(root / "misc" / "budget")                  # exact name (a file called "budget")
    old = _touch(root / "misc" / "budget-2019.pdf")   # prefix, older
    os.utime(old, (1_500_000_000, 1_500_000_000))
    index.add_root(root)
    index.scan()
    return index


def test_ranking_exact_then_prefix_then_name_then_path(ranked):
    results = ranked.query("budget", limit=10)
    assert [(Path(r.path).name, r.tier) for r in results][2:] == [
        ("budget-2023.pdf", 1), ("budget-2019.pdf", 1),  # same name length: newest first
        ("family budget.xlsx", 2),                       # name contains
        ("notes.txt", 3),                                # only its folder matches
    ]
    exact = {(Path(r.path).name, r.is_dir, r.tier) for r in results[:2]}
    assert exact == {("budget", False, 0), ("budget", True, 0)}  # the file and the folder named exactly "budget"


def test_query_is_case_insensitive_and_needs_every_word(ranked):
    assert _paths(ranked, "BUDGET 2023") == ["budget-2023.pdf"]
    assert _paths(ranked, "family xlsx") == ["family budget.xlsx"]
    assert _paths(ranked, "family pdf") == []


def test_filters_ext_modified_after_root(ranked, tmp_path):
    assert set(_paths(ranked, "budget", ext="PDF")) == {"budget-2023.pdf", "budget-2019.pdf"}
    assert set(_paths(ranked, "budget", ext=[".xlsx", "pdf"])) == {"budget-2023.pdf", "budget-2019.pdf",
                                                                    "family budget.xlsx"}
    recent = _paths(ranked, "budget", modified_after=1_600_000_000)
    assert "budget-2019.pdf" not in recent and "budget-2023.pdf" in recent
    assert _paths(ranked, "2019", modified_after=datetime(2018, 1, 1, tzinfo=UTC)) == []
    other = tmp_path / "other"
    _touch(other / "budget-other.txt")
    ranked.add_root(other)
    ranked.scan()
    assert _paths(ranked, "budget", root=str(other)) == ["budget-other.txt"]
    with pytest.raises(ValueError):
        ranked.query("budget", filters=SearchFilters(root=999))


def test_short_queries_use_name_prefix(ranked):
    assert set(_paths(ranked, "bu")) == {"budget", "budget-2023.pdf", "budget-2019.pdf"}
    assert _paths(ranked, "et") == []  # 1-2 chars: prefix only, no substring
    assert len(ranked.query("b", limit=2)) == 2


def test_words_may_match_folder_names_and_separators(ranked):
    assert _paths(ranked, "misc 2023") == ["budget-2023.pdf"]  # "misc" only in the folder: tier 3
    assert _paths(ranked, "misc" + os.sep + "budget-20") == ["budget-2023.pdf", "budget-2019.pdf"]
    assert {r.tier for r in ranked.query("misc 2023")} == {3}


def test_mixed_short_and_long_words(ranked):
    assert _paths(ranked, "budget 23") == ["budget-2023.pdf"]


def test_special_characters_are_literal(index, tmp_path):
    root = tmp_path / "s"
    odd = "odd 'quoted' 100%_done (v2).txt"  # Windows forbids `"` in names; queries may still contain it
    _touch(root / odd)
    _touch(root / "plain.txt")
    index.add_root(root)
    index.scan()
    for text in ('"quoted"', "100%_done", "(v2)", "OR", "AND NOT", "*", "%_"):
        index.query(text)  # never an FTS syntax error
    assert _paths(index, "100%_d") == [odd]
    assert _paths(index, "0%") == []


def test_results_carry_snippet_and_highlights(ranked):
    [hit] = ranked.query("ily BUD", limit=1)
    assert hit.tier == 2
    assert [hit.path[s:e] for s, e in hit.highlights] == ["ily", "bud"]
    assert hit.snippet.endswith("fam[ily] [bud]get.xlsx")
    assert hit.modified > 0 and hit.ext == "xlsx" and not hit.is_dir and hit.score > 0


def test_query_budget_bounds_the_slow_tiers(tmp_path, ranked):
    with FileIndex(ranked._path, options=IndexOptions(query_budget_s=0)) as no_time:
        assert {r.tier for r in no_time.query("budget")} == {0}


def test_empty_and_invalid_queries(ranked):
    assert ranked.query("   ") == []
    with pytest.raises(ValueError):
        ranked.query("budget", limit=0)


def test_queries_work_while_a_scan_is_writing(tmp_path):
    root = tmp_path / "w"
    for i in range(200):
        _touch(root / f"d{i % 10}" / f"item{i}.txt")
    seen_during_scan = []
    with FileIndex(tmp_path / "s.db", environment=IndexEnvironment(clock=_clock),
                   options=IndexOptions(batch_rows=10, flush_seconds=0.01)) as idx:
        idx.add_root(root)
        idx.scan(progress=lambda p: seen_during_scan.append(len(idx.query("item", limit=500))),
                 progress_interval=0)
        assert seen_during_scan and len(idx.query("item", limit=500)) == 200


# --- writer ------------------------------------------------------------------------------------------------------

@contextmanager
def _writer(tmp_path, **kw):
    path = tmp_path / "w.db"
    FileIndex(path).close()
    conn = search_db.connect(path)
    conn.execute("INSERT INTO roots (id, path, added_at) VALUES (1, 'R', 0)")
    writer = BatchWriter(lambda: search_db.connect(path), sep="/", options=WriterOptions(**kw))
    writer.start()
    try:
        yield writer, conn
    finally:
        conn.close()


def _row(name: str, parent: str = "R"):
    return (UPSERT, (1, parent, name, "txt", f"{parent}/{name}", 1, 1, 0))


def test_writer_commits_every_n_rows(tmp_path):
    with _writer(tmp_path, batch_rows=3, flush_seconds=60) as (writer, conn):
        writer.put([_row("a"), _row("b"), _row("c")])
        deadline = time.monotonic() + 5
        while conn.execute("SELECT COUNT(*) FROM files").fetchone()[0] < 3 and time.monotonic() < deadline:
            time.sleep(0.01)
        assert conn.execute("SELECT COUNT(*) FROM files").fetchone()[0] == 3  # visible before close()
        writer.put([_row("d")])
        writer.close()
        assert conn.execute("SELECT COUNT(*) FROM files").fetchone()[0] == 4  # close flushes the rest
        assert writer.stats.commits == 2


def test_writer_commits_after_flush_seconds(tmp_path):
    with _writer(tmp_path, batch_rows=10_000, flush_seconds=0.05) as (writer, conn):
        writer.put([_row("a")])
        deadline = time.monotonic() + 5
        while conn.execute("SELECT COUNT(*) FROM files").fetchone()[0] == 0 and time.monotonic() < deadline:
            time.sleep(0.01)
        assert conn.execute("SELECT COUNT(*) FROM files").fetchone()[0] == 1
        writer.close()


def test_writer_applies_ops_in_order_and_deletes_subtrees(tmp_path):
    with _writer(tmp_path) as (writer, conn):
        writer.put([_row("dir"), _row("x", "R/dir"), _row("y", "R/dir/sub"), _row("dirt"),
                    (DELETE_TREE, ("R/dir",)), _row("dir")])
        writer.close()
        paths = {row[0] for row in conn.execute("SELECT path FROM files")}
        assert paths == {"R/dir", "R/dirt"}  # sibling with the same prefix survives; re-added after the delete
        assert conn.execute("SELECT COUNT(*) FROM files_fts WHERE files_fts MATCH '\"dirt\"'").fetchone()[0] == 1


def test_writer_failure_reaches_the_producer(tmp_path):
    with _writer(tmp_path) as (writer, _conn):
        writer.put([(UPSERT, (99, "R", "x", "", "R/x", 0, 0, 0))])  # unknown root: foreign key error
        with pytest.raises(RuntimeError, match="writer stopped"):
            for _ in range(500):
                writer.put([_row("y")])
                time.sleep(0.01)
        with pytest.raises(RuntimeError):
            writer.close()
