"""The Morning Brief factory and warm job (SPEC-P6.5): every 15 minutes the local user's card is
collected again, so opening the app finds it in the cache (first paint < 3 s, FINAL_PLAN §11)."""
from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.collectors import ScheduledJob
from app.core.morning_brief import MorningBrief

logger = logging.getLogger(__name__)

WARM_INTERVAL_S = 15 * 60.0
WARM_JITTER_S = 60.0


def _zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError:
        return ZoneInfo("UTC")


def build_brief(health_report: Callable[[], dict[str, Any] | None]) -> MorningBrief:
    """The brief over the app's services; `health_report` is the running app's health report (None when off)."""
    from app.ai.llm import stream_text
    from app.core import config, usage_sources
    from app.core.brief_sources import CalendarSource, HealthSource, MailSource, UsageSource, WatchesSource
    from app.core.watch_jobs import watch_service
    from app.db import postgres
    from app.routers.calendar import get_agenda
    from app.routers.mail import get_mail

    def usage(user_id: str, period: str) -> dict[str, Any]:
        with postgres.SyncSessionLocal() as session:
            return usage_sources.summary(session, user_id, period)

    zone = _zone(config.DEFAULT_TIMEZONE)
    sources = (CalendarSource(get_agenda()), MailSource(get_mail()), UsageSource(usage), HealthSource(health_report),
               WatchesSource(watch_service()))
    return MorningBrief(sources, stream_text, clock=lambda: datetime.now(zone))


class BriefWarmJob:
    def __init__(self, brief: MorningBrief):
        self._brief = brief

    async def run(self) -> None:
        from app.core.local_user import local_user_id
        from app.db import postgres

        with postgres.SyncSessionLocal() as session:
            user_id = local_user_id(session)
        card = await self._brief.refresh(user_id)
        logger.info("Morning Brief warmed (%s)", ", ".join(f"{k}={v['status']}" for k, v in card["sections"].items()))


def brief_warm_job(brief: MorningBrief) -> ScheduledJob:
    return ScheduledJob("brief-warm", BriefWarmJob(brief), WARM_INTERVAL_S, WARM_JITTER_S)
