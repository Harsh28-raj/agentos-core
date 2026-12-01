"""Collectors package (SPEC-P1.8): sample shapes (fake psutil), batching, store, retention, reads, app wiring."""
import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace as NS

import pytest
from sqlalchemy import create_engine, func, select, text

from app.collectors import (
    BatchPolicy,
    BatchWriter,
    CollectorOptions,
    CollectorsRuntime,
    CollectorStore,
    DiskUsage,
    ProcessCollector,
    ProcessSnapshot,
    ProcessUsage,
    SystemCollector,
    SystemSample,
)
from app.collectors.models import process_samples, system_samples
from app.db import sqlite_tuning
from app.scheduler.lifespan import background_jobs

NOW = datetime(2026, 12, 2, 12, 0, 0, tzinfo=UTC)


def proc(pid, name, cpu, rss=1000):
    return NS(info={"pid": pid, "name": name, "cpu_percent": cpu, "memory_info": NS(rss=rss)})


class FakePsutil:
    """Just the psutil calls the collectors make."""

    def __init__(self, battery=NS(percent=81.0, power_plugged=True)):
        self.battery = battery

    def cpu_percent(self, interval=None):
        assert interval is None  # never blocks a thread for a measuring interval
        return 12.5

    def cpu_count(self):
        return 4

    def virtual_memory(self):
        return NS(percent=63.0, used=6_000, total=16_000)

    def disk_partitions(self, all=False):
        return [NS(mountpoint="C:\\", fstype="NTFS", opts="rw,fixed"),
                NS(mountpoint="D:\\", fstype="", opts="cdrom"),
                NS(mountpoint="E:\\", fstype="FAT32", opts="rw,removable"),
                NS(mountpoint="F:\\", fstype="NTFS", opts="rw,fixed")]

    def disk_usage(self, mount):
        if mount == "F:\\":
            raise PermissionError("not ready")
        return NS(total=500, used=450, percent=90.0)

    def process_iter(self, attrs):
        return [proc(0, "System Idle Process", 380.0), proc(10, "chrome.exe", 40.0, rss=9),
                proc(11, "code.exe", 80.0), proc(12, "gone.exe", None), proc(13, "a.exe", 4.0),
                proc(14, "b.exe", 2.0), proc(15, "c.exe", 1.0), proc(16, "d.exe", 0.0),
                proc(17, "memhog.exe", 0.0, rss=10**9)]

    def sensors_battery(self):
        return self.battery


def system_sample(ts: datetime, cpu: float = 10.0) -> SystemSample:
    return SystemSample(ts=ts, cpu_percent=cpu, ram_percent=50.0, ram_used_bytes=1, ram_total_bytes=2,
                        disks=(DiskUsage("C:\\", 100, 50, 50.0),), battery_percent=None)


def snapshot(ts: datetime, *names: str) -> ProcessSnapshot:
    return ProcessSnapshot(ts, tuple(ProcessUsage(i + 1, n, 10.0 - i, 42) for i, n in enumerate(names)))


