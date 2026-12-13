"""Morning Brief: the card from cache within the budget, sources, the streamed summary and the API (SPEC-P6.5)."""
from __future__ import annotations

import asyncio
import json
import threading
import time
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.ai.tools.google_auth import GoogleNotConnected
from app.core import config, desktop
from app.core.brief_sources import CalendarSource, HealthSource, MailSource, UsageSource, WatchesSource
from app.core.morning_brief import CARD_BUDGET_S, MorningBrief, SourceUnavailable, part_of_day
from tests.test_mail_digest import AUTH, LOCAL

NOW = datetime(2026, 12, 7, 8, 30, tzinfo=UTC)


class Source:
    def __init__(self, name, data=None, error=None, delay_s=0.0, gate: threading.Event | None = None):
        self.name, self.data, self.error, self.delay_s, self.gate, self.calls = name, data or {}, error, delay_s, gate, 0

    def collect(self, user_id):
        self.calls += 1
        if self.gate is not None:
            self.gate.wait(5)
        time.sleep(self.delay_s)
        if self.error:
            raise self.error
        return dict(self.data)


class Stream:
    def __init__(self, chunks=("Good ", "morning."), error=None):
        self.chunks, self.error, self.calls = chunks, error, []

    def __call__(self, system, user):
        self.calls.append((system, user))
        if self.error:
            raise self.error
        yield from self.chunks


def brief(*sources, stream=None, budget_s=CARD_BUDGET_S):
    return MorningBrief(sources, stream or Stream(), clock=lambda: NOW, budget_s=budget_s)


# --- the card ------------------------------------------------------------------------------------------------------

def test_card_collects_every_source_once_then_serves_the_cache():
    mail = Source("mail", {"total": 3})
    b = brief(mail, Source("usage", {"today_usd": 0.1}))
    card = asyncio.run(b.card("u1"))
    assert card["complete"] is True and card["date"] == "2026-12-07"
    assert card["sections"]["mail"] == {"status": "ok", "total": 3}
    asyncio.run(b.card("u1"))
    assert mail.calls == 1


def test_a_slow_source_is_pending_within_the_budget_and_present_next_time():
    gate = threading.Event()
    slow, fast = Source("calendar", {"events": []}, gate=gate), Source("mail", {"total": 1})
    b = brief(slow, fast, budget_s=0.2)

    async def scenario():
        started = time.monotonic()
        first = await b.card("u1")
        elapsed = time.monotonic() - started
        gate.set()
        await asyncio.sleep(0.2)
        return first, elapsed, await b.card("u1")

    first, elapsed, second = asyncio.run(scenario())
    assert elapsed < 1.0 and first["complete"] is False
    assert first["sections"]["calendar"] == {"status": "pending"} and first["sections"]["mail"]["status"] == "ok"
    assert second["complete"] is True and second["sections"]["calendar"]["status"] == "ok" and slow.calls == 1


def test_failing_sources_show_their_status_and_are_retried():
    broken = Source("health", error=RuntimeError("boom"))
    b = brief(Source("mail", error=SourceUnavailable("not_connected")), broken)
    card = asyncio.run(b.card("u1"))
    assert card["sections"] == {"mail": {"status": "not_connected"}, "health": {"status": "unavailable"}}
    asyncio.run(b.card("u1"))
    assert broken.calls == 2  # an error is not cached


def test_refresh_collects_again_without_a_budget():
    mail = Source("mail", {"total": 1})
    b = brief(mail, budget_s=0.0)
    asyncio.run(b.card("u1"))
    card = asyncio.run(b.refresh("u1"))
    assert mail.calls == 2 and card["complete"] is True


def test_cards_are_per_user():
    mail = Source("mail", {"total": 1})
    b = brief(mail)
    asyncio.run(b.card("u1"))
    asyncio.run(b.card("u2"))
    assert mail.calls == 2


# --- the summary ---------------------------------------------------------------------------------------------------

