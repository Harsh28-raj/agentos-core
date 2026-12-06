"""Buffer samples and write them in batches (SPEC-P1.8; SPEC-000: flush every N rows or T seconds, one writer)."""
from __future__ import annotations

import logging
import time
from collections import deque
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Generic, TypeVar

logger = logging.getLogger(__name__)

T = TypeVar("T")


@dataclass(frozen=True, slots=True)
class BatchPolicy:
    max_rows: int = 10  # flush when this many items wait
    max_age_s: float = 300.0  # ... or when the oldest has waited this long
    max_buffered: int = 1000  # hard cap while writes fail; the oldest items are dropped first

    def __post_init__(self) -> None:
        if not 1 <= self.max_rows <= self.max_buffered:
            raise ValueError("need 1 <= max_rows <= max_buffered")


class BatchWriter(Generic[T]):
    """`add()` buffers an item and flushes when the policy says so.

    A failed write keeps the items and re-raises, so the caller's job is logged as failed and the next run retries.
    Not safe for concurrent `add()` calls: one job owns one writer (the scheduler never overlaps a job).
    """

    def __init__(self, sink: Callable[[Sequence[T]], Awaitable[object]], policy: BatchPolicy = BatchPolicy(),
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._sink = sink
        self._policy = policy
        self._clock = clock
        self._items: deque[T] = deque(maxlen=policy.max_buffered)
        self._oldest_at: float | None = None  # clock time of the oldest buffered item

    def __len__(self) -> int:
        return len(self._items)

    async def add(self, item: T) -> None:
        self.buffer(item)
        is_full = len(self._items) >= self._policy.max_rows
        if is_full or self._clock() - self._oldest_at >= self._policy.max_age_s:
            await self.flush()

    def buffer(self, item: T) -> None:
        """Adds without flushing (shutdown: `flush()` follows)."""
        if len(self._items) == self._policy.max_buffered:
            logger.warning("collector buffer full (%d); dropping the oldest sample", len(self._items))
        self._items.append(item)
        if self._oldest_at is None:
            self._oldest_at = self._clock()

    async def flush(self) -> None:
        if not self._items:
            return
        batch = list(self._items)
        await self._sink(batch)  # on error the items stay buffered for the next attempt
        for _ in batch:
            self._items.popleft()
        self._oldest_at = self._clock() if self._items else None
