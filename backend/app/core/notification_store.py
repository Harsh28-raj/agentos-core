"""In-app notifications (SPEC-P5.3): shown by the desktop as toasts, then marked read. Used by Watches and the Morning
Brief. Titles and bodies hold sender + redacted subject at most, never mail bodies. Scoped by `user_id`."""
from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Literal

from sqlalchemy import select, update

from app.core.watch_store import SessionFactory, iso_utc, naive_utc
from app.db.models import Notification

Priority = Literal["high", "normal"]
LIST_LIMIT = 50
TITLE_MAX, BODY_MAX = 200, 500


def notification_view(item: Notification) -> dict[str, Any]:
    return {"id": item.id, "kind": item.kind, "title": item.title, "body": item.body, "priority": item.priority,
            "link": item.link, "created_at": iso_utc(item.created_at), "read": item.read_at is not None}


class NotificationStore:
    def __init__(self, sessions: SessionFactory, clock: Callable[[], datetime] = lambda: datetime.now(UTC)):
        self._sessions, self._clock = sessions, clock

    def add(self, user_id: str, *, kind: str, title: str, body: str, priority: Priority, link: str | None) -> None:
        with self._sessions() as s, s.begin():
            s.add(Notification(user_id=user_id, kind=kind, title=title[:TITLE_MAX], body=body[:BODY_MAX],
                               priority=priority, link=link, created_at=naive_utc(self._clock())))

    def unread(self, user_id: str) -> list[dict[str, Any]]:
        return self._list(user_id, Notification.read_at.is_(None))

    def recent(self, user_id: str) -> list[dict[str, Any]]:
        return self._list(user_id)

    def _list(self, user_id: str, *conditions: Any) -> list[dict[str, Any]]:
        query = select(Notification).where(Notification.user_id == user_id, *conditions)
        with self._sessions() as s:
            rows = s.scalars(query.order_by(Notification.id.desc()).limit(LIST_LIMIT)).all()
            return [notification_view(n) for n in rows]

    def mark_read(self, user_id: str, notification_id: int) -> None:
        self._mark(user_id, Notification.id == notification_id)

    def mark_all_read(self, user_id: str) -> None:
        self._mark(user_id)

    def _mark(self, user_id: str, *conditions: Any) -> None:
        with self._sessions() as s, s.begin():
            s.execute(update(Notification).where(Notification.user_id == user_id, Notification.read_at.is_(None),
                                                 *conditions).values(read_at=naive_utc(self._clock())))
