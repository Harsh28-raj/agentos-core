"""Per-extension call accounting, recorded by the gateway for every call it handles (SPEC-P2.3).

Counts and timings only: never arguments or results. In memory for the life of the core; the Extensions page (P2.6)
shows it. Model cost per extension is added when the core lets extensions use the model (D-45).
"""
from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from enum import StrEnum


class CallOutcome(StrEnum):
    OK = "ok"
    TOOL_ERROR = "tool_error"  # the tool ran and reported an error (MCP `isError`)
    FAILED = "failed"          # the call did not complete (not running, timeout, transport error)
    DENIED = "denied"          # the user rejected the approval; the extension was never called


@dataclass(frozen=True, slots=True)
class ExtensionUsage:
    calls: int = 0           # calls that reached the extension
    tool_errors: int = 0
    failures: int = 0
    denied: int = 0
    approved: int = 0        # calls that ran after an explicit approval
    busy_s: float = 0.0      # total time spent inside the extension
    last_call_at: float | None = None  # epoch seconds


class UsageLedger:
    """Thread-safe counters keyed by extension id."""

    def __init__(self, clock: Callable[[], float] = time.time) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._usage: dict[str, ExtensionUsage] = {}

    def record(self, extension_id: str, outcome: CallOutcome, *, duration_s: float = 0.0,
               approved: bool = False) -> None:
        with self._lock:
            old = self._usage.get(extension_id, ExtensionUsage())
            if outcome is CallOutcome.DENIED:
                self._usage[extension_id] = replace(old, denied=old.denied + 1)
                return
            self._usage[extension_id] = replace(
                old,
                calls=old.calls + 1,
                tool_errors=old.tool_errors + (outcome is CallOutcome.TOOL_ERROR),
                failures=old.failures + (outcome is CallOutcome.FAILED),
                approved=old.approved + approved,
                busy_s=old.busy_s + max(0.0, duration_s),
                last_call_at=self._clock(),
            )

    def snapshot(self) -> dict[str, ExtensionUsage]:
        with self._lock:
            return dict(self._usage)
