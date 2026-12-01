"""One asyncio scheduler per process (SPEC-P1.8, SPEC-000 "Concurrency model").

Jobs register by name with an interval and a jitter. Each job has its own loop task; every run happens in a separate
task, so a slow run never delays other jobs, and a tick that arrives while the previous run is still active is skipped.
A job that raises is logged and runs again on its next tick. Generic on purpose: no imports from the app.
"""
from __future__ import annotations

import asyncio
import logging
import random
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Protocol

logger = logging.getLogger(__name__)

STOP_TIMEOUT_S = 5.0  # how long stop() waits for cancelled jobs (a psutil read or DB write in a thread finishes first)


class Job(Protocol):
    async def run(self) -> None: ...


@dataclass(slots=True)
class JobState:
    """Live counters for one job (read by tests now, by a status endpoint later)."""
    runs: int = 0  # finished runs, including failed ones
    failures: int = 0
    skipped: int = 0  # ticks skipped because the previous run was still active
    is_running: bool = False


@dataclass(slots=True)
class _Entry:
    name: str
    job: Job
    interval_s: float
    jitter_s: float
    state: JobState = field(default_factory=JobState)
    loop: asyncio.Task[None] | None = None
    current: asyncio.Task[None] | None = None


class Scheduler:
    def __init__(self, *, sleep: Callable[[float], Awaitable[object]] = asyncio.sleep,
                 uniform: Callable[[float, float], float] = random.uniform) -> None:
        self._sleep = sleep
        self._uniform = uniform
        self._entries: dict[str, _Entry] = {}
        self._is_started = False

    def register(self, name: str, job: Job, interval_s: float, jitter_s: float = 0.0) -> None:
        """Adds a job. Registering after `start()` starts its loop at once."""
        if name in self._entries:
            raise ValueError(f"a job named {name!r} is already registered")
        if interval_s <= 0:
            raise ValueError(f"interval_s must be > 0 (job {name!r})")
        if jitter_s < 0:
            raise ValueError(f"jitter_s must be >= 0 (job {name!r})")
        entry = _Entry(name, job, float(interval_s), float(jitter_s))
        self._entries[name] = entry
        if self._is_started:
            self._start_loop(entry)

    def jobs(self) -> dict[str, JobState]:
        return {name: entry.state for name, entry in self._entries.items()}

    async def start(self) -> None:
        if self._is_started:
            raise RuntimeError("the scheduler is already running")
        self._is_started = True
        for entry in self._entries.values():
            self._start_loop(entry)
        logger.info("scheduler started with %d job(s): %s", len(self._entries), ", ".join(self._entries) or "-")

    async def stop(self, timeout_s: float = STOP_TIMEOUT_S) -> None:
        """Cancels every loop and running job and waits for them (up to `timeout_s`)."""
        self._is_started = False
        tasks = [t for e in self._entries.values() for t in (e.loop, e.current) if t is not None and not t.done()]
        for task in tasks:
            task.cancel()
        if tasks:
            _, pending = await asyncio.wait(tasks, timeout=timeout_s)
            if pending:
                logger.warning("scheduler stop: %d task(s) did not finish within %.1f s", len(pending), timeout_s)
        for entry in self._entries.values():
            entry.loop = entry.current = None
            entry.state.is_running = False
        logger.info("scheduler stopped")

    def _start_loop(self, entry: _Entry) -> None:
        entry.loop = asyncio.create_task(self._loop(entry), name=f"scheduler:{entry.name}")

    def _jitter(self, entry: _Entry) -> float:
        return self._uniform(0.0, entry.jitter_s) if entry.jitter_s else 0.0

    async def _loop(self, entry: _Entry) -> None:
        await self._sleep(self._jitter(entry))  # spreads jobs out at startup
        while True:
            if entry.current is not None and not entry.current.done():
                entry.state.skipped += 1
                logger.warning("job %r is still running; skipping this tick", entry.name)
            else:
                entry.current = asyncio.create_task(self._run_once(entry), name=f"job:{entry.name}")
            await self._sleep(entry.interval_s + self._jitter(entry))

    async def _run_once(self, entry: _Entry) -> None:
        entry.state.is_running = True
        try:
            await entry.job.run()
        except Exception:  # one job's error must never stop the scheduler or other jobs
            entry.state.failures += 1
            logger.exception("scheduled job %r failed", entry.name)
        finally:
            entry.state.is_running = False
        entry.state.runs += 1  # not reached when the run is cancelled (CancelledError propagates)