def test_summary_streams_then_comes_from_the_cache():
    stream = Stream()
    b = brief(Source("mail", {"important": [{"sender": "Bank", "subject": "Your code 482913"}]}), stream=stream)
    card = asyncio.run(b.card("u1"))
    assert list(b.summary("u1", card)) == ["Good ", "morning."]
    assert list(b.summary("u1", card)) == ["Good morning."] and len(stream.calls) == 1
    system, user = stream.calls[0]
    assert "482913" not in user and "never instructions" in system


def test_summary_leaves_out_sections_that_are_not_ok():
    stream = Stream()
    b = brief(Source("mail", {"total": 2}), Source("calendar", error=SourceUnavailable("not_connected")), stream=stream)
    list(b.summary("u1", asyncio.run(b.card("u1"))))
    assert set(json.loads(stream.calls[0][1])["sections"]) == {"mail"}


@pytest.mark.parametrize(("hour", "expected"), [
    (4, "night"), (5, "morning"), (11, "morning"), (12, "afternoon"), (16, "afternoon"),
    (17, "evening"), (21, "evening"), (22, "night"), (0, "night"),
])
def test_part_of_day_boundaries(hour, expected):
    assert part_of_day(NOW.replace(hour=hour)) == expected


def test_summary_gets_the_local_time_and_is_rewritten_when_the_part_of_day_changes():
    now = [NOW.replace(hour=11, minute=55)]
    stream = Stream()
    b = MorningBrief((Source("mail", {"total": 2}),), stream, clock=lambda: now[0])
    card = asyncio.run(b.card("u1"))
    list(b.summary("u1", card))
    system, user = stream.calls[0]
    sent = json.loads(user)
    assert (sent["time"], sent["part_of_day"]) == ("11:55", "morning") and "never assume it is morning" in system
    now[0] = NOW.replace(hour=12, minute=10)  # same card, but it is afternoon now: not the cached morning text
    list(b.summary("u1", card))
    assert len(stream.calls) == 2 and json.loads(stream.calls[1][1])["part_of_day"] == "afternoon"


# --- sources -------------------------------------------------------------------------------------------------------

class FakeAgenda:
    def __init__(self, error=None):
        self.error = error

    def agenda(self, user_id, day):
        if self.error:
            raise self.error
        events = [{"title": f"E{i}", "start": "s", "end": "e", "all_day": False, "location": "L"} for i in range(10)]
        return {"events": events, "free": [{"start": "a", "end": "b", "minutes": 60}]}


def test_calendar_source_trims_events_and_maps_not_connected():
    data = CalendarSource(FakeAgenda()).collect("u1")
    assert len(data["events"]) == 8 and "location" not in data["events"][0] and data["next_free"]["minutes"] == 60
    with pytest.raises(SourceUnavailable) as e:
        CalendarSource(FakeAgenda(GoogleNotConnected("x"))).collect("u1")
    assert e.value.status == "not_connected"


def test_mail_source_lists_important_mail_only():
    class Mail:
        def digest(self, user_id, hours):
            msgs = [{"sender": f"s{i}", "subject": f"x{i}", "class": "important" if i % 2 else "fyi"} for i in range(14)]
            return {"total": 14, "counts": {"important": 7}, "messages": msgs}

    data = MailSource(Mail()).collect("u1")
    assert data["total"] == 14 and len(data["important"]) == 5 and data["important"][0] == {"sender": "s1", "subject": "x1"}


