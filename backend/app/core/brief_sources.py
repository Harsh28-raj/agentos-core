"""The Morning Brief's sources (SPEC-P6.5): one small adapter per existing service, each trimmed to what the card shows.

Services are injected (built in `routers/brief.py`), so nothing here imports routers or the app config. Google not
connected → `SourceUnavailable("not_connected")`. Blocking: `MorningBrief` runs them in threads.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from app.ai.tools.google_auth import GoogleNotConnected
from app.core.calendar_agenda import CalendarAgenda
from app.core.mail_digest import MailDigest
from app.core.morning_brief import SourceUnavailable
from app.core.watch_service import WatchService

EVENTS_SHOWN = 8
IMPORTANT_SHOWN = 5
WARNINGS_SHOWN = 3
REPLIES_WITHIN = timedelta(hours=48)


def _google(call: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    try:
        return call()
    except GoogleNotConnected:
        raise SourceUnavailable("not_connected") from None


@dataclass(frozen=True, slots=True)
class CalendarSource:
    agenda: CalendarAgenda
    name: str = "calendar"

    def collect(self, user_id: str) -> dict[str, Any]:
        today = _google(lambda: self.agenda.agenda(user_id, "today"))
        events = [{k: e[k] for k in ("title", "start", "end", "all_day")} for e in today["events"][:EVENTS_SHOWN]]
        return {"events": events, "next_free": (today["free"] or [None])[0]}


@dataclass(frozen=True, slots=True)
class MailSource:
    mail: MailDigest
    name: str = "mail"

    def collect(self, user_id: str) -> dict[str, Any]:
        digest = _google(lambda: self.mail.digest(user_id, 24))  # already code-redacted (SPEC-P5.2a)
        important = [{"sender": m["sender"], "subject": m["subject"]}
                     for m in digest["messages"] if m["class"] == "important"][:IMPORTANT_SHOWN]
        return {"total": digest["total"], "counts": digest["counts"], "important": important}


@dataclass(frozen=True, slots=True)
class UsageSource:
    """`summary(user_id, period)` → the usage report (`usage_sources.summary` over a session)."""
    summary: Callable[[str, str], dict[str, Any]]
    name: str = "usage"

    def collect(self, user_id: str) -> dict[str, Any]:
        day, week = self.summary(user_id, "day"), self.summary(user_id, "week")
        totals = day.get("totals") or {}
        budget = week.get("budget") or {}
        return {"today_usd": round(totals.get("cost_usd", 0.0), 4), "today_requests": totals.get("requests", 0),
                "week_usd": round((week.get("totals") or {}).get("cost_usd", 0.0), 4),
                "budget_status": budget.get("status")}


@dataclass(frozen=True, slots=True)
class HealthSource:
    """`report()` → the health report, or None when background collection is off."""
    report: Callable[[], dict[str, Any] | None]
    name: str = "health"

    def collect(self, user_id: str) -> dict[str, Any]:
        report = self.report()
        if report is None or not report.get("available", True):
            raise SourceUnavailable("unavailable")
        warnings = [{"severity": f["severity"], "title": f["title"]}
                    for f in report.get("findings") or () if f["severity"] != "info"][:WARNINGS_SHOWN]
        return {"level": report.get("status"), "warnings": warnings}  # not "status": that key is the section's


@dataclass(frozen=True, slots=True)
class WatchesSource:
    watches: WatchService
    clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    name: str = "watches"

    def collect(self, user_id: str) -> dict[str, Any]:
        items = self.watches.list(user_id)
        since = self.clock() - REPLIES_WITHIN
        replies = [{"id": w["id"], "label": w["label"], "category": w["last_event"]["category"],
                    "sender": w["last_event"]["sender"]}
                   for w in items if w["status"] == "replied" and (w["last_event"] or {}).get("type") == "reply"
                   and datetime.fromisoformat(w["last_event"]["received"]) >= since]
        due = [{"id": w["id"], "label": w["label"]} for w in items if w["status"] == "followup_due"]
        return {"followup_due": due, "replies": replies}
