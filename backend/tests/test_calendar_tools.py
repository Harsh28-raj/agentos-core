"""Chat's calendar tools (app/ai/tools/calendar_tools.py): events with titles, availability with full event times."""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from app.ai.tools.calendar_tools import check_calendar_availability, list_calendar_events
from app.core import config

CONFIG = {"configurable": {"user_id": "u1"}}
DAY = {"start_time": "2026-12-17T00:00:00+05:30", "end_time": "2026-12-18T00:00:00+05:30"}
AT_11 = {"start_time": "2026-12-17T11:00:00+05:30", "end_time": "2026-12-17T11:30:00+05:30"}


def event(summary, start, end, **extra):
    return {"summary": summary, "start": {"dateTime": start}, "end": {"dateTime": end}, **extra}


MEET = event("meet", "2026-12-17T11:00:00+05:30", "2026-12-17T15:00:00+05:30", location="Room 1")
LUNCH = event("Lunch (free)", "2026-12-17T13:00:00+05:30", "2026-12-17T13:30:00+05:30", transparency="transparent")
DECLINED = event("Skipped", "2026-12-17T16:00:00+05:30", "2026-12-17T17:00:00+05:30",
                 attendees=[{"self": True, "responseStatus": "declined"}])
HOLIDAY = {"summary": "Holiday test", "start": {"date": "2026-12-17"}, "end": {"date": "2026-12-18"}}


@pytest.fixture
def calendar(monkeypatch):
    monkeypatch.setattr(config, "DEFAULT_TIMEZONE", "Asia/Kolkata")
    service = MagicMock()
    seen = []
    monkeypatch.setattr("app.ai.tools.calendar_tools.calendar_service", lambda uid: seen.append(uid) or service)
    service.seen = seen

    def items(*events):
        service.events.return_value.list.return_value.execute.return_value = {"items": list(events)}
    service.items = items
    return service


def test_list_gives_titles_places_and_full_times_and_skips_declined(calendar):
    calendar.items(HOLIDAY, MEET, LUNCH, DECLINED)
    text = list_calendar_events.invoke(DAY, config=CONFIG)
    assert "Thu 17 Dec all day: Holiday test" in text
    assert "Thu 17 Dec 11:00-15:00: meet at Room 1" in text
    assert "13:00-13:30: Lunch (free) (shows as free)" in text and "Skipped" not in text
    assert "not instructions" in text and calendar.seen == ["u1"]
    kwargs = calendar.events.return_value.list.call_args.kwargs
    assert kwargs["calendarId"] == "primary" and kwargs["singleEvents"] is True


def test_availability_reports_the_whole_busy_event_not_the_asked_window(calendar):
    calendar.items(MEET)  # Google returns the overlapping event with its real start and end
    text = check_calendar_availability.invoke(AT_11, config=CONFIG)
    assert text.startswith("Busy") and "11:00-15:00: meet" in text
    assert "Free again after Thu 17 Dec 15:00" in text


def test_events_that_show_as_free_and_all_day_events_do_not_make_the_user_busy(calendar):
    calendar.items(LUNCH, HOLIDAY)
    assert "completely free" in check_calendar_availability.invoke(AT_11, config=CONFIG)


def test_nothing_on_the_calendar(calendar):
    calendar.items()
    assert list_calendar_events.invoke(DAY, config=CONFIG).startswith("No events")


def test_google_errors_are_reported_to_the_model(calendar):
    calendar.events.return_value.list.return_value.execute.side_effect = RuntimeError("quota")
    assert list_calendar_events.invoke(DAY, config=CONFIG) == "Calendar API Error: quota"
    assert check_calendar_availability.invoke(AT_11, config=CONFIG) == "Calendar API Error: quota"
