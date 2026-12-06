"""One health report from all rules (SPEC-P2.5): status, current metrics, top processes, findings."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from . import rules
from .rules import SEVERITY_ORDER, Finding, Sample, Snapshot

TOP_PROCESSES = 5


@dataclass(frozen=True, slots=True)
class HealthInputs:
    """Everything the rules read. `None` facts mean the OS could not tell (not supported, no battery)."""

    now: datetime
    samples: Sequence[Sample] = ()           # recent system samples, any order
    snapshots: Sequence[Snapshot] = ()       # recent process scans, any order
    startup_apps: Sequence[str] | None = None
    battery_health_percent: float | None = None


def build_report(inputs: HealthInputs) -> dict[str, Any]:
    latest = max(inputs.samples, key=lambda s: s.ts, default=None)
    findings: list[Finding] = [
        *rules.disks_full(latest),
        *rules.ram_high(inputs.samples),
        *rules.cpu_hogs(inputs.snapshots),
        *rules.startup_heavy(inputs.startup_apps),
        *rules.battery_worn(inputs.battery_health_percent),
    ]
    findings.sort(key=lambda f: -SEVERITY_ORDER.index(f.severity))
    return {
        "status": _status(latest, findings),
        "checked_at": inputs.now.isoformat(),
        "metrics": _metrics(latest, inputs.battery_health_percent),
        "top_processes": _top_processes(inputs.snapshots),
        "startup_apps": sorted(inputs.startup_apps) if inputs.startup_apps is not None else None,
        "findings": [f.as_dict() for f in findings],
    }


def _status(latest: Sample | None, findings: Sequence[Finding]) -> str:
    if latest is None:
        return "unknown"  # nothing collected yet (scheduler off or just started)
    worst = max((SEVERITY_ORDER.index(f.severity) for f in findings), default=0)
    return "ok" if worst == 0 else SEVERITY_ORDER[worst].value


def _metrics(latest: Any, battery_health: float | None) -> dict[str, Any] | None:
    if latest is None:
        return None
    return {
        "sampled_at": latest.ts.isoformat(),
        "cpu_percent": latest.cpu_percent,
        "ram_percent": latest.ram_percent,
        "ram_used_bytes": latest.ram_used_bytes,
        "ram_total_bytes": latest.ram_total_bytes,
        "disks": [{"mount": d.mount, "percent": d.percent, "used_bytes": d.used_bytes, "total_bytes": d.total_bytes}
                  for d in latest.disks],
        "battery_percent": latest.battery_percent,
        "battery_plugged": latest.battery_plugged,
        "battery_health_percent": battery_health,
    }


def _top_processes(snapshots: Sequence[Snapshot]) -> list[dict[str, Any]]:
    newest = max(snapshots, key=lambda s: s.ts, default=None)
    if newest is None:
        return []
    ranked = sorted(newest.processes, key=lambda p: -p.cpu_percent)[:TOP_PROCESSES]
    return [{"name": p.name, "pid": p.pid, "cpu_percent": p.cpu_percent, "rss_bytes": getattr(p, "rss_bytes", None)}
            for p in ranked]
