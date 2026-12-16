"""Watches: matching, classification, suggestions, the poll job, the API, the host API and the extension (SPEC-P5.3)."""
from __future__ import annotations

import asyncio
import importlib
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.ai.tools.google_auth import GoogleNotConnected
from app.core import config, desktop
from app.core.notification_store import NotificationStore
from app.core.watch_gmail import HistoryExpired
from app.core.watch_service import WatchNotFound, WatchService
from app.core.watch_store import WatchStore
from app.core.watches import (
    SUGGEST_LIMIT,
    InboundMessage,
    MatchRules,
    ReplyClassifier,
    SentMessage,
    match,
    priority,
    suggestions,
)
from app.db.models import Base
from tests.test_mail_digest import AUTH, LOCAL, _ext

NOW = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
REPO = Path(__file__).resolve().parents[2]


def inbound(msg_id="m1", *, thread="t9", sender="Jane <jane@stripe.com>", subject="Hello", snippet="Hi",
            minutes_ago=5) -> InboundMessage:
    return InboundMessage(msg_id, thread, sender, subject, snippet, NOW - timedelta(minutes=minutes_ago))


class FakeAsk:
    def __init__(self, reply=None, error=None):
        self.reply, self.error, self.calls = reply, error, []

    def __call__(self, system, user):
        self.calls.append((system, user))
        if self.error:
            raise self.error
        return self.reply


class Clock:
    def __init__(self, now=NOW):
        self.now = now

    def __call__(self):
        return self.now


class FakeGmail:
    def __init__(self):
        self.history_id, self.messages, self.expired = "100", [], False
        self.sent, self.answered, self.drafts, self.history_calls = [], set(), [], 0

    def current_history_id(self, user_id):
        return self.history_id

    def inbound_since(self, user_id, history_id):
        self.history_calls += 1
        if self.expired:
            raise HistoryExpired
        return list(self.messages), str(int(history_id) + 1)

    def sent_messages(self, user_id, days):
        return list(self.sent)

    def answered_threads(self, user_id, days):
        return set(self.answered)

    def create_draft(self, user_id, thread_id, to, subject, body):
        self.drafts.append((user_id, thread_id, to, subject, body))
        return "d1"


@pytest.fixture
def sessions(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'w.db').as_posix()}")
    Base.metadata.create_all(engine)
    yield sessionmaker(engine, expire_on_commit=False)
    engine.dispose()


@pytest.fixture
def world(sessions):
    clock, gmail, ask = Clock(), FakeGmail(), FakeAsk({"category": "interview"})
    store, notes = WatchStore(sessions, clock), NotificationStore(sessions, clock)
    service = WatchService(store, notes, gmail, ReplyClassifier(ask), clock)
    return type("World", (), {"clock": clock, "gmail": gmail, "ask": ask, "store": store, "notes": notes,
                              "service": service})


# --- pure rules ----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("rules,message,expected", [
    (MatchRules(thread_id="t9"), inbound(), "thread"),
    (MatchRules(domain="stripe.com"), inbound(), "domain"),
    (MatchRules(domain="stripe.com"), inbound(sender="hr@mail.stripe.com"), "domain"),
    (MatchRules(domain="stripe.com"), inbound(sender="x@notstripe.com"), None),
    (MatchRules(company="Stripe"), inbound(sender="Careers <jobs@greenhouse.io>", subject="Your Stripe application"),
     "company"),
    (MatchRules(company="Stripe"), inbound(sender="a@b.com", subject="Stripes are in"), None),
    (MatchRules(thread_id="other", company="Acme"), inbound(), None),
])
def test_match_thread_then_domain_then_company(rules, message, expected):
    assert match(rules, message) == expected


def test_classifier_categories_failures_and_a_redacted_untrusted_prompt():
    ask = FakeAsk({"category": "assignment"})
    message = inbound(subject="Your verification code", snippet="Code 482913, then do the take-home")
    assert ReplyClassifier(ask).classify(message) == "assignment"
    system, user = ask.calls[0]
    assert "482913" not in user and "untrusted" in system.lower()
    assert ReplyClassifier(FakeAsk({"category": "party"})).classify(message) == "other"
    assert ReplyClassifier(FakeAsk(error=RuntimeError("down"))).classify(message) == "other"
    assert priority("interview") == "high" and priority("assignment") == "high" and priority("rejection") == "normal"


def sent(thread, subject, minutes_ago=60, to="Hiring <jobs@acme.io>", snippet=""):
    return SentMessage(thread, to, subject, snippet, NOW - timedelta(minutes=minutes_ago))


