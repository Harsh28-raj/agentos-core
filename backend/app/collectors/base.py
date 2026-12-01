"""Small interfaces shared by every collector (SPEC-P1.8, RULEBOOK §2 "I"). Structural, so the host's scheduler and
this package never import each other."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, TypeVar

T_co = TypeVar("T_co", covariant=True)


class Collector(Protocol[T_co]):
    name: str

    async def collect(self) -> T_co | None:
        """One sample, or None when there is nothing to store this time."""
        ...


class Runnable(Protocol):
    async def run(self) -> None: ...


@dataclass(frozen=True, slots=True)
class ScheduledJob:
    """What the host's scheduler needs to run one of this package's jobs."""
    name: str
    job: Runnable
    interval_s: float
    jitter_s: float = 0.0  # added at random to each wait
