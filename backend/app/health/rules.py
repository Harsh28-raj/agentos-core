"""The health rules (SPEC-P2.5). Each rule is a pure function of its inputs that returns zero or more findings.

Thresholds come from FINAL_PLAN §6.2; the evidence says what was measured so a user can check it.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol

DISK_WARNING_PERCENT = 90.0
DISK_CRITICAL_PERCENT = 95.0
RAM_HIGH_PERCENT = 90.0
RAM_WINDOW_S = 15 * 60        # sustained, not a spike: the average over the last 15 minutes
RAM_MIN_SAMPLES = 10          # 5 minutes of 30 s samples before calling RAM "sustained"
CPU_HOG_PERCENT = 25.0        # share of the whole machine, like Task Manager (a quarter of every core)
CPU_HOG_MIN_S = 5 * 60        # FINAL_PLAN: a hog runs high for more than 5 minutes
STARTUP_MANY = 8              # enabled startup apps before boot time suffers noticeably
BATTERY_WORN_PERCENT = 80.0   # full-charge vs design capacity


class Severity(StrEnum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


SEVERITY_ORDER = (Severity.INFO, Severity.WARNING, Severity.CRITICAL)


@dataclass(frozen=True, slots=True)
class Finding:
    rule: str
    severity: Severity
    title: str
    evidence: str
    fix: str

    def as_dict(self) -> dict[str, str]:
        return {**asdict(self), "severity": self.severity.value}


class Disk(Protocol):
    mount: str
    total_bytes: int
    used_bytes: int
    percent: float


class Sample(Protocol):
    ts: datetime
    ram_percent: float
    disks: Sequence[Disk]


class Process(Protocol):
    pid: int
    name: str
    cpu_percent: float


class Snapshot(Protocol):
    ts: datetime
    processes: Sequence[Process]


def _gib(n: int) -> str:
    return f"{n / 2**30:.1f} GB"


def disks_full(sample: Sample | None) -> list[Finding]:
    if sample is None:
        return []
    findings = []
    for disk in sample.disks:
        if disk.percent < DISK_WARNING_PERCENT:
            continue
        severity = Severity.CRITICAL if disk.percent >= DISK_CRITICAL_PERCENT else Severity.WARNING
        free = disk.total_bytes - disk.used_bytes
        findings.append(Finding(
            "disk_full", severity, f"Drive {disk.mount} is {disk.percent:.0f}% full",
            f"{_gib(free)} free of {_gib(disk.total_bytes)}.",
            "Empty the recycle bin, run Disk Cleanup, or move large files (videos, downloads, old installers) elsewhere.",
        ))
    return findings


def ram_high(samples: Sequence[Sample]) -> list[Finding]:
    if not samples:
        return []
    newest = max(s.ts for s in samples)
    recent = [s for s in samples if (newest - s.ts).total_seconds() <= RAM_WINDOW_S]
    if len(recent) < RAM_MIN_SAMPLES:
        return []
    average = sum(s.ram_percent for s in recent) / len(recent)
    if average < RAM_HIGH_PERCENT:
        return []
    return [Finding(
        "ram_high", Severity.WARNING, f"Memory has been {average:.0f}% full",
        f"Average over the last {RAM_WINDOW_S // 60} minutes ({len(recent)} samples).",
        "Close apps or browser tabs you are not using; check the top processes for one that keeps growing.",
    )]


def cpu_hogs(snapshots: Sequence[Snapshot]) -> list[Finding]:
    """A process that stayed above the threshold in every scan of a run lasting at least CPU_HOG_MIN_S."""
    ordered = sorted(snapshots, key=lambda s: s.ts)
    if len(ordered) < 2:
        return []
    latest = ordered[-1]
    findings = []
    for process in latest.processes:
        if process.cpu_percent < CPU_HOG_PERCENT:
            continue
        since = _high_since(ordered, process.pid, process.name)
        span = (latest.ts - since).total_seconds()
        if span >= CPU_HOG_MIN_S:
            findings.append(Finding(
                "cpu_hog", Severity.WARNING, f"{process.name} is using a lot of CPU",
                f"{process.cpu_percent:.0f}% of the machine now, above {CPU_HOG_PERCENT:.0f}% for {span / 60:.0f} minutes.",
                f"If you are not using {process.name} for heavy work, close or restart it.",
            ))
    return findings


def _high_since(ordered: Sequence[Snapshot], pid: int, name: str) -> datetime:
    since = ordered[-1].ts
    for snapshot in reversed(ordered):
        match = next((p for p in snapshot.processes if p.pid == pid and p.name == name), None)
        if match is None or match.cpu_percent < CPU_HOG_PERCENT:
            break
        since = snapshot.ts
    return since


def startup_heavy(apps: Sequence[str] | None) -> list[Finding]:
    if apps is None or len(apps) <= STARTUP_MANY:
        return []
    return [Finding(
        "startup_apps", Severity.INFO, f"{len(apps)} apps start with Windows",
        "Enabled at sign-in: " + ", ".join(sorted(apps)[:12]) + ("…" if len(apps) > 12 else "") + ".",
        "Turn off the ones you don't need right away in Task Manager → Startup apps.",
    )]


def battery_worn(health_percent: float | None) -> list[Finding]:
    if health_percent is None or health_percent >= BATTERY_WORN_PERCENT:
        return []
    return [Finding(
        "battery_worn", Severity.WARNING, f"Battery holds {health_percent:.0f}% of its original charge",
        "Full-charge capacity compared with the design capacity (Windows battery report).",
        "Expect shorter battery life; consider a battery replacement if it gets in the way.",
    )]
