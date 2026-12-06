"""Today / tomorrow agenda and free slots from the user's primary Google Calendar (SPEC-P5.4a).

Pure logic plus one injected `fetch(user_id, start, end) -> items`; no FastAPI and no config import, so the
`calendar` extension (P5.4b) can reuse it. Read-only.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

Day = Literal["today", "tomorrow"]
Fetch = Callable[[str, datetime, datetime], list[dict[str, Any]]]

WORK_START = time(9)
WORK_END = time(18)
MIN_FREE_MINUTES = 30
ROUND_TO_MINUTES = 5
NO_TITLE = "(no title)"


@dataclass(frozen=True, slots=True)
class AgendaEvent:
    title: str
    start: datetime
    end: datetime
    all_day: bool
    location: str | None
    busy: bool

    def as_dict(self) -> dict[str, Any]:
        return {"title": self.title, "start": self.start.isoformat(), "end": self.end.isoformat(),
                "all_day": self.all_day, "location": self.location}


def _declined_by_me(item: dict[str, Any]) -> bool:
    return any(a.get("self") and a.get("responseStatus") == "declined" for a in item.get("attendees") or ())


def _when(value: dict[str, Any], tz: ZoneInfo) -> tuple[datetime, bool] | None:
    if value.get("dateTime"):
        return datetime.fromisoformat(value["dateTime"]).astimezone(tz), False
    if value.get("date"):
        return datetime.combine(date.fromisoformat(value["date"]), time(), tz), True
    return None


def parse_events(items: Iterable[dict[str, Any]], tz: ZoneInfo) -> list[AgendaEvent]:
    """Google `events.list` items → events; cancelled and declined ones are left out."""
    events = []
    for item in items:
        if item.get("status") == "cancelled" or _declined_by_me(item):
            continue
        start, end = _when(item.get("start") or {}, tz), _when(item.get("end") or {}, tz)
        if start is None or end is None:
            continue
        all_day = start[1]
        busy = not all_day and item.get("transparency") != "transparent"
        events.append(AgendaEvent(item.get("summary") or NO_TITLE, start[0], end[0], all_day,
                                  item.get("location") or None, busy))
    return events


def free_slots(events: Sequence[AgendaEvent], start: datetime, end: datetime,
               min_minutes: int = MIN_FREE_MINUTES) -> list[tuple[datetime, datetime]]:
    """Gaps of at least `min_minutes` in `[start, end)` not covered by busy events (overlaps merged)."""
    slots: list[tuple[datetime, datetime]] = []
    cursor = start
    for event in sorted((e for e in events if e.busy), key=lambda e: e.start):
        if event.end <= cursor:
            continue
        if event.start >= end:
            break
        if event.start > cursor:
            slots.append((cursor, event.start))
        cursor = max(cursor, event.end)
    if cursor < end:
        slots.append((cursor, end))
    minimum = timedelta(minutes=min_minutes)
    return [(a, b) for a, b in slots if b - a >= minimum]


def _round_up(moment: datetime, minutes: int = ROUND_TO_MINUTES) -> datetime:
    floored = moment.replace(second=0, microsecond=0)
    floored -= timedelta(minutes=floored.minute % minutes)
    return floored if floored == moment else floored + timedelta(minutes=minutes)


class CalendarAgenda:
    def __init__(self, fetch: Fetch, timezone: str, clock: Callable[[], datetime] = lambda: datetime.now(UTC)):
        self._fetch, self._tz, self._clock = fetch, ZoneInfo(timezone), clock
        self._tz_name = timezone

    def agenda(self, user_id: str, day: Day = "today") -> dict[str, Any]:
        now = self._clock().astimezone(self._tz)
        the_day = now.date() + timedelta(days=1 if day == "tomorrow" else 0)
        day_start = datetime.combine(the_day, time(), self._tz)
        events = parse_events(self._fetch(user_id, day_start, day_start + timedelta(days=1)), self._tz)
        window_start = datetime.combine(the_day, WORK_START, self._tz)
        if day == "today":
            window_start = max(window_start, _round_up(now))
        slots = free_slots(events, window_start, datetime.combine(the_day, WORK_END, self._tz))
        return {
            "day": day, "date": the_day.isoformat(), "timezone": self._tz_name,
            "events": [e.as_dict() for e in sorted(events, key=lambda e: (not e.all_day, e.start))],
            "free": [{"start": a.isoformat(), "end": b.isoformat(), "minutes": int((b - a).total_seconds() // 60)}
                     for a, b in slots],
        }


def google_fetch(user_id: str, start: datetime, end: datetime) -> list[dict[str, Any]]:
    """The user's primary-calendar events between `start` and `end` (single events, in start order)."""
    from app.ai.tools.google_auth import calendar_service

    result = calendar_service(user_id).events().list(
        calendarId="primary", timeMin=start.isoformat(), timeMax=end.isoformat(), singleEvents=True,
        orderBy="startTime", maxResults=100).execute()
    return list(result.get("items") or [])
