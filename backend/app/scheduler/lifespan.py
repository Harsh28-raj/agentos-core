"""App wiring for background work (SPEC-P1.8): opens `collectors.db`, registers the collector jobs, runs the scheduler.

The collectors package is self-contained, so the app creates and tunes its engine here and injects it. Whether this
runs at all is the caller's choice (`config.SCHEDULER_ENABLED` in `main.py`).
"""
from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

import anyio
from sqlalchemy import create_engine

from app.collectors import (
    DB_FILENAME,
    AppUsageCollector,
    Collector,
    CollectorsRuntime,
    ProcessSnapshot,
    ScheduledJob,
    SystemSample,
)
from app.db import sqlite_tuning
from app.scheduler.scheduler import Scheduler

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Background:
    """Stored in `app.state.background` (None when the scheduler is disabled)."""
    scheduler: Scheduler
    collectors: CollectorsRuntime


def collectors_db_path() -> Path:
    """`<data dir>/collectors.db` (also read by the Health extension, SPEC-P2.5)."""
    from app.platform import current
    return current().ensure_dirs() / DB_FILENAME


@asynccontextmanager
async def background_jobs(db_path: Path | None = None, *, system: Collector[SystemSample] | None = None,
                          processes: Collector[ProcessSnapshot] | None = None,
                          extra_jobs: Sequence[ScheduledJob] = (),
                          app_usage: AppUsageCollector | None = None) -> AsyncIterator[Background]:
    """Runs the scheduler with the collector jobs (plus the app's `extra_jobs`) until exit. Collectors are
    injectable for tests. `app_usage` (desktop only, SPEC-P6.4) adds the foreground-window job."""
    path = db_path or await anyio.to_thread.run_sync(collectors_db_path)
    engine = create_engine(f"sqlite:///{path.as_posix()}")
    sqlite_tuning.install(engine)
    try:
        collectors = await CollectorsRuntime.open(engine, system=system, processes=processes, app_usage=app_usage)
        scheduler = Scheduler()
        for spec in (*collectors.jobs(), *extra_jobs):
            scheduler.register(spec.name, spec.job, spec.interval_s, spec.jitter_s)
        await scheduler.start()
        try:
            yield Background(scheduler, collectors)
        finally:
            await scheduler.stop()
            await collectors.aclose()
    finally:
        engine.dispose()
