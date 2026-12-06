"""The collectors' periodic jobs and the runtime the host wires into its scheduler (SPEC-P1.8, D-40)."""
from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Generic, TypeVar

import anyio
from sqlalchemy.engine import Engine

from .app_usage import SAMPLE_INTERVAL_S, AppInterval, AppUsageCollector
from .base import Collector, ScheduledJob
from .models import ProcessSnapshot, SystemSample
from .store import CollectorStore
from .system import ProcessCollector, SystemCollector, utc_now
from .writer import BatchPolicy, BatchWriter

logger = logging.getLogger(__name__)

T = TypeVar("T")

MINUTE_S = 60.0
DAY_S = 24 * 60 * MINUTE_S
SYSTEM_INTERVAL_S, SYSTEM_JITTER_S = 30.0, 5.0  # FINAL_PLAN §6.2
PROCESS_INTERVAL_S, PROCESS_JITTER_S = 5 * MINUTE_S, 30.0  # D-40: a full process scan is too costly for 30 s
RETENTION_INTERVAL_S, RETENTION_JITTER_S = DAY_S, MINUTE_S
RETENTION_DAYS = 30  # FINAL_PLAN §6.2
APP_USAGE_BATCH = BatchPolicy(max_rows=20, max_age_s=60.0)  # app switches are bursty; a minute of delay is fine


@dataclass(frozen=True, slots=True)
class CollectorOptions:
    retention_days: int = RETENTION_DAYS
    system_batch: BatchPolicy = field(default_factory=BatchPolicy)  # ≈ one write per 5 min at 30 s sampling
    now: Callable[[], datetime] = utc_now


class CollectJob(Generic[T]):
    """Takes one sample and buffers it; the writer flushes in batches."""

    def __init__(self, collector: Collector[T], writer: BatchWriter[T]) -> None:
        self._collector = collector
        self._writer = writer

    async def run(self) -> None:
        sample = await self._collector.collect()
        if sample is not None:
            await self._writer.add(sample)


class RetentionJob:
    """Deletes samples older than `days`."""

    def __init__(self, store: CollectorStore, days: int, now: Callable[[], datetime] = utc_now) -> None:
        self._store = store
        self._days = days
        self._now = now

    async def run(self) -> None:
        deleted = await self._store.purge_older_than(self._now() - timedelta(days=self._days))
        if deleted:
            logger.info("collectors retention: deleted %d row(s) older than %d days", deleted, self._days)


class CollectorsRuntime:
    """Everything the host needs: the jobs to schedule, read access (`store`) and a final flush (`aclose`)."""

    def __init__(self, store: CollectorStore, system: Collector[SystemSample], processes: Collector[ProcessSnapshot],
                 options: CollectorOptions, app_usage: AppUsageCollector | None = None) -> None:
        self.store = store
        self._app_usage = app_usage
        system_writer = BatchWriter(store.insert_system_samples, options.system_batch)
        process_writer = BatchWriter(store.insert_process_snapshots, BatchPolicy(max_rows=1))  # one scan = one write
        self._writers: tuple[BatchWriter[Any], ...] = (system_writer, process_writer)
        self._jobs = (
            ScheduledJob("system.sample", CollectJob(system, system_writer), SYSTEM_INTERVAL_S, SYSTEM_JITTER_S),
            ScheduledJob("system.processes", CollectJob(processes, process_writer), PROCESS_INTERVAL_S,
                         PROCESS_JITTER_S),
            ScheduledJob("collectors.retention", RetentionJob(store, options.retention_days, options.now),
                         RETENTION_INTERVAL_S, RETENTION_JITTER_S),
        )
        if app_usage is not None:  # desktop only: the host passes it (SPEC-P6.4)
            self._app_writer: BatchWriter[AppInterval] = BatchWriter(store.insert_app_intervals, APP_USAGE_BATCH)
            self._writers += (self._app_writer,)
            self._jobs += (ScheduledJob(app_usage.name, CollectJob(app_usage, self._app_writer), SAMPLE_INTERVAL_S),)

    @classmethod
    async def open(cls, engine: Engine, *, system: Collector[SystemSample] | None = None,
                   processes: Collector[ProcessSnapshot] | None = None,
                   options: CollectorOptions | None = None,
                   app_usage: AppUsageCollector | None = None) -> CollectorsRuntime:
        """Creates the schema if missing; real psutil collectors unless others are injected."""
        store = CollectorStore(engine)
        await anyio.to_thread.run_sync(store.create_schema)
        return cls(store, system or SystemCollector(), processes or ProcessCollector(), options or CollectorOptions(),
                   app_usage)

    def jobs(self) -> tuple[ScheduledJob, ...]:
        return self._jobs

    async def aclose(self) -> None:
        """Writes buffered samples and refreshes planner statistics. Call after the scheduler has stopped."""
        if self._app_usage is not None and (last := self._app_usage.close()) is not None:
            self._app_writer.buffer(last)  # the open interval; the flush below writes it
        for writer in self._writers:
            try:
                await writer.flush()
            except Exception:  # shutdown goes on: losing a few minutes of samples is acceptable, a hung exit is not
                logger.exception("could not write %d buffered sample(s) on shutdown", len(writer))
        await self.store.optimize()
