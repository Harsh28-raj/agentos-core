"""Live updates and scheduled rescans of the filename index (SPEC-P4.1b). Real watchdog observers on tmp dirs."""
from __future__ import annotations

import asyncio
import sqlite3
import threading
import time
from pathlib import Path

import pytest
from watchdog.events import EventsLostEvent

from app.search import FileIndex, IndexEnvironment, ScanBusy
from app.search.jobs import FullScanMarker, RescanJob, RescanOptions
from app.search.watch import ChangePlanner, IndexWatcher, WatchOptions

TIMEOUT_S = 10.0
FAST = WatchOptions(debounce_s=0.2, retry_s=0.1, health_check_s=0.2)


def _rows(index_path: Path) -> dict[str, int]:
    with sqlite3.connect(index_path) as conn:
        return dict(conn.execute("SELECT path, size FROM files"))


def _wait_for(check, timeout_s: float = TIMEOUT_S) -> float:
    """Polls until `check()` is true; returns the seconds it took."""
    started = time.monotonic()
    while not check():
        if time.monotonic() - started > timeout_s:
            raise AssertionError("condition not met in time")
        time.sleep(0.02)
    return time.monotonic() - started


@pytest.fixture
def root(tmp_path) -> Path:
    folder = (tmp_path / "root").resolve()
    (folder / "docs").mkdir(parents=True)
    (folder / "docs" / "old.txt").write_text("x", encoding="utf-8")
    return folder


@pytest.fixture
def setup(tmp_path, root):
    db = tmp_path / "search.db"
    index = FileIndex(db)
    index.add_root(root)
    index.scan()
    watcher = IndexWatcher(index, options=FAST)
    watcher.start()
    time.sleep(0.3)  # let the OS watch settle (FSEvents/ReadDirectoryChangesW start asynchronously)
    yield index, watcher, db
    watcher.stop()
    index.close()


def test_create_modify_rename_delete_are_picked_up(setup, root):
    _, _, db = setup
    new = root / "docs" / "report.pdf"
    new.write_bytes(b"12345")
    latency = _wait_for(lambda: str(new) in _rows(db))
    assert latency < 3.0
    new.write_bytes(b"1234567890")
    _wait_for(lambda: _rows(db).get(str(new)) == 10)
    renamed = root / "docs" / "final.pdf"
    new.rename(renamed)
    _wait_for(lambda: str(renamed) in _rows(db) and str(new) not in _rows(db))
    renamed.unlink()
    _wait_for(lambda: str(renamed) not in _rows(db))


def test_folder_move_replaces_the_subtree(setup, root, tmp_path):
    _, _, db = setup
    (root / "docs" / "sub").mkdir()
    (root / "docs" / "sub" / "deep.txt").write_text("x", encoding="utf-8")
    _wait_for(lambda: str(root / "docs" / "sub" / "deep.txt") in _rows(db))
    (root / "docs").rename(root / "papers")
    _wait_for(lambda: str(root / "papers" / "sub" / "deep.txt") in _rows(db)
              and not any(p.startswith(str(root / "docs")) for p in _rows(db)))
    outside = tmp_path / "outside"
    (outside / "inner").mkdir(parents=True)
    (outside / "inner" / "moved.txt").write_text("x", encoding="utf-8")
    outside.rename(root / "outside")  # moved in from outside the root: walked
    _wait_for(lambda: str(root / "outside" / "inner" / "moved.txt") in _rows(db))


def test_deny_listed_files_are_never_written(setup, root):
    _, _, db = setup
    (root / ".env").write_text("SECRET=1", encoding="utf-8")
    (root / "node_modules" / "pkg").mkdir(parents=True)
    (root / "node_modules" / "pkg" / "index.js").write_text("x", encoding="utf-8")
    notes = root / "notes.txt"
    notes.write_text("x", encoding="utf-8")
    _wait_for(lambda: str(notes) in _rows(db))
    notes.rename(root / "id_rsa")
    marker = root / "marker.txt"
    marker.write_text("x", encoding="utf-8")
    _wait_for(lambda: str(marker) in _rows(db) and str(notes) not in _rows(db))
    rows = _rows(db)
    assert not any(name in p for p in rows for name in (".env", "node_modules", "id_rsa"))


def test_a_burst_is_coalesced_into_few_writes(setup, root):
    index, watcher, db = setup
    applied: list[int] = []
    real_apply = index.apply
    index.apply = lambda ops: applied.append(len(ops)) or real_apply(ops)  # type: ignore[method-assign]
    for i in range(200):
        (root / f"f{i:03}.txt").write_text("x", encoding="utf-8")
    _wait_for(lambda: sum(p.endswith(".txt") and "f" in Path(p).name for p in _rows(db)) >= 200)
    assert len(applied) <= 10 and sum(applied) >= 200


def test_overflow_and_lost_events_fall_back_to_a_rescan(tmp_path, root):
    db = tmp_path / "search.db"
    with FileIndex(db) as index:
        index.add_root(root)
        index.scan()
        watcher = IndexWatcher(index, options=WatchOptions(debounce_s=0.2, max_pending=5, health_check_s=0.2))
        watcher.start()
        try:
            for i in range(40):
                (root / f"burst{i}").mkdir()  # folders: an incremental rescan sees them via the parent's mtime
            _wait_for(lambda: sum("burst" in p for p in _rows(db)) == 40)
            assert watcher.stats.rescans >= 1
            rescans = watcher.stats.rescans
            observer = watcher._observers[index.roots()[0].id][1]
            next(iter(observer.emitters)).queue_event(EventsLostEvent(str(root), is_directory=True))
            _wait_for(lambda: watcher.stats.rescans > rescans)
        finally:
            watcher.stop()


