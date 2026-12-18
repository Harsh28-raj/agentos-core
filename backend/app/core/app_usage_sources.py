"""Orbavel glue for app usage (SPEC-P6.4): the platform sampler, the per-install title-hash key and the summary.

Never imports `app.core.config`: the `app-usage` built-in extension uses `AppUsageSources` too (D-46), with the
timezone from its context.
"""
from __future__ import annotations

import logging
import os
import secrets
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.collectors import AppUsageCollector, CollectorStore, summarize
from app.platform import Platform, Unsupported

logger = logging.getLogger(__name__)

KEY_FILE = "app-usage.key"
KEY_BYTES = 32
Period = Literal["day", "week"]
WEEK_DAYS = 7


class PlatformSampler:
    """`AppSampler` over `app.platform` (the collectors package never imports the platform layer)."""

    def __init__(self, platform: Platform) -> None:
        self._platform = platform

    def foreground(self) -> tuple[str, str] | None:
        window = self._platform.foreground_window()
        return None if window is None or isinstance(window, Unsupported) else (window.app, window.title)

    def idle_seconds(self) -> float | None:
        idle = self._platform.idle_seconds()
        return None if isinstance(idle, Unsupported) else idle


def title_key(data_dir: Path) -> bytes:
    """The per-install HMAC key for window titles: created once (user-only), then reused so hashes stay comparable."""
    path = data_dir / KEY_FILE
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        key = path.read_bytes()
        if len(key) == KEY_BYTES:
            return key
        logger.warning("app usage: %s is damaged; title hashes restart with a new key", KEY_FILE)
        path.unlink()
        return title_key(data_dir)
    key = secrets.token_bytes(KEY_BYTES)
    with os.fdopen(fd, "wb") as f:
        f.write(key)
    return key


def app_usage_collector(platform: Platform) -> AppUsageCollector | None:
    """The collector for this OS, or None where the foreground window can't be read (nothing is recorded)."""
    if isinstance(platform.foreground_window(), Unsupported):
        return None
    return AppUsageCollector(PlatformSampler(platform), title_key(platform.ensure_dirs()))


class AppUsageSources:
    """`summary(period)`: screen time, top apps and per-day totals for today or the last 7 days (blocking)."""

    def __init__(self, store: CollectorStore, timezone: str, *, now: Callable[[], datetime] | None = None) -> None:
        self._store = store
        try:
            self._tz = ZoneInfo(timezone)
        except (ZoneInfoNotFoundError, ValueError):
            self._tz = ZoneInfo("UTC")
        self._now = now or (lambda: datetime.now(UTC))

    def summary(self, period: Period) -> dict[str, Any]:
        end = self._now()
        midnight = datetime.combine(end.astimezone(self._tz).date(), datetime.min.time(), self._tz)
        start = (midnight if period == "day" else midnight - timedelta(days=WEEK_DAYS - 1)).astimezone(UTC)
        report = summarize(self._store.app_intervals_between(start, end), start, end, self._tz)
        return {"period": period, "timezone": str(self._tz), **report}
