"""Calendar agenda: parsing, free slots, today/tomorrow windows and the API (SPEC-P5.4a)."""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app.ai.tools.google_auth import GoogleNotConnected
from app.core.calendar_agenda import AgendaEvent, CalendarAgenda, free_slots, parse_events

TZ = ZoneInfo("Asia/Kolkata")


def at(hour: int, minute: int = 0, day: int = 7) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=TZ)


def timed(title: str | None, start: datetime, end: datetime, **extra) -> dict:
    item = {"start": {"dateTime": start.isoformat()}, "end": {"dateTime": end.isoformat()}, **extra}
    if title is not None:
        item["summary"] = title
    return item


def event(start: datetime, end: datetime, *, all_day: bool = False, busy: bool = True) -> AgendaEvent:
    return AgendaEvent("x", start, end, all_day, None, busy)


# --- parse_events -------------------------------------------------------------------------------------------------

def test_parse_timed_all_day_and_missing_title():
    items = [
        timed("Standup", at(10), at(10, 30), location="Room 1"),
        {"summary": "Holiday", "start": {"date": "2026-12-07"}, "end": {"date": "2026-12-08"}},
        timed(None, at(15), at(16)),
    ]
    standup, holiday, untitled = parse_events(items, TZ)
    assert (standup.title, standup.start, standup.end, standup.location, standup.all_day) == (
        "Standup", at(10), at(10, 30), "Room 1", False)
    assert holiday.all_day and holiday.start == at(0) and holiday.end == at(0, day=8) and not holiday.busy
    assert untitled.title == "(no title)"


def test_parse_skips_cancelled_and_declined_and_marks_transparent_free():
    items = [
        timed("Gone", at(9), at(10), status="cancelled"),
        timed("No thanks", at(11), at(12), attendees=[{"self": True, "responseStatus": "declined"}]),
        timed("Others declined", at(12), at(13), attendees=[{"self": False, "responseStatus": "declined"}]),
        timed("Reminder", at(14), at(15), transparency="transparent"),
    ]
    events = parse_events(items, TZ)
    assert [e.title for e in events] == ["Others declined", "Reminder"]
    assert events[0].busy and not events[1].busy


def test_parse_ignores_items_without_times():
    assert parse_events([{"summary": "broken", "start": {}, "end": {}}], TZ) == []


# --- free_slots ---------------------------------------------------------------------------------------------------

def test_free_slots_merge_overlaps_and_respect_minimum():
    events = [event(at(10), at(11)), event(at(10, 30), at(11, 30)), event(at(11, 45), at(12)), event(at(14), at(15))]
    slots = free_slots(events, at(9), at(18), min_minutes=30)
    assert slots == [(at(9), at(10)), (at(12), at(14)), (at(15), at(18))]  # 11:30-11:45 is too short


def test_free_slots_ignore_non_busy_and_clip_to_window():
    events = [event(at(0), at(0, day=8), all_day=True, busy=False), event(at(8), at(9, 30)),
              event(at(13), at(14), busy=False), event(at(17, 30), at(20))]
    assert free_slots(events, at(9), at(18)) == [(at(9, 30), at(17, 30))]


def test_free_slots_empty_window():
    assert free_slots([], at(18), at(9)) == []


# --- CalendarAgenda -----------------------------------------------------------------------------------------------

class FakeFetch:
    def __init__(self, items=(), error: Exception | None = None):
        self.items, self.error, self.calls = list(items), error, []

    def __call__(self, user_id, start, end):
        self.calls.append((user_id, start, end))
        if self.error:
            raise self.error
        return self.items


def test_today_window_starts_now_rounded_up():
    fetch = FakeFetch([timed("Lunch", at(13), at(14))])
    agenda = CalendarAgenda(fetch, "Asia/Kolkata", clock=lambda: at(11, 2)).agenda("u1", "today")
    assert fetch.calls == [("u1", at(0), at(0, day=8))]
    assert agenda["date"] == "2026-12-07" and agenda["timezone"] == "Asia/Kolkata"
    assert agenda["events"] == [{"title": "Lunch", "start": at(13).isoformat(), "end": at(14).isoformat(),
                                 "all_day": False, "location": None}]
    assert agenda["free"] == [{"start": at(11, 5).isoformat(), "end": at(13).isoformat(), "minutes": 115},
                              {"start": at(14).isoformat(), "end": at(18).isoformat(), "minutes": 240}]


def test_tomorrow_uses_the_whole_working_day():
    fetch = FakeFetch()
    agenda = CalendarAgenda(fetch, "Asia/Kolkata", clock=lambda: at(23, 50)).agenda("u1", "tomorrow")
    assert agenda["date"] == "2026-12-08"
    assert fetch.calls[0][1:] == (at(0, day=8), at(0, day=9))
    assert agenda["free"] == [{"start": at(9, day=8).isoformat(), "end": at(18, day=8).isoformat(), "minutes": 540}]


def test_today_after_working_hours_has_no_free_slots():
    agenda = CalendarAgenda(FakeFetch(), "Asia/Kolkata", clock=lambda: at(19)).agenda("u1", "today")
    assert agenda["free"] == []


def test_clock_in_utc_is_converted_to_the_user_timezone():
    utc_now = at(0, 30).astimezone(ZoneInfo("UTC"))  # 2026-12-06 19:00 UTC = 2026-12-07 00:30 IST
    agenda = CalendarAgenda(FakeFetch(), "Asia/Kolkata", clock=lambda: utc_now).agenda("u1", "today")
    assert agenda["date"] == "2026-12-07"


# --- API ----------------------------------------------------------------------------------------------------------

@pytest.fixture
def agenda_api(client):
    from app.main import app
    from app.routers.calendar import get_agenda

    fetch = FakeFetch([timed("Standup", at(10), at(10, 30))])
    app.dependency_overrides[get_agenda] = lambda: CalendarAgenda(fetch, "Asia/Kolkata", clock=lambda: at(9))
    yield fetch
    app.dependency_overrides.pop(get_agenda, None)


def test_api_returns_the_agenda_for_the_signed_in_user(client, make_user, agenda_api):
    user = make_user()
    body = client.get("/api/v1/calendar/agenda?day=today", headers=user["headers"]).json()
    assert body["connected"] is True and body["events"][0]["title"] == "Standup"
    assert agenda_api.calls[0][0] == user["id"]


def test_api_not_connected(client, make_user, agenda_api):
    agenda_api.error = GoogleNotConnected("Failed to refresh: secret detail")
    body = client.get("/api/v1/calendar/agenda", headers=make_user()["headers"]).json()
    assert body == {"connected": False, "day": "today", "events": [], "free": []}


def test_api_google_error_is_502_without_details(client, make_user, agenda_api):
    agenda_api.error = RuntimeError("HttpError 500 secret detail")
    response = client.get("/api/v1/calendar/agenda?day=tomorrow", headers=make_user()["headers"])
    assert response.status_code == 502 and "secret" not in response.text


def test_api_validates_day_and_needs_auth(client, make_user, agenda_api):
    assert client.get("/api/v1/calendar/agenda?day=yesterday", headers=make_user()["headers"]).status_code == 422
    assert client.get("/api/v1/calendar/agenda").status_code == 401
