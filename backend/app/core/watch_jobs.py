"""The Watches poll job (SPEC-P5.3): every 5 minutes, new inbox mail of the local user against their watches.

Desktop + scheduler only (`main._app_jobs`). Google not connected → nothing to do; other errors are logged and the
next run tries again.
"""
from __future__ import annotations

import logging
from functools import lru_cache

import anyio

from app.collectors import ScheduledJob
from app.core.notification_store import NotificationStore
from app.core.watch_service import WatchService

logger = logging.getLogger(__name__)

POLL_INTERVAL_S = 300.0  # FINAL_PLAN §6.4: history.list every 5 min
POLL_JITTER_S = 30.0


def _sessions():
    from app.db import postgres

    if postgres.SyncSessionLocal is None:
        raise RuntimeError("Watches need the app database")
    return postgres.SyncSessionLocal


@lru_cache(maxsize=1)
def notification_store() -> NotificationStore:
    return NotificationStore(_sessions())


@lru_cache(maxsize=1)
def watch_service() -> WatchService:
    """The one service of this process (the job, the REST API and the host API share it)."""
    from app.ai.llm import ask_json
    from app.core.watch_gmail import GmailWatchApi
    from app.core.watch_store import WatchStore
    from app.core.watches import ReplyClassifier

    return WatchService(WatchStore(_sessions()), notification_store(), GmailWatchApi(), ReplyClassifier(ask_json))


class WatchPollJob:
    async def run(self) -> None:
        await anyio.to_thread.run_sync(_poll_local_user)


def _poll_local_user() -> None:
    from app.ai.tools.google_auth import GoogleNotConnected
    from app.core.local_user import local_user_id
    from app.db import postgres

    with postgres.SyncSessionLocal() as session:
        user_id = local_user_id(session)
    try:
        replied = watch_service().poll(user_id)
    except GoogleNotConnected:
        return
    except Exception:  # Gmail outages must not stop the scheduler; the next run retries
        logger.warning("Watches poll failed", exc_info=True)
        return
    if replied:
        logger.info("Watches: %d watch(es) got a reply", replied)


def watch_poll_job() -> ScheduledJob:
    return ScheduledJob("watch-poll", WatchPollJob(), POLL_INTERVAL_S, POLL_JITTER_S)