@pytest.fixture
def engine(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'collectors.db').as_posix()}")
    sqlite_tuning.install(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def store(engine):
    store = CollectorStore(engine)
    store.create_schema()
    return store


def count_rows(engine, table) -> int:
    with engine.connect() as conn:
        return conn.execute(select(func.count()).select_from(table)).scalar()


# --- collectors -------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("cls", [SystemCollector, ProcessCollector])
def test_first_snapshot_only_primes_cpu_counters(cls):
    collector = cls(FakePsutil(), now=lambda: NOW)
    assert collector.snapshot() is None
    assert collector.snapshot() is not None


def test_system_sample_shape():
    collector = SystemCollector(FakePsutil(), now=lambda: NOW)
    collector.snapshot()
    s = asyncio.run(collector.collect())  # through anyio.to_thread
    assert (s.ts, s.cpu_percent, s.ram_percent, s.ram_used_bytes, s.ram_total_bytes) == (NOW, 12.5, 63.0, 6000, 16000)
    assert s.disks == (DiskUsage("C:\\", 500, 450, 90.0),)  # fixed only; cdrom, removable, unreadable skipped
    assert (s.battery_percent, s.battery_plugged) == (81.0, True)


def test_no_battery_gives_none():
    no_sensor = NS(**{k: getattr(FakePsutil(), k) for k in ("cpu_percent", "virtual_memory", "disk_partitions",
                                                            "disk_usage")})
    for ps in (FakePsutil(battery=None), no_sensor):
        collector = SystemCollector(ps, now=lambda: NOW)
        collector.snapshot()
        s = collector.snapshot()
        assert (s.battery_percent, s.battery_plugged) == (None, None)


def test_process_snapshot_top_by_cpu_and_memory():
    collector = ProcessCollector(FakePsutil(), top_n=3, now=lambda: NOW)
    collector.snapshot()
    snap = collector.snapshot()
    assert snap.ts == NOW
    # top 3 by CPU, then the top 3 by memory not already listed (memhog, code, a); idle pid 0 and unreadable skipped
    assert [p.name for p in snap.processes] == ["code.exe", "chrome.exe", "a.exe", "memhog.exe"]
    assert snap.processes[0] == ProcessUsage(11, "code.exe", 20.0, 1000)  # 80 % of one core / 4 cores


# --- batching ---------------------------------------------------------------------------------------------------

class Sink:
    def __init__(self, fail=False):
        self.batches, self.fail = [], fail

    async def __call__(self, items):
        if self.fail:
            raise OSError("disk full")
        self.batches.append(list(items))


def test_writer_flushes_at_batch_size():
    async def main():
        sink = Sink()
        writer = BatchWriter(sink, BatchPolicy(max_rows=3, max_age_s=1000), clock=lambda: 0.0)
        for i in range(7):
            await writer.add(i)
        return sink.batches, len(writer)

    assert asyncio.run(main()) == ([[0, 1, 2], [3, 4, 5]], 1)


def test_writer_flushes_when_oldest_item_is_too_old():
    clock = [0.0]

    async def main():
        sink = Sink()
        writer = BatchWriter(sink, BatchPolicy(max_rows=100, max_age_s=300), clock=lambda: clock[0])
        await writer.add("a")
        clock[0] = 299
        await writer.add("b")
        assert sink.batches == []
        clock[0] = 300
        await writer.add("c")
        return sink.batches

    assert asyncio.run(main()) == [["a", "b", "c"]]


def test_writer_keeps_items_when_the_write_fails_and_stays_bounded():
    async def main():
        sink = Sink(fail=True)
        writer = BatchWriter(sink, BatchPolicy(max_rows=2, max_buffered=4), clock=lambda: 0.0)
        await writer.add(1)
        with pytest.raises(OSError):
            await writer.add(2)
        assert len(writer) == 2  # kept for the next attempt
        for i in (3, 4, 5):
            with pytest.raises(OSError):
                await writer.add(i)
        assert len(writer) == 4  # bounded: the oldest item was dropped
        sink.fail = False
        await writer.flush()
        return sink.batches, len(writer)

    assert asyncio.run(main()) == ([[2, 3, 4, 5]], 0)


def test_batch_policy_rejects_bad_sizes():
    with pytest.raises(ValueError):
        BatchPolicy(max_rows=0)
    with pytest.raises(ValueError):
        BatchPolicy(max_rows=10, max_buffered=5)


# --- store ------------------------------------------------------------------------------------------------------

def test_store_round_trip_indexes_and_wal(store, engine):
    asyncio.run(store.insert_system_samples([system_sample(NOW - timedelta(seconds=30)), system_sample(NOW, 99.0)]))
    assert store.latest_system_sample() == system_sample(NOW, 99.0)  # disks rebuilt from JSON
    with engine.connect() as conn:
        assert conn.execute(text("PRAGMA journal_mode")).scalar() == "wal"
        for table in ("system_samples", "process_samples"):
            indexes = {r[1] for r in conn.execute(text(f"PRAGMA index_list('{table}')"))}
            assert f"ix_{table}_ts" in indexes


def test_empty_store_reads(store):
    assert store.latest_system_sample() is None and store.latest_process_snapshot() is None
    assert store.system_samples_between(NOW - timedelta(days=1), NOW) == []
    assert store.process_snapshots_between(NOW - timedelta(days=1), NOW) == []
    asyncio.run(store.insert_system_samples([]))  # empty batches are a no-op


def test_system_samples_between_is_half_open_ordered_and_limited(store):
    stamps = [NOW + timedelta(minutes=m) for m in (3, 0, 1, 2)]
    asyncio.run(store.insert_system_samples([system_sample(ts) for ts in stamps]))
    got = store.system_samples_between(NOW, NOW + timedelta(minutes=3))
    assert [s.ts for s in got] == [NOW, NOW + timedelta(minutes=1), NOW + timedelta(minutes=2)]
    assert len(store.system_samples_between(NOW, NOW + timedelta(hours=1), limit=2)) == 2


def test_process_snapshots_round_trip(store, engine):
    first, second = snapshot(NOW, "a.exe", "b.exe"), snapshot(NOW + timedelta(minutes=5), "c.exe")
    asyncio.run(store.insert_process_snapshots([first, second]))
    assert count_rows(engine, process_samples) == 3  # one row per process
    assert store.latest_process_snapshot() == second
    assert store.process_snapshots_between(NOW, NOW + timedelta(minutes=5)) == [first]
    assert store.process_snapshots_between(NOW, NOW + timedelta(hours=1)) == [first, second]


def test_retention_deletes_only_old_rows_in_every_table(store):
    old, keep = NOW - timedelta(days=30, hours=1), NOW - timedelta(days=29)

    async def main():
        await store.insert_system_samples([system_sample(NOW - timedelta(days=31)), system_sample(old),
                                           system_sample(keep), system_sample(NOW)])
        await store.insert_process_snapshots([snapshot(old, "old.exe"), snapshot(keep, "new.exe")])
        runtime = CollectorsRuntime(store, SystemCollector(FakePsutil()), ProcessCollector(FakePsutil()),
                                    CollectorOptions(retention_days=30, now=lambda: NOW))
        retention = next(j for j in runtime.jobs() if j.name == "collectors.retention")
        await retention.job.run()
        return retention

    retention = asyncio.run(main())
    assert retention.interval_s == 24 * 3600
    window = (NOW - timedelta(days=60), NOW + timedelta(seconds=1))
    assert [s.ts for s in store.system_samples_between(*window)] == [keep, NOW]
    assert store.process_snapshots_between(*window) == [snapshot(keep, "new.exe")]


def test_purge_deletes_in_bounded_batches(store):
    old = [system_sample(NOW - timedelta(days=40, minutes=m)) for m in range(7)]
    asyncio.run(store.insert_system_samples([*old, system_sample(NOW)]))
    assert asyncio.run(store.purge_older_than(NOW - timedelta(days=30), batch_rows=3)) == 7  # 3 + 3 + 1
    assert [s.ts for s in store.system_samples_between(NOW - timedelta(days=60), NOW + timedelta(1))] == [NOW]


# --- runtime and app wiring -------------------------------------------------------------------------------------

class FakeSystem:
    name = "system"

    def __init__(self):
        self.calls = 0

    async def collect(self):
        self.calls += 1
        return system_sample(NOW + timedelta(seconds=30 * self.calls))


class FakeProcesses:
    name = "processes"

    async def collect(self):
        return snapshot(NOW, "a.exe")


def test_runtime_jobs_batch_and_flush_on_close(engine):
    async def main():
        runtime = await CollectorsRuntime.open(engine, system=FakeSystem(), processes=FakeProcesses(),
                                               options=CollectorOptions(system_batch=BatchPolicy(max_rows=3)))
        jobs = {j.name: j for j in runtime.jobs()}
        assert {n: (j.interval_s, j.jitter_s) for n, j in jobs.items()} == {
            "system.sample": (30.0, 5.0), "system.processes": (300.0, 30.0), "collectors.retention": (86400.0, 60.0)}
        for _ in range(4):
            await jobs["system.sample"].job.run()
        await jobs["system.processes"].job.run()
        written_before_close = count_rows(engine, system_samples), count_rows(engine, process_samples)
        await runtime.aclose()
        return written_before_close

    assert asyncio.run(main()) == (3, 1)  # one batch of 3 samples; each process scan is written at once
    assert count_rows(engine, system_samples) == 4  # the 4th sample was written by aclose


def test_background_jobs_end_to_end(tmp_path):
    db = tmp_path / "collectors.db"

    async def main():
        async with background_jobs(db, system=FakeSystem(), processes=FakeProcesses()) as background:
            assert set(background.scheduler.jobs()) == {"system.sample", "system.processes", "collectors.retention"}
            await background.collectors.store.insert_system_samples([system_sample(NOW)])
            await asyncio.sleep(0)

    asyncio.run(asyncio.wait_for(main(), timeout=5))  # also proves stop() returns although jobs wait up to 1 min
    engine = create_engine(f"sqlite:///{db.as_posix()}")
    try:
        assert count_rows(engine, system_samples) >= 1
        with engine.connect() as conn:
            assert conn.execute(text("PRAGMA journal_mode")).scalar() == "wal"  # tuned by the app
    finally:
        engine.dispose()

