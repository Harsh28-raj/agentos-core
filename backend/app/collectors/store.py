"""SQL for `collectors.db` (SPEC-P1.8). The engine is injected; the host tunes it (WAL etc.) before passing it in.

Writes are serialised by one lock, so there is a single writer per file, and run in a worker thread. Reads are plain
blocking functions: call them through `anyio.to_thread` from async code. WAL lets them run during a write.
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Sequence
from dataclasses import asdict
from datetime import UTC, datetime
from itertools import groupby
from typing import Any

import anyio
from sqlalchemy import Table, delete, func, insert, select, text
from sqlalchemy.engine import Engine

from .app_usage import MAX_INTERVAL_S, AppInterval, intervals_from_rows
from .models import (
    TABLES,
    DiskUsage,
    ProcessSnapshot,
    ProcessUsage,
    SystemSample,
    app_usage,
    metadata,
    process_samples,
    system_samples,
)

logger = logging.getLogger(__name__)

# A daily run deletes ≈ 5.8k rows; after a long pause there can be far more. Batches keep each write transaction (and
# the write lock) short, so new samples are never held up for long (CODING_RULES §8).
PURGE_BATCH_ROWS = 5000


def _epoch(ts: datetime) -> int:
    return int(ts.timestamp())


def _when(epoch: int) -> datetime:
    return datetime.fromtimestamp(epoch, UTC)


def _system_row(s: SystemSample) -> dict[str, Any]:
    row = asdict(s)
    row.update(ts=_epoch(s.ts), disks=[asdict(d) for d in s.disks])
    return row


def _system_sample(row: Any) -> SystemSample:
    return SystemSample(ts=_when(row.ts), cpu_percent=row.cpu_percent, ram_percent=row.ram_percent,
                        ram_used_bytes=row.ram_used_bytes, ram_total_bytes=row.ram_total_bytes,
                        disks=tuple(DiskUsage(**d) for d in row.disks), battery_percent=row.battery_percent,
                        battery_plugged=row.battery_plugged)


def _snapshots(rows: Sequence[Any]) -> list[ProcessSnapshot]:
    """Rows ordered by (ts, id) → one snapshot per scan."""
    return [ProcessSnapshot(_when(ts), tuple(ProcessUsage(r.pid, r.name, r.cpu_percent, r.rss_bytes) for r in group))
            for ts, group in groupby(rows, key=lambda r: r.ts)]


def _between(table: Table, start: datetime, end: datetime) -> Any:
    return table.c.ts >= _epoch(start), table.c.ts < _epoch(end)


class CollectorStore:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self._write_lock = asyncio.Lock()

    def create_schema(self) -> None:
        metadata.create_all(self.engine)

    # --- writes (one writer) ------------------------------------------------------------------------------------
    async def insert_system_samples(self, samples: Sequence[SystemSample]) -> None:
        await self._write([(insert(system_samples), [_system_row(s) for s in samples])])

    async def insert_process_snapshots(self, snapshots: Sequence[ProcessSnapshot]) -> None:
        rows = [{"ts": _epoch(snap.ts), **asdict(p)} for snap in snapshots for p in snap.processes]
        await self._write([(insert(process_samples), rows)])

    async def insert_app_intervals(self, intervals: Sequence[AppInterval]) -> None:
        rows = [{"ts": _epoch(i.start), "end_ts": _epoch(i.end), "app": i.app[:260], "title_hash": i.title_hash}
                for i in intervals]
        await self._write([(insert(app_usage), rows)])

    async def purge_older_than(self, cutoff: datetime, batch_rows: int = PURGE_BATCH_ROWS) -> int:
        """Deletes samples older than `cutoff` from every table in bounded batches; returns how many rows."""
        total = 0
        for table in TABLES:
            while True:
                old_ids = select(table.c.id).where(table.c.ts < _epoch(cutoff)).limit(batch_rows).scalar_subquery()
                deleted = await self._write([(delete(table).where(table.c.id.in_(old_ids)), None)])
                total += deleted
                if deleted < batch_rows:
                    break
        return total

    async def optimize(self) -> None:
        """`PRAGMA optimize` before closing. Never raises."""
        try:
            await self._write([(text("PRAGMA optimize"), None)])
        except Exception as e:  # shutdown housekeeping must not fail the shutdown
            logger.warning("PRAGMA optimize on collectors.db failed: %s", e)

    async def _write(self, statements: list[tuple[Any, list[dict[str, Any]] | None]]) -> int:
        statements = [(stmt, params) for stmt, params in statements if params is None or params]
        if not statements:
            return 0
        async with self._write_lock:
            return await anyio.to_thread.run_sync(self._execute, statements)

    def _execute(self, statements: list[tuple[Any, list[dict[str, Any]] | None]]) -> int:
        count = 0
        with self.engine.begin() as conn:  # one transaction per batch
            for statement, params in statements:
                result = conn.execute(statement, params) if params is not None else conn.execute(statement)
                count += max(result.rowcount, 0)
        return count

    # --- reads (blocking) ---------------------------------------------------------------------------------------
    def latest_system_sample(self) -> SystemSample | None:
        query = select(system_samples).order_by(system_samples.c.ts.desc(), system_samples.c.id.desc()).limit(1)
        with self.engine.connect() as conn:
            row = conn.execute(query).first()
        return _system_sample(row) if row else None

    def system_samples_between(self, start: datetime, end: datetime, limit: int | None = None) -> list[SystemSample]:
        """Samples with `start <= ts < end`, oldest first."""
        query = (select(system_samples).where(*_between(system_samples, start, end))
                 .order_by(system_samples.c.ts, system_samples.c.id).limit(limit))
        with self.engine.connect() as conn:
            return [_system_sample(row) for row in conn.execute(query)]

    def latest_process_snapshot(self) -> ProcessSnapshot | None:
        latest = select(func.max(process_samples.c.ts)).scalar_subquery()
        query = select(process_samples).where(process_samples.c.ts == latest).order_by(process_samples.c.id)
        with self.engine.connect() as conn:
            snapshots = _snapshots(conn.execute(query).all())
        return snapshots[0] if snapshots else None

    def process_snapshots_between(self, start: datetime, end: datetime) -> list[ProcessSnapshot]:
        """Scans with `start <= ts < end`, oldest first."""
        query = (select(process_samples).where(*_between(process_samples, start, end))
                 .order_by(process_samples.c.ts, process_samples.c.id))
        with self.engine.connect() as conn:
            return _snapshots(conn.execute(query).all())

    def app_intervals_between(self, start: datetime, end: datetime) -> list[AppInterval]:
        """Intervals that overlap [start, end), oldest first (not clipped; `summarize` clips)."""
        lower = _epoch(start) - int(MAX_INTERVAL_S) - 1  # no interval is longer, so the ts index bounds the scan
        query = (select(app_usage).where(app_usage.c.ts >= lower, app_usage.c.ts < _epoch(end),
                                         app_usage.c.end_ts > _epoch(start))
                 .order_by(app_usage.c.ts, app_usage.c.id))
        with self.engine.connect() as conn:
            return intervals_from_rows(conn.execute(query).all())
