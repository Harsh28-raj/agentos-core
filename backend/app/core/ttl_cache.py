"""A small in-memory cache whose entries expire (SPEC-P5.2b; reused by the Morning Brief, P6.5).

For computed reads that are costly to repeat (a Gmail fetch, a model call) but fine to be a little stale (RULEBOOK §5).
Not thread-safe across processes; a lock guards one process's threads. The clock is injected for tests.
"""
from __future__ import annotations

import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Hashable
from typing import Generic, TypeVar

V = TypeVar("V")


class TtlCache(Generic[V]):
    def __init__(self, ttl_s: float, max_items: int, clock: Callable[[], float] = time.monotonic):
        self._ttl_s, self._max_items, self._clock = ttl_s, max_items, clock
        self._items: OrderedDict[Hashable, tuple[float, V]] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: Hashable) -> V | None:
        with self._lock:
            entry = self._items.get(key)
            if entry is None:
                return None
            if self._clock() - entry[0] > self._ttl_s:
                del self._items[key]
                return None
            return entry[1]

    def put(self, key: Hashable, value: V) -> None:
        with self._lock:
            self._items.pop(key, None)
            self._items[key] = (self._clock(), value)
            while len(self._items) > self._max_items:
                self._items.popitem(last=False)
