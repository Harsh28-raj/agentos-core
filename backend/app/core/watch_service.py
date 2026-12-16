"""Watches use cases (SPEC-P5.3): poll for replies, follow-up reminders, suggestions, create / stop, follow-up drafts.

Glue between the pure rules (`watches.py`), the repository (`watch_store.py`) and Gmail (`watch_gmail.py`). Blocking:
callers run it in a thread. No config import.
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Protocol

from app.ai.redaction import redact_message
from app.core.notification_store import NotificationStore
from app.core.watch_gmail import HistoryExpired
from app.core.watch_store import WatchStore, since_of
from app.core.watches import (
    FOLLOWUP_AFTER,
    SUGGEST_DAYS,
    WATCHING,
    InboundMessage,
    MatchRules,
    ReplyClassifier,
    SentMessage,
    match,
    priority,
    suggestions,
)
from app.db.models import Watch

logger = logging.getLogger(__name__)

PANEL = "watches"  # the desktop panel notifications link to
REPLY_TITLES = {"interview": "interview invite", "assignment": "assignment", "rejection": "rejection", "other": "reply"}


class WatchGmail(Protocol):
    def current_history_id(self, user_id: str) -> str: ...
    def inbound_since(self, user_id: str, history_id: str) -> tuple[list[InboundMessage], str]: ...
    def sent_messages(self, user_id: str, days: int) -> list[SentMessage]: ...
    def answered_threads(self, user_id: str, days: int) -> set[str]: ...
    def create_draft(self, user_id: str, thread_id: str | None, to: str, subject: str, body: str) -> str: ...


class WatchNotFound(LookupError):
    """No watch with that id for this user, or it is no longer watching."""


class WatchService:
    def __init__(self, store: WatchStore, notifications: NotificationStore, gmail: WatchGmail,
                 classifier: ReplyClassifier, clock: Callable[[], datetime] = lambda: datetime.now(UTC)):
        self._store, self._notifications = store, notifications
        self._gmail, self._classifier, self._clock = gmail, classifier, clock

    # -- the poll job -------------------------------------------------------------------------------------------------
    def poll(self, user_id: str) -> int:
        """Checks new inbox mail against the user's watches; returns how many watches got a reply."""
        watches = self._store.watching(user_id)
        if not watches:
            return 0
        messages = self._new_messages(user_id)
        self._store.touch(user_id)
        replied = 0
        for watch in watches:
            if self._check(user_id, watch, messages):
                replied += 1
            else:
                self._remind_if_due(user_id, watch)
        return replied

    def _new_messages(self, user_id: str) -> list[InboundMessage]:
        cursor = self._store.cursor(user_id)
        if cursor is None:  # first run: start from now, nothing older is a reply to a new watch anyway
            self._store.set_cursor(user_id, self._gmail.current_history_id(user_id))
            return []
        try:
            messages, latest = self._gmail.inbound_since(user_id, cursor)
        except HistoryExpired:
            logger.info("Watches: Gmail history cursor expired; starting from now")
            self._store.set_cursor(user_id, self._gmail.current_history_id(user_id))
            return []
        self._store.set_cursor(user_id, latest)
        return messages

    def _check(self, user_id: str, watch: Watch, messages: list[InboundMessage]) -> bool:
        rules, since = MatchRules.from_json(watch.match_rules or {}), since_of(watch)
        hit = next(((m, by) for m in sorted(messages, key=lambda m: m.received)
                    if m.received >= since and (by := match(rules, m))), None)
        if hit is None:
            return False
        message, matched_by = hit
        category = self._classifier.classify(message)
        subject, _ = redact_message(message.subject, message.snippet)
        event = {"type": "reply", "message_id": message.id, "thread_id": message.thread_id, "sender": message.sender,
                 "subject": subject, "received": message.received.isoformat(), "category": category,
                 "matched_by": matched_by}
        self._store.set_state(user_id, watch.id, "replied", event)
        self._notifications.add(user_id, kind="watch_reply", title=f"{watch.label}: {REPLY_TITLES[category]}", body=f"{message.sender}: {subject}", priority=priority(category), link=PANEL)
        return True

    def _remind_if_due(self, user_id: str, watch: Watch) -> None:
        if watch.status != "active" or self._clock() < since_of(watch) + FOLLOWUP_AFTER:
            return
        event = {"type": "followup_due", "at": self._clock().isoformat()}
        self._store.set_state(user_id, watch.id, "followup_due", event)
        self._notifications.add(user_id, kind="watch_followup", title=f"{watch.label}: no reply in 7 days",
                           body="Open Watches to get a follow-up draft.", priority="normal", link=PANEL)

    # -- user actions -------------------------------------------------------------------------------------------------
    def list(self, user_id: str) -> list[dict[str, Any]]:
        return self._store.list(user_id)

    def create(self, user_id: str, kind: str, label: str, rules: dict[str, Any]) -> dict[str, Any]:
        """Nothing else watched → the poll has no live cursor, so it starts now: a reply before the next poll counts."""
        idle = not self._store.watching(user_id)
        view = self._store.create(user_id, kind, label, rules)
        if idle:
            self._start_cursor(user_id)
        return view

    def _start_cursor(self, user_id: str) -> None:
        try:
            self._store.set_cursor(user_id, self._gmail.current_history_id(user_id))
        except Exception:  # Google not connected or unreachable: the next poll starts the cursor instead
            logger.info("Watches: Gmail not reachable on create; the next poll starts the cursor")

    def stop(self, user_id: str, watch_id: int) -> dict[str, Any]:
        if not self._store.set_state(user_id, watch_id, "stopped"):
            raise WatchNotFound
        return self._store.get(user_id, watch_id) or {}

    def suggest(self, user_id: str) -> list[dict[str, Any]]:
        sent = self._gmail.sent_messages(user_id, SUGGEST_DAYS)
        answered = self._gmail.answered_threads(user_id, SUGGEST_DAYS)
        return suggestions(sent, answered, self._store.thread_ids(user_id))

    def dismiss(self, user_id: str, thread_id: str) -> None:
        """A refused suggestion: kept as a `dismissed` row so the thread is never suggested again."""
        self._store.create(user_id, "reply", "dismissed suggestion", {"thread_id": thread_id}, status="dismissed")

    def followup_draft(self, user_id: str, watch_id: int, to: str, subject: str, body: str) -> str:
        """Creates exactly the approved draft in the watch's thread (never sends it) and records it."""
        watch = self._store.get(user_id, watch_id)
        if watch is None or watch["status"] not in WATCHING:
            raise WatchNotFound
        draft_id = self._gmail.create_draft(user_id, watch["rules"].get("thread_id"), to, subject, body)
        self._store.set_state(user_id, watch_id, "followed_up",
                              {"type": "followup_drafted", "draft_id": draft_id, "at": self._clock().isoformat()})
        return draft_id
