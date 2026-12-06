"""Watches repository (SPEC-P5.3): watches and the Gmail history cursor.

Sync SQLAlchemy over an injected session factory (the poll job runs in a thread; routers call it through
`run_in_threadpool`). Every query is scoped by `user_id` (CLAUDE.md rule 1). Returns plain dicts (the API views).
"""
from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.watches import FOLLOWUP_AFTER, WATCHING
from app.db.models import MailCursor, Watch

SessionFactory = Callable[[], Session]


def naive_utc(moment: datetime) -> datetime:
    """Stored as naive UTC, like every other table (models._utcnow)."""
    return moment.astimezone(UTC).replace(tzinfo=None)


def iso_utc(moment: datetime | None) -> str | None:
    return moment.replace(tzinfo=UTC).isoformat() if moment else None


def since_of(watch: Watch) -> datetime:
    """When the wait started: the sent date of a suggested thread, else when the watch was made (aware UTC)."""
    since = (watch.match_rules or {}).get("since")
    return datetime.fromisoformat(since).astimezone(UTC) if since else watch.created_at.replace(tzinfo=UTC)


def watch_view(watch: Watch) -> dict[str, Any]:
    due = since_of(watch) + FOLLOWUP_AFTER if watch.status in WATCHING else None
    return {"id": watch.id, "kind": watch.kind, "label": watch.label, "status": watch.status,
            "rules": watch.match_rules, "created_at": iso_utc(watch.created_at), "last_checked": iso_utc(watch.last_checked),
            "last_event": watch.last_event, "followup_due_at": due.isoformat() if due else None}


class WatchStore:
    def __init__(self, sessions: SessionFactory, clock: Callable[[], datetime] = lambda: datetime.now(UTC)):
        self._sessions, self._clock = sessions, clock

    # -- watches ------------------------------------------------------------------------------------------------------
    def list(self, user_id: str) -> list[dict[str, Any]]:
        with self._sessions() as s:
            rows = s.scalars(select(Watch).where(Watch.user_id == user_id, Watch.status != "dismissed")
                             .order_by(Watch.id.desc())).all()
            return sorted((watch_view(w) for w in rows), key=lambda v: v["status"] not in WATCHING)

    def watching(self, user_id: str) -> list[Watch]:
        with self._sessions() as s:
            rows = s.scalars(select(Watch).where(Watch.user_id == user_id, Watch.status.in_(WATCHING))).all()
            s.expunge_all()
            return list(rows)

    def get(self, user_id: str, watch_id: int) -> dict[str, Any] | None:
        with self._sessions() as s:
            watch = s.scalar(select(Watch).where(Watch.user_id == user_id, Watch.id == watch_id))
            return watch_view(watch) if watch else None

    def thread_ids(self, user_id: str) -> set[str]:
        """Threads already watched or dismissed (never suggested again)."""
        with self._sessions() as s:
            rules = s.scalars(select(Watch.match_rules).where(Watch.user_id == user_id)).all()
            return {r["thread_id"] for r in rules if r and r.get("thread_id")}

    def create(self, user_id: str, kind: str, label: str, rules: dict[str, Any],
               status: str = "active") -> dict[str, Any]:
        with self._sessions() as s, s.begin():
            watch = Watch(user_id=user_id, kind=kind, label=label, match_rules=rules, status=status,
                          created_at=naive_utc(self._clock()))
            s.add(watch)
            s.flush()
            return watch_view(watch)

    def set_state(self, user_id: str, watch_id: int, status: str, event: dict[str, Any] | None = None) -> bool:
        values: dict[str, Any] = {"status": status, "last_checked": naive_utc(self._clock())}
        if event is not None:
            values["last_event"] = event
        with self._sessions() as s, s.begin():
            result = s.execute(update(Watch).where(Watch.user_id == user_id, Watch.id == watch_id).values(**values))
            return result.rowcount > 0

    def touch(self, user_id: str) -> None:
        with self._sessions() as s, s.begin():
            s.execute(update(Watch).where(Watch.user_id == user_id, Watch.status.in_(WATCHING))
                      .values(last_checked=naive_utc(self._clock())))

    # -- Gmail history cursor -----------------------------------------------------------------------------------------
    def cursor(self, user_id: str) -> str | None:
        with self._sessions() as s:
            return s.scalar(select(MailCursor.history_id).where(MailCursor.user_id == user_id))

    def set_cursor(self, user_id: str, history_id: str) -> None:
        with self._sessions() as s, s.begin():
            row = s.get(MailCursor, user_id)
            if row is None:
                s.add(MailCursor(user_id=user_id, history_id=history_id, updated_at=naive_utc(self._clock())))
            else:
                row.history_id, row.updated_at = history_id, naive_utc(self._clock())