def test_suggestions_need_a_keyword_no_reply_and_an_unknown_thread():
    found = suggestions([sent("t1", "Application for Backend Engineer"), sent("t2", "Lunch?"),
                         sent("t3", "Quote request for 20 chairs", to="sales@chairs.com"),
                         sent("t4", "My resume"), sent("t5", "Proposal v2")],
                        replied_threads={"t4"}, known_threads={"t5"})
    assert [(s["thread_id"], s["kind"]) for s in found] == [("t1", "job"), ("t3", "reply")]
    assert found[0]["contact"] == "jobs@acme.io" and "domain" not in found[0]
    assert found[0]["label"].startswith("Hiring: ")
    many = [sent(f"t{i}", "Application", minutes_ago=i) for i in range(10)]
    assert len(suggestions(many, set(), set())) == SUGGEST_LIMIT


# --- store + service -----------------------------------------------------------------------------------------------

def test_store_is_scoped_by_user(world):
    mine = world.store.create("u1", "job", "Stripe", {"company": "Stripe"})
    world.store.create("u2", "reply", "Other", {"domain": "x.com"})
    assert [w["label"] for w in world.store.list("u1")] == ["Stripe"]
    assert world.store.get("u2", mine["id"]) is None
    assert world.store.set_state("u2", mine["id"], "stopped") is False


def test_first_poll_sets_the_cursor_without_reading_history(world):
    world.store.create("u1", "job", "Stripe", {"company": "Stripe"})  # made while Gmail was unreachable
    assert world.service.poll("u1") == 0
    assert world.store.cursor("u1") == "100" and world.gmail.history_calls == 0


def test_a_reply_before_the_first_poll_still_counts(world):
    world.service.create("u1", "job", "Stripe", {"domain": "stripe.com"})
    assert world.store.cursor("u1") == "100"  # started on create, not on the next poll
    world.gmail.messages = [inbound(minutes_ago=-1)]
    assert world.service.poll("u1") == 1


def test_create_restarts_a_stale_cursor_only_when_nothing_is_watched(world):
    world.store.set_cursor("u1", "5")
    world.service.create("u1", "reply", "A", {"domain": "a.io"})
    assert world.store.cursor("u1") == "100"
    world.gmail.history_id = "200"
    world.service.create("u1", "reply", "B", {"domain": "b.io"})  # the poll's cursor is live: keep it
    assert world.store.cursor("u1") == "100"


def test_create_works_when_gmail_is_unreachable(world):
    def down(user_id):
        raise RuntimeError("offline")
    world.gmail.current_history_id = down
    assert world.service.create("u1", "reply", "A", {"domain": "a.io"})["status"] == "active"
    assert world.store.cursor("u1") is None


def test_nothing_watched_means_no_gmail_call(world):
    world.store.set_cursor("u1", "100")
    assert world.service.poll("u1") == 0 and world.gmail.history_calls == 0


def test_a_reply_is_classified_stored_and_notified(world):
    watch = world.service.create("u1", "job", "Stripe", {"domain": "stripe.com"})
    world.store.set_cursor("u1", "100")
    world.clock.now = NOW + timedelta(hours=1)
    world.gmail.messages = [inbound(subject="Interview invitation", minutes_ago=-30)]
    assert world.service.poll("u1") == 1
    got = world.store.get("u1", watch["id"])
    assert got["status"] == "replied" and got["last_event"]["category"] == "interview"
    assert got["last_event"]["matched_by"] == "domain" and world.store.cursor("u1") == "101"
    [note] = world.notes.unread("u1")
    assert note["priority"] == "high" and note["title"] == "Stripe: interview invite" and note["link"] == "watches"
    assert world.service.poll("u1") == 0  # replied watches are no longer checked


def test_mail_older_than_the_watch_is_ignored(world):
    world.service.create("u1", "reply", "Stripe", {"domain": "stripe.com"})
    world.store.set_cursor("u1", "100")
    world.gmail.messages = [inbound(minutes_ago=60)]
    assert world.service.poll("u1") == 0 and world.notes.unread("u1") == []


def test_an_expired_cursor_starts_again_from_now(world):
    world.service.create("u1", "reply", "Stripe", {"domain": "stripe.com"})
    world.store.set_cursor("u1", "5")
    world.gmail.expired, world.gmail.history_id = True, "900"
    assert world.service.poll("u1") == 0 and world.store.cursor("u1") == "900"


