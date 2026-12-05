"""Scheduled rescans of the filename index (SPEC-P4.1b): incremental every few hours, a full rescan once a week.

The host registers it on the core scheduler (P4.5): `scheduler.register(RESCAN_JOB_NAME, RescanJob(index, marker),
RESCAN_INTERVAL_S, RESCAN_JITTER_S)`. The scheduler already skips a tick while a run is active; the job also refuses to
overlap itself and waits out a short `ScanBusy` (the live watcher's writes) before skipping the tick. Cancelling the
task (scheduler stop on shutdown) stops the scan after the current folder.
"""
from __future__ import annotations

import asyncio
import logging
import os
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from .index import ScanBusy, ScanReport

logger = logging.getLogger(__name__)

HOUR_S = 3600.0
RESCAN_JOB_NAME = "search.rescan"
RESCAN_INTERVAL_S, RESCAN_JITTER_S = 6 * HOUR_S, 600.0  # incremental rescans are cheap (SPEC-P4.1 "Measured")
FULL_RESCAN_EVERY_S = 7 * 24 * HOUR_S  # catches in-place edits the watcher missed while the app was closed


class Scannable(Protocol):
    def scan(self, *, cancel: threading.Event | None = None) -> ScanReport: ...
    def full_scan(self, *, cancel: threading.Event | None = None) -> ScanReport: ...


@dataclass(frozen=True, slots=True)
class RescanOptions:
    full_every_s: float = FULL_RESCAN_EVERY_S
    busy_retries: int = 3
    busy_wait_s: float = 5.0


class FullScanMarker:
    """When the last full rescan finished, in a small text file next to search.db (survives restarts)."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def read(self) -> float | None:
        try:
            return float(self._path.read_text(encoding="utf-8").strip())
        except (OSError, ValueError):
            return None

    def write(self, at: float) -> None:
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(repr(at), encoding="utf-8")
        os.replace(tmp, self._path)


class RescanJob:
    """`Job` for `app.scheduler.Scheduler`. The first run without a marker starts the weekly clock (the host's first
    scan just indexed everything) and runs an incremental scan."""

    def __init__(self, index: Scannable, marker: FullScanMarker, *, clock: Callable[[], float] = time.time,
                 options: RescanOptions | None = None) -> None:
        self._index, self._marker, self._clock = index, marker, clock
        self._options = options or RescanOptions()
        self._is_running = False
        self.skipped = 0

    async def run(self) -> None:
        if self._is_running:
            self.skipped += 1
            logger.info("search rescan still running; skipping this tick")
            return
        self._is_running = True
        try:
            await self._run_once()
        finally:
            self._is_running = False

    def _is_full_due(self) -> bool:
        last = self._marker.read()
        if last is None:
            self._marker.write(self._clock())
            return False
        return self._clock() - last >= self._options.full_every_s

    async def _run_once(self) -> None:
        full = await asyncio.to_thread(self._is_full_due)
        for attempt in range(self._options.busy_retries + 1):
            try:
                report = await self._scan(full)
                break
            except ScanBusy:
                if attempt == self._options.busy_retries:
                    self.skipped += 1
                    logger.info("search index busy; skipping this rescan")
                    return
                await asyncio.sleep(self._options.busy_wait_s)
        logger.info("search rescan (%s): %d upserted, %d deleted, %d errors in %.1f s", "full" if full else
                    "incremental", report.upserted, report.deleted, report.errors, report.elapsed)
        if full and not report.cancelled:
            await asyncio.to_thread(self._marker.write, self._clock())

    async def _scan(self, full: bool) -> ScanReport:
        cancel = threading.Event()
        scan = self._index.full_scan if full else self._index.scan
        task = asyncio.ensure_future(asyncio.to_thread(scan, cancel=cancel))
        try:
            return await asyncio.shield(task)
        except asyncio.CancelledError:
            cancel.set()  # the thread stops after its current folder; wait for it so the writer closes cleanly
            await asyncio.wait({task})
            raise
