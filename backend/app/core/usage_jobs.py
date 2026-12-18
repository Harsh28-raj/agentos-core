"""Background usage refresh for desktop mode (SPEC-P2.4): the core is the one writer of `ai_usage`, so the AI Usage
extension (which only reads) and the Usage panel see current numbers without importing on every read."""
from __future__ import annotations

import logging

import anyio

from app.collectors import ScheduledJob
from app.core import usage_sources
from app.core.local_user import local_user_id
from app.db import postgres

logger = logging.getLogger(__name__)

REFRESH_INTERVAL_S = 600.0  # Claude Code logs grow per reply; ten minutes keeps reports fresh at negligible cost
REFRESH_JITTER_S = 30.0


class UsageRefreshJob:
    """Imports new Orbavel turns and Claude Code log lines for the local user."""

    async def run(self) -> None:
        await anyio.to_thread.run_sync(_refresh_local_user)


def _refresh_local_user() -> None:
    if postgres.SyncSessionLocal is None:
        return
    with postgres.SyncSessionLocal() as session:
        usage_sources.refresh(session, local_user_id(session))


def usage_refresh_job() -> ScheduledJob:
    return ScheduledJob("usage-refresh", UsageRefreshJob(), REFRESH_INTERVAL_S, REFRESH_JITTER_S)
