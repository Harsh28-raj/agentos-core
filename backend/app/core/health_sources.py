"""AgentOS glue for the health rules (SPEC-P2.5): reads collectors.db and asks the OS, then `app.health.build_report`.

Shared by `GET /api/v1/health/report` and the Health built-in extension, which runs on the core runtime (D-46). So
this module must never import `app.core.config` (that would load the keychain into the extension process);
tests/test_health.py enforces it.
"""
from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from app.collectors import CollectorStore
from app.health import HealthInputs, build_report
from app.platform import Platform, Unsupported

HISTORY = timedelta(minutes=30)  # covers the RAM window (15 min) and several 5-minute process scans
FACTS_TTL_S = 600.0              # startup apps and battery wear change rarely; powercfg takes seconds


@dataclass(frozen=True, slots=True)
class _Facts:
    startup_apps: list[str] | None
    battery_health_percent: float | None


class HealthSources:
    """Builds the report. Blocking (SQLite reads, registry, powercfg): call from a thread."""

    def __init__(self, store: CollectorStore, platform: Platform, *, now: Callable[[], datetime] | None = None,
                 monotonic: Callable[[], float] = time.monotonic) -> None:
        self._store = store
        self._platform = platform
        self._now = now or (lambda: datetime.now(UTC))
        self._monotonic = monotonic
        self._lock = threading.Lock()
        self._facts: tuple[float, _Facts] | None = None

    def report(self) -> dict[str, Any]:
        now = self._now()
        start, end = now - HISTORY, now + timedelta(seconds=1)
        facts = self._cached_facts()
        return build_report(HealthInputs(
            now=now,
            samples=self._store.system_samples_between(start, end),
            snapshots=self._store.process_snapshots_between(start, end),
            startup_apps=facts.startup_apps,
            battery_health_percent=facts.battery_health_percent,
        ))

    def _cached_facts(self) -> _Facts:
        with self._lock:
            if self._facts and self._monotonic() - self._facts[0] < FACTS_TTL_S:
                return self._facts[1]
            facts = _Facts(_known(self._platform.startup_apps()), _known(self._platform.battery_health()))
            self._facts = (self._monotonic(), facts)
            return facts


def _known(value):
    return None if isinstance(value, Unsupported) else value