def test_follow_up_is_due_after_seven_quiet_days_and_notified_once(world):
    watch = world.service.create("u1", "reply", "Acme quote", {"domain": "acme.io"})
    world.store.set_cursor("u1", "100")
    world.clock.now = NOW + timedelta(days=6)
    world.service.poll("u1")
    assert world.store.get("u1", watch["id"])["status"] == "active"
    world.clock.now = NOW + timedelta(days=7, minutes=1)
    world.service.poll("u1")
    world.service.poll("u1")
    assert world.store.get("u1", watch["id"])["status"] == "followup_due"
    assert [n["kind"] for n in world.notes.unread("u1")] == ["watch_followup"]


def test_a_suggested_watch_counts_from_the_sent_date(world):
    since = (NOW - timedelta(days=8)).isoformat()
    watch = world.service.create("u1", "job", "Acme", {"thread_id": "t1", "since": since})
    assert watch["followup_due_at"] == (NOW - timedelta(days=1)).isoformat()
    world.store.set_cursor("u1", "100")
    world.service.poll("u1")
    assert world.store.get("u1", watch["id"])["status"] == "followup_due"


def test_followup_draft_creates_exactly_the_approved_draft(world):
    watch = world.service.create("u1", "job", "Acme", {"thread_id": "t1"})
    assert world.service.followup_draft("u1", watch["id"], "jobs@acme.io", "Re: Application", "Any news?") == "d1"
    assert world.gmail.drafts == [("u1", "t1", "jobs@acme.io", "Re: Application", "Any news?")]
    got = world.store.get("u1", watch["id"])
    assert got["status"] == "followed_up" and got["last_event"]["type"] == "followup_drafted"
    world.service.stop("u1", watch["id"])
    with pytest.raises(WatchNotFound):
        world.service.followup_draft("u1", watch["id"], "jobs@acme.io", "Re", "x")
    with pytest.raises(WatchNotFound):
        world.service.followup_draft("u2", watch["id"], "jobs@acme.io", "Re", "x")


def test_dismissed_suggestions_are_hidden_and_never_suggested_again(world):
    world.gmail.sent = [sent("t1", "Application for Backend Engineer")]
    assert [s["thread_id"] for s in world.service.suggest("u1")] == ["t1"]
    world.service.dismiss("u1", "t1")
    assert world.service.suggest("u1") == [] and world.service.list("u1") == []


def test_notifications_read_one_and_all(world):
    for i in range(3):
        world.notes.add("u1", kind="k", title=f"n{i}", body="b", priority="normal", link=None)
    world.notes.add("u2", kind="k", title="other", body="b", priority="normal", link=None)
    first = world.notes.unread("u1")[-1]["id"]
    world.notes.mark_read("u2", first)
    assert len(world.notes.unread("u1")) == 3
    world.notes.mark_read("u1", first)
    assert [n["title"] for n in world.notes.unread("u1")] == ["n2", "n1"]
    world.notes.mark_all_read("u1")
    assert world.notes.unread("u1") == [] and len(world.notes.recent("u1")) == 3


# --- REST API (desktop only) ---------------------------------------------------------------------------------------

@pytest.fixture
def api(client, world, monkeypatch):
    from app.routers.notifications import get_notifications
    from app.routers.watches import get_watches

    monkeypatch.setattr(config, "DESKTOP", True)
    monkeypatch.setattr(desktop, "_local_token", "tok")
    client.app.dependency_overrides[get_watches] = lambda: world.service
    client.app.dependency_overrides[get_notifications] = lambda: world.notes
    yield TestClient(client.app, base_url=LOCAL)
    client.app.dependency_overrides.pop(get_watches, None)
    client.app.dependency_overrides.pop(get_notifications, None)


def _local_id(http) -> str:
    return http.get("/api/v1/auth/me", headers=AUTH).json()["id"]


def test_api_create_list_stop(api, world):
    r = api.post("/api/v1/watches", headers=AUTH, json={"kind": "job", "label": "Stripe", "company": "Stripe",
                                                         "domain": "Stripe.com"})
    assert r.status_code == 201 and r.json()["rules"] == {"company": "Stripe", "domain": "stripe.com"}
    watch_id = r.json()["id"]
    assert [w["id"] for w in api.get("/api/v1/watches", headers=AUTH).json()["watches"]] == [watch_id]
    assert api.post(f"/api/v1/watches/{watch_id}/stop", headers=AUTH).json()["status"] == "stopped"