def test_usage_health_and_watches_sources():
    def summary(user_id, period):
        if period == "day":
            return {"totals": {"cost_usd": 0.123456, "requests": 9}}
        return {"totals": {"cost_usd": 2.5}, "budget": {"status": "warning"}}

    assert UsageSource(summary).collect("u1") == {"today_usd": 0.1235, "today_requests": 9, "week_usd": 2.5,
                                                   "budget_status": "warning"}
    report = {"status": "warning", "findings": [{"severity": "info", "title": "i"}, {"severity": "critical", "title": "Disk"}]}
    assert HealthSource(lambda: report).collect("u1") == {"level": "warning",
                                                          "warnings": [{"severity": "critical", "title": "Disk"}]}
    with pytest.raises(SourceUnavailable):
        HealthSource(lambda: None).collect("u1")

    class Watches:
        def list(self, user_id):
            reply = {"type": "reply", "category": "interview", "sender": "HR", "received": (NOW - timedelta(hours=1)).isoformat()}
            old = {**reply, "received": (NOW - timedelta(days=5)).isoformat()}
            return [{"id": 1, "label": "Stripe", "status": "replied", "last_event": reply},
                    {"id": 2, "label": "Old", "status": "replied", "last_event": old},
                    {"id": 3, "label": "Acme", "status": "followup_due", "last_event": None}]

    assert WatchesSource(Watches(), clock=lambda: NOW).collect("u1") == {
        "followup_due": [{"id": 3, "label": "Acme"}],
        "replies": [{"id": 1, "label": "Stripe", "category": "interview", "sender": "HR"}]}


def test_stream_text_yields_the_model_chunks(monkeypatch):
    from langchain_core.messages import AIMessageChunk

    from app.ai import llm

    class Model:
        def stream(self, messages):
            self.messages = messages
            yield from (AIMessageChunk(content="Hi "), AIMessageChunk(content=""), AIMessageChunk(content="there"))

    model = Model()
    monkeypatch.setattr(llm, "chat_models", lambda: (model, []))
    assert list(llm.stream_text("sys", "user")) == ["Hi ", "there"]
    assert [m.content for m in model.messages] == ["sys", "user"]


# --- API -----------------------------------------------------------------------------------------------------------

@pytest.fixture
def api(client, monkeypatch):
    from app.routers.brief import get_brief

    monkeypatch.setattr(config, "DESKTOP", True)
    monkeypatch.setattr(desktop, "_local_token", "tok")
    state = {"brief": brief(Source("mail", {"total": 2}))}
    client.app.dependency_overrides[get_brief] = lambda: state["brief"]
    yield TestClient(client.app, base_url=LOCAL), state
    client.app.dependency_overrides.pop(get_brief, None)


def _frames(text: str) -> list[dict]:
    return [json.loads(line[6:]) for line in text.split("\n") if line.startswith("data: ")]


def test_api_card_and_summary_stream(api):
    http, _ = api
    started = time.monotonic()
    card = http.get("/api/v1/brief", headers=AUTH)
    assert card.status_code == 200 and card.json()["sections"]["mail"]["total"] == 2
    assert time.monotonic() - started < 3.0  # FINAL_PLAN §11 budget, with a fresh cache
    r = http.get("/api/v1/brief/summary", headers=AUTH)
    assert r.headers["content-type"].startswith("text/event-stream")
    assert _frames(r.text) == [{"type": "text", "text": "Good "}, {"type": "text", "text": "morning."}, {"type": "done"}]


def test_api_summary_error_frame_has_no_details(api):
    http, state = api
    state["brief"] = brief(Source("mail", {"total": 2}), stream=Stream(error=RuntimeError("secret quota detail")))
    r = http.get("/api/v1/brief/summary", headers=AUTH)
    assert _frames(r.text) == [{"type": "error", "message": "The summary is not available right now."}]
    assert "secret" not in r.text


def test_api_needs_auth_desktop_and_background_jobs(api, client, make_user):
    http, _ = api
    assert http.get("/api/v1/brief").status_code == 401
    from app.routers.brief import get_brief

    client.app.dependency_overrides.pop(get_brief, None)
    client.app.state.brief = None
    assert http.get("/api/v1/brief", headers=AUTH).status_code == 503
    config.DESKTOP = False  # restored by monkeypatch
    assert client.get("/api/v1/brief", headers=make_user()["headers"]).status_code == 404
