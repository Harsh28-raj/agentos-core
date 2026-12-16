"""App usage (SPEC-P6.4): which app is in front, sampled every 5 s, merged into intervals; titles only as keyed hashes.

Self-contained (D-33): the OS calls come in through `AppSampler` (the host adapts `app.platform`). Idle time (no input
for 5 min) and "no window" close the open interval, so they never count as screen time.
"""
from __future__ import annotations

import hashlib
import hmac
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, tzinfo
from typing import Any, Protocol

import anyio

SAMPLE_INTERVAL_S = 5.0
IDLE_AFTER_S = 300.0  # no keyboard or mouse input for this long = away
MAX_INTERVAL_S = 300.0  # close long intervals so reports stay current (a crash loses at most this much)
GAP_FACTOR = 2.0  # a missed tick (busy machine) does not split an interval; a longer gap does
TITLE_HASH_CHARS = 16


@dataclass(frozen=True, slots=True)
class AppInterval:
    start: datetime  # timezone-aware UTC
    end: datetime
    app: str
    title_hash: str

    @property
    def seconds(self) -> float:
        return (self.end - self.start).total_seconds()


class AppSampler(Protocol):
    def foreground(self) -> tuple[str, str] | None:
        """(process name, window title) of the window in front, or None."""
        ...

    def idle_seconds(self) -> float | None:
        """Seconds since the last input, or None when unknown."""
        ...


def hash_title(key: bytes, title: str) -> str:
    """Keyed, so the same title gives the same hash on this machine only (no dictionary lookups across installs)."""
    return hmac.new(key, title.encode("utf-8", "surrogatepass"), hashlib.sha256).hexdigest()[:TITLE_HASH_CHARS]


class AppUsageCollector:
    """`collect()` returns the interval that just closed (or None); the open one lives in memory until it closes."""

    name = "app.usage"

    def __init__(self, sampler: AppSampler, key: bytes, *, now: Callable[[], datetime] | None = None,
                 interval_s: float = SAMPLE_INTERVAL_S) -> None:
        self._sampler, self._key = sampler, key
        self._now = now or (lambda: datetime.now(UTC))
        self._interval_s = interval_s
        self._open: AppInterval | None = None

    async def collect(self) -> AppInterval | None:
        sample = await anyio.to_thread.run_sync(self._sample)
        return self.observe(self._now(), sample)

    def _sample(self) -> tuple[str, str] | None:
        idle = self._sampler.idle_seconds()
        if idle is not None and idle >= IDLE_AFTER_S:
            return None
        return self._sampler.foreground()

    def observe(self, at: datetime, sample: tuple[str, str] | None) -> AppInterval | None:
        """Pure state step (tested directly): extend, split or close the open interval."""
        current = self._open
        if sample is None:
            return self.close()
        app, title = sample
        title_hash = hash_title(self._key, title)
        if current is not None:
            same = (current.app, current.title_hash) == (app, title_hash)
            contiguous = (at - current.end).total_seconds() <= self._interval_s * GAP_FACTOR
            if same and contiguous and (at - current.start).total_seconds() < MAX_INTERVAL_S:
                self._open = AppInterval(current.start, at, app, title_hash)
                return None
            closed = self._close_at(at if contiguous else current.end)
            self._open = AppInterval(at, at, app, title_hash)
            return closed
        self._open = AppInterval(at, at, app, title_hash)
        return None

    def close(self) -> AppInterval | None:
        """Ends the open interval at its last sample (shutdown, idle, no window)."""
        return self._close_at(self._open.end) if self._open else None

    def _close_at(self, end: datetime) -> AppInterval | None:
        current, self._open = self._open, None
        if current is None:
            return None
        closed = AppInterval(current.start, max(end, current.start), current.app, current.title_hash)
        return closed if closed.seconds > 0 else None


def summarize(intervals: Iterable[AppInterval], start: datetime, end: datetime, tz: tzinfo,
              top: int = 20) -> dict[str, Any]:
    """Screen time, top apps (with how many times each was switched to) and per-day totals for [start, end);
    intervals are clipped to the period."""
    per_app: dict[str, float] = defaultdict(float)
    sessions: dict[str, int] = defaultdict(int)
    per_day: dict[date, float] = defaultdict(float)
    previous: tuple[str, datetime] | None = None  # (app, end) of the last counted interval
    for interval in sorted(intervals, key=lambda i: i.start):
        s, e = max(interval.start, start), min(interval.end, end)
        if e <= s:
            continue
        per_app[interval.app] += (e - s).total_seconds()
        if _new_session(previous, interval.app, s):
            sessions[interval.app] += 1
        previous = (interval.app, e)
        for day, seconds in _split_by_day(s, e, tz):
            per_day[day] += seconds
    total = sum(per_app.values())
    apps = sorted(per_app.items(), key=lambda kv: -kv[1])[:top]
    days = [(start.astimezone(tz).date() + timedelta(days=i)) for i in range(_day_count(start, end, tz))]
    return {
        "period_start": start.isoformat(), "period_end": end.isoformat(), "screen_time_s": round(total),
        "apps": [{"app": app, "seconds": round(sec), "share": round(sec / total, 4) if total else 0.0,
                  "sessions": sessions[app]} for app, sec in apps],
        "days": [{"date": d.isoformat(), "seconds": round(per_day.get(d, 0.0))} for d in days],
    }


def _new_session(previous: tuple[str, datetime] | None, app: str, start: datetime) -> bool:
    """A session starts when the user switches to the app, or comes back after a gap (away, idle). Intervals cut
    every MAX_INTERVAL_S or on a window-title change continue the same session."""
    if previous is None or previous[0] != app:
        return True
    return (start - previous[1]).total_seconds() > SAMPLE_INTERVAL_S * GAP_FACTOR


def _split_by_day(start: datetime, end: datetime, tz: tzinfo) -> Iterable[tuple[date, float]]:
    cursor = start
    while cursor < end:
        local = cursor.astimezone(tz)
        next_midnight = datetime.combine(local.date() + timedelta(days=1), datetime.min.time(), tz)
        stop = min(end, next_midnight.astimezone(UTC))
        yield local.date(), (stop - cursor).total_seconds()
        cursor = stop


def _day_count(start: datetime, end: datetime, tz: tzinfo) -> int:
    last = (end - timedelta(microseconds=1)).astimezone(tz).date()
    return max(1, (last - start.astimezone(tz).date()).days + 1)


def intervals_from_rows(rows: Sequence[Any]) -> list[AppInterval]:
    return [AppInterval(datetime.fromtimestamp(r.ts, UTC), datetime.fromtimestamp(r.end_ts, UTC), r.app, r.title_hash)
            for r in rows]