@pytest.mark.parametrize("body", [{"label": "x"}, {"label": "x", "company": "A", "extra": 1},
                                  {"label": "x", "domain": "not a domain"}, {"label": "", "company": "Acme"},
                                  {"label": "x", "thread_id": "../../etc"}, {"label": "x", "kind": "spy", "company": "A"},
                                  {"label": "x", "domain": "Gmail.com"}])
def test_api_create_validates(api, body):
    assert api.post("/api/v1/watches", headers=AUTH, json=body).status_code == 422


def test_api_another_users_watch_is_invisible(api, world):
    other = world.store.create("someone-else", "reply", "Theirs", {"domain": "x.com"})
    assert api.post(f"/api/v1/watches/{other['id']}/stop", headers=AUTH).status_code == 404
    assert api.get("/api/v1/watches", headers=AUTH).json()["watches"] == []


def test_api_needs_auth_and_desktop(api, client, make_user):
    assert api.get("/api/v1/watches").status_code == 401
    config.DESKTOP = False  # monkeypatched by the fixture, restored after the test
    assert client.get("/api/v1/watches", headers=make_user()["headers"]).status_code == 404
    assert client.get("/api/v1/notifications", headers=make_user()["headers"]).status_code == 404


def test_api_suggestions_and_dismiss(api, world):
    world.gmail.sent = [sent("t1", "Application for Backend Engineer")]
    body = api.get("/api/v1/watches/suggestions", headers=AUTH).json()
    assert body["connected"] is True and body["suggestions"][0]["thread_id"] == "t1"
    assert api.post("/api/v1/watches/suggestions/dismiss", headers=AUTH, json={"thread_id": "t1"}).status_code == 204
    assert api.get("/api/v1/watches/suggestions", headers=AUTH).json()["suggestions"] == []


def test_api_suggestions_not_connected_and_errors(api, world, monkeypatch):
    monkeypatch.setattr(world.gmail, "sent_messages", lambda *a: (_ for _ in ()).throw(GoogleNotConnected("x")))
    assert api.get("/api/v1/watches/suggestions", headers=AUTH).json() == {"connected": False, "suggestions": []}
    monkeypatch.setattr(world.gmail, "sent_messages", lambda *a: (_ for _ in ()).throw(RuntimeError("secret")))
    r = api.get("/api/v1/watches/suggestions", headers=AUTH)
    assert r.status_code == 502 and "secret" not in r.text


def test_api_notifications(api, world):
    user_id = _local_id(api)
    world.notes.add(user_id, kind="watch_reply", title="Stripe: reply", body="b", priority="normal", link="watches")
    [note] = api.get("/api/v1/notifications?unread=true", headers=AUTH).json()["notifications"]
    assert api.post(f"/api/v1/notifications/{note['id']}/read", headers=AUTH).status_code == 204
    assert api.get("/api/v1/notifications?unread=true", headers=AUTH).json()["notifications"] == []
    assert api.post("/api/v1/notifications/read-all", headers=AUTH).status_code == 204
    assert len(api.get("/api/v1/notifications", headers=AUTH).json()["notifications"]) == 1


# --- host API + gateway scope --------------------------------------------------------------------------------------

@pytest.fixture
def host(api, client):
    from app.extensions.host_api import HostTokens

    tokens = client.app.state.host_tokens = HostTokens()
    yield tokens
    client.app.state.host_tokens = None


def test_host_lists_and_refuses_writes_outside_an_approved_call(api, host):
    headers = {"X-Extension-Token": host.issue(_ext("watches", ["gmail"]))}
    assert api.get("/api/v1/ext-host/watches", headers=headers).json() == {"watches": []}
    body = {"label": "Stripe", "company": "Stripe"}
    r = api.post("/api/v1/ext-host/watches", headers=headers, json=body)
    assert r.status_code == 403 and "approved" in r.json()["detail"]
    with host.approved_call("watches"):
        created = api.post("/api/v1/ext-host/watches", headers=headers, json=body)
        assert created.status_code == 201
        draft = api.post(f"/api/v1/ext-host/watches/{created.json()['id']}/followup-draft", headers=headers,
                         json={"to": "jobs@stripe.com", "subject": "Re: Application", "body": "Any news?"})
        assert draft.json() == {"draft_id": "d1"}
        assert api.post(f"/api/v1/ext-host/watches/{created.json()['id']}/stop", headers=headers).status_code == 200
    assert not host.in_approved_call("watches")
    assert api.post("/api/v1/ext-host/watches/1/stop", headers=headers).status_code == 403