def test_dead_observer_is_replaced_and_its_root_rescanned(setup, root):
    _, watcher, db = setup
    _, observer = next(iter(watcher._observers.values()))
    observer.stop()
    observer.join()
    late = root / "while-dead"
    late.mkdir()
    _wait_for(lambda: str(late) in _rows(db))
    _, replacement = next(iter(watcher._observers.values()))
    assert replacement is not observer and replacement.is_alive()


def test_changes_during_a_scan_are_applied_after_it(tmp_path, root):
    gate, entered = threading.Event(), threading.Event()

    def slow_scandir(path):
        entered.set()
        gate.wait(TIMEOUT_S)
        import os
        return os.scandir(path)

    db = tmp_path / "search.db"
    with FileIndex(db) as index:
        index.add_root(root)
        index.scan()
        slow = FileIndex(db, environment=IndexEnvironment(scandir=slow_scandir))
        slow._scan_lock = index._scan_lock  # same process-wide lock, as one FileIndex would have
        watcher = IndexWatcher(index, options=FAST)
        watcher.start()
        scan = threading.Thread(target=slow.full_scan)
        try:
            time.sleep(0.3)
            scan.start()
            assert entered.wait(TIMEOUT_S)
            new = root / "during-scan.txt"
            new.write_text("x", encoding="utf-8")
            time.sleep(1.0)
            assert str(new) not in _rows(db)  # held back while the scan owns the writer
            gate.set()
            scan.join(TIMEOUT_S)
            _wait_for(lambda: str(new) in _rows(db))
        finally:
            gate.set()
            watcher.stop()
            slow.close()


def test_start_and_stop_are_idempotent_and_stop_joins_threads(tmp_path, root):
    with FileIndex(tmp_path / "search.db") as index:
        index.add_root(root)
        watcher = IndexWatcher(index, options=FAST)
        watcher.start()
        watcher.start()
        assert len(watcher._observers) == 1
        observers = [o for _, o in watcher._observers.values()]
        watcher.stop()
        watcher.stop()
        assert not watcher.is_running and not any(o.is_alive() for o in observers)
        assert not [t for t in threading.enumerate() if t.name == "search-watch"]
        watcher.start()
        assert watcher.is_running
        watcher.stop()


def test_large_new_folder_falls_back_to_a_rescan(tmp_path, root):
    big = root / "big"
    big.mkdir()
    for i in range(30):
        (big / f"{i}.txt").write_text("x", encoding="utf-8")
    with FileIndex(tmp_path / "search.db") as index:
        index.add_root(root)
        planner = ChangePlanner(index.roots()[0], index._deny, walk_limit=10)
        with pytest.raises(Exception, match="big"):
            planner.plan([str(big)])


# scheduled rescan ------------------------------------------------------------------------------------------------
class FakeIndex:
    def __init__(self, busy: int = 0, block: threading.Event | None = None) -> None:
        self.calls: list[bool] = []
        self.busy, self.block = busy, block
        self.cancel: threading.Event | None = None

    def scan(self, *, cancel=None):
        return self._scan(False, cancel)

    def full_scan(self, *, cancel=None):
        return self._scan(True, cancel)

    def _scan(self, full, cancel):
        if self.busy:
            self.busy -= 1
            raise ScanBusy("busy")
        self.calls.append(full)
        self.cancel = cancel
        if self.block is not None:
            while not self.block.is_set() and not cancel.is_set():
                time.sleep(0.01)
        from app.search import ScanReport
        return ScanReport((), 0, 0, 0, 0, 0, 0, 0.0, cancelled=cancel.is_set())


def test_job_runs_incremental_then_full_weekly(tmp_path):
    now = [1_000_000.0]
    marker = FullScanMarker(tmp_path / "full-scan")
    fake = FakeIndex()
    job = RescanJob(fake, marker, clock=lambda: now[0])
    asyncio.run(job.run())  # no marker yet: starts the clock, incremental
    now[0] += 6 * 24 * 3600
    asyncio.run(job.run())
    now[0] += 2 * 24 * 3600
    asyncio.run(job.run())
    assert fake.calls == [False, False, True]
    assert marker.read() == now[0]


def test_job_never_overlaps_and_retries_busy(tmp_path):
    block = threading.Event()
    fake = FakeIndex(block=block)
    job = RescanJob(fake, FullScanMarker(tmp_path / "m"), options=RescanOptions(busy_wait_s=0.01))

    async def both():
        first = asyncio.create_task(job.run())
        await asyncio.sleep(0.05)
        await job.run()  # second run while the first is active: skipped
        block.set()
        await first

    asyncio.run(both())
    assert fake.calls == [False] and job.skipped == 1
    busy = FakeIndex(busy=2)
    asyncio.run(RescanJob(busy, FullScanMarker(tmp_path / "m2"),
                          options=RescanOptions(busy_wait_s=0.01)).run())
    assert busy.calls == [False]


def test_job_cancel_stops_the_scan(tmp_path):
    fake = FakeIndex(block=threading.Event())
    job = RescanJob(fake, FullScanMarker(tmp_path / "m"))

    async def cancel_it():
        task = asyncio.create_task(job.run())
        await asyncio.sleep(0.1)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(cancel_it())
    assert fake.cancel is not None and fake.cancel.is_set()


def test_job_runs_a_real_index_scan(tmp_path, root):
    with FileIndex(tmp_path / "search.db") as index:
        index.add_root(root)
        asyncio.run(RescanJob(index, FullScanMarker(tmp_path / "m")).run())
        assert str(root / "docs" / "old.txt") in _rows(tmp_path / "search.db")
