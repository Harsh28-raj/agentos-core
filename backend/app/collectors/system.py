"""System collectors via psutil (SPEC-P1.8, FINAL_PLAN §6.2, D-40).

- `SystemCollector` (every 30 s): CPU, RAM, fixed drives, battery. These calls are cheap (< 1 ms).
- `ProcessCollector` (every 5 min): top processes by CPU and by memory. Reading every process is expensive on Windows
  (≈ 0.85 s for 300 processes, seconds of CPU under load: protected processes fall back to a full system query each),
  so it runs less often. Its CPU % is the average over the whole interval, which is what a "CPU hog" rule needs.

psutil is injected (tests pass a fake) or imported lazily on first use, and every psutil call runs in a worker thread.
Only process names and PIDs are kept: no command lines, paths or user names.
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, datetime
from functools import partial
from typing import Any, Generic, TypeVar

import anyio

from .models import DiskUsage, ProcessSnapshot, ProcessUsage, SystemSample

logger = logging.getLogger(__name__)

T = TypeVar("T")

TOP_PROCESSES = 5  # per ranking (CPU, memory); FINAL_PLAN §6.2 rules need only the heaviest few
_SKIPPED_FSTYPES = frozenset({"", "squashfs", "iso9660", "udf"})  # optical media, snap images
_SKIPPED_MOUNT_OPTS = frozenset({"cdrom", "removable"})
_PROCESS_ATTRS = ("pid", "name", "cpu_percent", "memory_info")


def utc_now() -> datetime:
    return datetime.now(UTC)


class _PrimedSampler(Generic[T]):
    """Runs `read(psutil, ts)` in a thread. psutil's CPU counters compare with the previous call, so the first call
    only primes them and returns None (its CPU values would be 0)."""

    def __init__(self, read: Callable[[Any, datetime], T], ps: Any, now: Callable[[], datetime]) -> None:
        self._read = read
        self._ps = ps
        self._now = now
        self._is_primed = False

    async def collect(self) -> T | None:
        return await anyio.to_thread.run_sync(self.snapshot)

    def snapshot(self) -> T | None:
        """Blocking: run in a thread."""
        if self._ps is None:
            import psutil  # lazy: keeps app startup fast (SPEC-000 budgets)
            self._ps = psutil
        result = self._read(self._ps, self._now())
        if self._is_primed:
            return result
        self._is_primed = True
        return None


class SystemCollector:
    name = "system"

    def __init__(self, ps: Any = None, *, now: Callable[[], datetime] = utc_now) -> None:
        self._sampler = _PrimedSampler(read_system, ps, now)

    async def collect(self) -> SystemSample | None:
        return await self._sampler.collect()

    def snapshot(self) -> SystemSample | None:
        return self._sampler.snapshot()


class ProcessCollector:
    name = "processes"

    def __init__(self, ps: Any = None, *, top_n: int = TOP_PROCESSES, now: Callable[[], datetime] = utc_now) -> None:
        self._sampler = _PrimedSampler(partial(read_processes, top_n=top_n), ps, now)

    async def collect(self) -> ProcessSnapshot | None:
        return await self._sampler.collect()

    def snapshot(self) -> ProcessSnapshot | None:
        return self._sampler.snapshot()


def read_system(ps: Any, ts: datetime) -> SystemSample:
    memory = ps.virtual_memory()
    battery_percent, is_plugged = _battery(ps)
    return SystemSample(ts=ts, cpu_percent=float(ps.cpu_percent(interval=None)), ram_percent=float(memory.percent),
                        ram_used_bytes=int(memory.used), ram_total_bytes=int(memory.total), disks=_disks(ps),
                        battery_percent=battery_percent, battery_plugged=is_plugged)


def read_processes(ps: Any, ts: datetime, *, top_n: int) -> ProcessSnapshot:
    """Top `top_n` by CPU, then the top `top_n` by memory not already listed."""
    cores = ps.cpu_count() or 1
    found = []
    # process_iter caches Process objects, so cpu_percent compares with the previous scan
    for proc in ps.process_iter(list(_PROCESS_ATTRS)):
        info = proc.info
        if not info.get("pid") or info.get("cpu_percent") is None:  # pid 0 = idle process; None = unreadable
            continue
        rss_bytes = getattr(info.get("memory_info"), "rss", 0) or 0
        found.append(ProcessUsage(int(info["pid"]), str(info.get("name") or "?"),
                                  round(float(info["cpu_percent"]) / cores, 1), int(rss_bytes)))
    by_cpu = sorted(found, key=lambda p: (p.cpu_percent, p.rss_bytes), reverse=True)[:top_n]
    by_ram = sorted(found, key=lambda p: p.rss_bytes, reverse=True)[:top_n]
    top = {p.pid: p for p in by_cpu + by_ram}  # union; dicts keep insertion order, so CPU ranking comes first
    return ProcessSnapshot(ts, tuple(top.values()))


def _disks(ps: Any) -> tuple[DiskUsage, ...]:
    disks = []
    for part in ps.disk_partitions(all=False):
        if part.fstype in _SKIPPED_FSTYPES or set(part.opts.split(",")) & _SKIPPED_MOUNT_OPTS:
            continue
        try:
            usage = ps.disk_usage(part.mountpoint)
        except OSError as e:  # not ready, no permission, unmounted meanwhile
            logger.debug("skipping drive %s: %s", part.mountpoint, e)
            continue
        disks.append(DiskUsage(part.mountpoint, int(usage.total), int(usage.used), float(usage.percent)))
    return tuple(disks)


def _battery(ps: Any) -> tuple[float | None, bool | None]:
    sensor = getattr(ps, "sensors_battery", None)  # missing on some platforms
    try:
        battery = sensor() if sensor else None
    except Exception as e:  # broken ACPI/WMI data must not lose the whole sample
        logger.debug("battery unreadable: %s", e)
        battery = None
    if battery is None:
        return None, None
    is_plugged = battery.power_plugged
    return float(battery.percent), None if is_plugged is None else bool(is_plugged)