def test_host_needs_gmail_and_the_scope_is_per_extension(api, host):
    cal = {"X-Extension-Token": host.issue(_ext("cal", ["calendar"]))}
    assert api.get("/api/v1/ext-host/watches", headers=cal).status_code == 403
    other = {"X-Extension-Token": host.issue(_ext("other", ["gmail"]))}
    with host.approved_call("watches"):
        assert api.post("/api/v1/ext-host/watches", headers=other, json={"label": "x", "company": "Acme"}).status_code == 403


def test_host_followup_draft_validates_and_404s(api, host):
    headers = {"X-Extension-Token": host.issue(_ext("watches", ["gmail"]))}
    with host.approved_call("watches"):
        bad = {"to": "not-an-address", "subject": "Re", "body": "x"}
        assert api.post("/api/v1/ext-host/watches/1/followup-draft", headers=headers, json=bad).status_code == 422
        good = {"to": "a@b.com", "subject": "Re", "body": "x"}
        assert api.post("/api/v1/ext-host/watches/999/followup-draft", headers=headers, json=good).status_code == 404


def test_gateway_opens_the_scope_only_for_approved_calls():
    from app.extensions.gateway import Gateway
    from app.extensions.host_api import HostTokens
    from app.extensions.loader import LoadedExtension
    from app.extensions.manifest import ExtensionManifest
    from app.extensions.runner import ToolInfo, ToolResult

    manifest = ExtensionManifest.model_validate(json.loads((REPO / "extensions/watches/manifest.json").read_text("utf-8")))
    builtin = LoadedExtension(manifest, REPO / "extensions" / "watches", True)
    tokens, seen = HostTokens(), []

    class Supervisor:
        def tools(self):
            return {"watches": (ToolInfo("watch_create", None, "d", {}), ToolInfo("watch_list", None, "d", {}))}

        async def call_tool(self, extension_id, tool, arguments):
            seen.append((tool, tokens.in_approved_call(extension_id)))
            return ToolResult(({"type": "text", "text": "ok"},), None, False)

    def gateway(answer):
        return Gateway(Supervisor(), lambda _id: builtin, approval=lambda payload: answer, approved_calls=tokens)

    asyncio.run(gateway("CONFIRM").call("watches", "watch_create", {"label": "x"}))
    asyncio.run(gateway("CONFIRM").call("watches", "watch_list", {}))  # read-only built-in tool: no approval asked
    assert seen == [("watch_create", True), ("watch_list", False)] and not tokens.in_approved_call("watches")
    assert asyncio.run(gateway("REJECT").call("watches", "watch_create", {"label": "x"})).approved is False
    assert len(seen) == 2


# --- the extension ---------------------------------------------------------------------------------------------------

def test_watches_extension_manifest_and_tools_over_a_fake_transport(monkeypatch):
    from app.extensions.host_api import HOST_TOKEN_ENV, HOST_URL_ENV
    from app.extensions.host_client import HostClient, HostUnavailable
    from app.extensions.manifest import ExtensionManifest

    manifest = ExtensionManifest.model_validate(json.loads((REPO / "extensions/watches/manifest.json").read_text("utf-8")))
    assert list(manifest.permissions) == ["gmail"] and list(manifest.read_only_tools) == ["watch_list"]
    monkeypatch.syspath_prepend(str(REPO / "extensions" / "watches" / "server"))
    server = importlib.import_module("watches_ext.server")
    seen = []

    def handler(request):
        seen.append((request.method, request.url.path, request.content))
        if request.url.path.endswith("/stop"):
            return httpx.Response(403, json={"detail": "Writes need a tool call the user approved."})
        return httpx.Response(201 if request.method == "POST" else 200, json={"ok": True})

    client = HostClient.from_env({HOST_URL_ENV: LOCAL, HOST_TOKEN_ENV: "t"}, transport=httpx.MockTransport(handler))
    assert server.list_watches(client) == {"ok": True}
    assert server.create(client, "Stripe", "job", "Stripe", None, None, None) == {"ok": True}
    assert json.loads(seen[1][2]) == {"label": "Stripe", "kind": "job", "company": "Stripe"}
    server.followup_draft(client, 3, "a@b.com", "Re: x", "Hi")
    assert seen[2][1] == "/api/v1/ext-host/watches/3/followup-draft"
    with pytest.raises(HostUnavailable, match="approved"):
        server.stop(client, 3)
