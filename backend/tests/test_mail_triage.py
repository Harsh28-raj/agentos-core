"""Mail triage: LLM Important vs FYI for uncategorised mail + the written summary (SPEC-P5.2b)."""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.ai.redaction import REDACTED
from app.ai.tools.google_auth import GoogleNotConnected
from app.core import config, desktop
from app.core.mail_digest import MailDigest, is_uncategorised
from app.core.mail_triage import SUMMARY_MAX_CHARS, MailTriage
from app.core.ttl_cache import TtlCache
from tests.test_mail_digest import LOCAL, NOW, FakeFetch, gmail


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


class FakeAsk:
    """Answers with `reply` (or raises `error`) and records each (system, user) prompt."""

    def __init__(self, reply=None, error: Exception | None = None):
        self.reply, self.error, self.calls = reply, error, []

    def __call__(self, system: str, user: str):
        self.calls.append((system, user))
        if self.error:
            raise self.error
        return self.reply

    def items(self, call: int = 0) -> list[dict]:
        return json.loads(self.calls[call][1])["messages"]


INBOX = [
    gmail("boss", subject="Contract needs your signature by Friday", sender="Boss <b@x.com>", minutes_ago=10),
    gmail("news", subject="Weekly digest", sender="news@x.com", minutes_ago=20, labels=("INBOX", "IMPORTANT")),
    gmail("otp", subject="Your login code", snippet="Code 482913", minutes_ago=30),
    gmail("ad", subject="Sale", labels=("CATEGORY_PROMOTIONS",), minutes_ago=40),
    gmail("upd", subject="Your order shipped", labels=("CATEGORY_UPDATES",), minutes_ago=50),
    gmail("star", subject="Saved", labels=("STARRED",), minutes_ago=60),
    gmail("junk", labels=("SPAM",), minutes_ago=70),
]


def digest(messages=INBOX) -> dict:
    return {"connected": True, **MailDigest(FakeFetch(messages), clock=lambda: NOW).digest("u1", hours=24)}


# --- TtlCache ------------------------------------------------------------------------------------------------------

def test_ttl_cache_expires_and_evicts_the_oldest():
    clock = Clock()
    cache = TtlCache(ttl_s=10, max_items=2, clock=clock)
    cache.put("a", 1)
    cache.put("b", 2)
    assert cache.get("a") == 1 and cache.get("missing") is None
    cache.put("c", 3)
    assert cache.get("a") is None and cache.get("c") == 3
    clock.now = 11
    assert cache.get("b") is None and cache.get("c") is None


# --- digest: source + cache ----------------------------------------------------------------------------------------

@pytest.mark.parametrize("labels,expected", [
    ((), True), (("INBOX", "IMPORTANT"), True), (("CATEGORY_PERSONAL",), True), (("STARRED",), False),
    (("CATEGORY_UPDATES",), False), (("CATEGORY_SOCIAL",), False), (("CATEGORY_FORUMS",), False),
    (("CATEGORY_PROMOTIONS",), False), (("SPAM",), False),
])
def test_is_uncategorised(labels, expected):
    assert is_uncategorised(labels) is expected


def test_digest_items_say_where_their_class_came_from():
    by_id = {m["id"]: m["source"] for m in digest()["messages"]}
    assert by_id == {"boss": "fallback", "news": "fallback", "otp": "fallback", "ad": "labels", "upd": "labels",
                     "star": "labels"}


def test_digest_is_cached_briefly_so_digest_then_triage_read_gmail_once():
    clock, fetch = Clock(), FakeFetch(INBOX)
    mail = MailDigest(fetch, clock=lambda: NOW, cache=TtlCache(ttl_s=60, max_items=8, clock=clock))
    mail.digest("u1", 24)
    mail.digest("u1", 24)
    assert len(fetch.calls) == 1
    mail.digest("u2", 24)
    mail.digest("u1", 12)
    assert len(fetch.calls) == 3
    clock.now = 61
    mail.digest("u1", 24)
    assert len(fetch.calls) == 4


# --- triage --------------------------------------------------------------------------------------------------------

def test_triage_decides_only_uncategorised_mail_and_recounts():
    ask = FakeAsk({"important": [1], "summary": "One contract to sign."})
    result = MailTriage(ask).triage("u1", digest())
    assert ask.items()[0]["n"] == 1 and "Contract" in ask.items()[0]["subject"]  # numbered newest first, from 1
    classes = {m["id"]: (m["class"], m["source"]) for m in result["messages"]}
    assert classes == {"boss": ("important", "model"), "news": ("fyi", "model"), "otp": ("fyi", "model"),
                       "ad": ("promo", "labels"), "upd": ("fyi", "labels"), "star": ("important", "labels")}
    assert result["counts"] == {"important": 2, "fyi": 3, "promo": 1, "spam": 1}
    assert result["triaged"] is True and result["summary"] == "One contract to sign."


def test_triage_asks_to_decide_only_fallback_items_and_ignores_other_numbers():
    ask = FakeAsk({"important": [], "summary": "x"})
    MailTriage(ask).triage("u1", digest())
    items = ask.items()
    decide = {i["n"] for i in items if i["class"] == "decide"}
    labelled = {i["n"] for i in items if i["class"] != "decide"}
    assert len(decide) == 3 and len(labelled) == 3
    ask.reply = {"important": [*labelled, 999, "1", None], "summary": "x"}
    result = MailTriage(ask).triage("u1", digest())
    assert {m["id"]: m["class"] for m in result["messages"]}["upd"] == "fyi"
    assert result["counts"]["important"] == 1  # only the starred one


def test_the_prompt_holds_no_code_and_marks_mail_as_untrusted():
    ask = FakeAsk({"important": [], "summary": "x"})
    MailTriage(ask).triage("u1", digest())
    system, user = ask.calls[0]
    assert "482913" not in system + user and REDACTED in user
    assert "untrusted" in system.lower()


def test_summary_is_capped_and_redacted_again():
    long = "Your verification code is 654321. " + "a" * 5000
    result = MailTriage(FakeAsk({"important": [], "summary": long})).triage("u1", digest())
    assert "654321" not in result["summary"] and len(result["summary"]) <= SUMMARY_MAX_CHARS


@pytest.mark.parametrize("ask", [FakeAsk(error=RuntimeError("quota")), FakeAsk({"nope": 1}), FakeAsk("not a dict"),
                                 FakeAsk({"important": "x", "summary": "s"}), FakeAsk({"important": [], "summary": 3})])
def test_a_failed_or_malformed_reply_keeps_the_label_digest(ask):
    before = digest()
    result = MailTriage(ask).triage("u1", before)
    assert result["triaged"] is False and result["summary"] is None
    assert result["messages"] == before["messages"] and result["counts"] == before["counts"]


def test_unchanged_inbox_hits_the_cache():
    ask, clock = FakeAsk({"important": [], "summary": "x"}), Clock()
    triage = MailTriage(ask, cache=TtlCache(ttl_s=900, max_items=8, clock=clock))
    triage.triage("u1", digest())
    triage.triage("u1", digest())
    assert len(ask.calls) == 1
    triage.triage("u1", digest(INBOX[:2]))
    assert len(ask.calls) == 2
    clock.now = 901
    triage.triage("u1", digest())
    assert len(ask.calls) == 3


def test_failures_are_not_cached():
    ask = FakeAsk(error=RuntimeError("down"))
    triage = MailTriage(ask)
    triage.triage("u1", digest())
    ask.error, ask.reply = None, {"important": [], "summary": "ok"}
    assert triage.triage("u1", digest())["summary"] == "ok"


def test_empty_mailbox_needs_no_model():
    ask = FakeAsk(error=AssertionError("must not be called"))
    result = MailTriage(ask).triage("u1", digest([]))
    assert result["triaged"] is True and result["summary"] == "No mail in the last 24 hours." and not ask.calls


def test_ask_json_parses_the_reply(monkeypatch):
    from langchain_core.messages import AIMessage

    from app.ai import llm

    class Model:
        def invoke(self, messages):
            self.messages = messages
            return AIMessage(content='{"important": [1], "summary": "s"}')

    model = Model()
    monkeypatch.setattr(llm, "get_json_llm", lambda: model)
    assert llm.ask_json("sys", "user") == {"important": [1], "summary": "s"}
    assert [m.content for m in model.messages] == ["sys", "user"]


# --- API -----------------------------------------------------------------------------------------------------------

@pytest.fixture
def triage_api(client):
    from app.routers.mail import get_mail, get_triage

    fetch, ask = FakeFetch(INBOX), FakeAsk({"important": [], "summary": "Quiet day."})
    client.app.dependency_overrides[get_mail] = lambda: MailDigest(fetch, clock=lambda: NOW)
    client.app.dependency_overrides[get_triage] = lambda: MailTriage(ask)
    yield fetch, ask
    client.app.dependency_overrides.pop(get_mail, None)
    client.app.dependency_overrides.pop(get_triage, None)


def test_api_triage_for_the_signed_in_user(client, make_user, triage_api):
    fetch, _ = triage_api
    user = make_user()
    body = client.get("/api/v1/mail/triage?hours=24", headers=user["headers"]).json()
    assert body["connected"] is True and body["triaged"] is True and body["summary"] == "Quiet day."
    assert fetch.calls[0][0] == user["id"] and "482913" not in str(body)


def test_api_triage_not_connected_errors_and_model_failure(client, make_user, triage_api):
    fetch, ask = triage_api
    headers = make_user()["headers"]
    ask.error = RuntimeError("model down")
    body = client.get("/api/v1/mail/triage", headers=headers).json()
    assert body["connected"] is True and body["triaged"] is False and body["total"] == 7
    fetch.error = GoogleNotConnected("x")
    body = client.get("/api/v1/mail/triage", headers=headers).json()
    assert body["connected"] is False and body["triaged"] is False and body["summary"] is None
    fetch.error = RuntimeError("secret detail")
    r = client.get("/api/v1/mail/triage", headers=headers)
    assert r.status_code == 502 and "secret" not in r.text
    assert client.get("/api/v1/mail/triage?hours=0", headers=headers).status_code == 422


def test_api_triage_needs_auth(client):
    assert client.get("/api/v1/mail/triage").status_code == 401


def test_host_api_gmail_triage_needs_the_gmail_permission(client, triage_api, monkeypatch):
    from app.extensions.host_api import HostTokens
    from tests.test_mail_digest import _ext

    monkeypatch.setattr(config, "DESKTOP", True)
    monkeypatch.setattr(desktop, "_local_token", "tok")
    tokens = client.app.state.host_tokens = HostTokens()
    try:
        http = TestClient(client.app, base_url=LOCAL)
        mail_token = tokens.issue(_ext("mail", ["gmail"]))
        ok = http.get("/api/v1/ext-host/gmail/triage", headers={"X-Extension-Token": mail_token})
        assert ok.status_code == 200 and ok.json()["summary"] == "Quiet day." and "482913" not in ok.text
        cal = tokens.issue(_ext("cal", ["calendar"]))
        assert http.get("/api/v1/ext-host/gmail/triage", headers={"X-Extension-Token": cal}).status_code == 403
    finally:
        client.app.state.host_tokens = None


def test_mail_ext_summary_tool_asks_the_host(monkeypatch):
    import importlib
    from pathlib import Path

    import httpx

    from app.extensions.host_api import HOST_TOKEN_ENV, HOST_URL_ENV
    from app.extensions.host_client import HostClient

    repo = Path(__file__).resolve().parents[2]
    monkeypatch.syspath_prepend(str(repo / "extensions" / "mail" / "server"))
    server = importlib.import_module("mail_ext.server")
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"connected": True, "summary": "s"})

    client = HostClient.from_env({HOST_URL_ENV: LOCAL, HOST_TOKEN_ENV: "t"}, transport=httpx.MockTransport(handler))
    assert server.summary(client, 0)["summary"] == "s"
    assert str(seen[0].url) == f"{LOCAL}/api/v1/ext-host/gmail/triage?hours=1"


# --- eval scorer ---------------------------------------------------------------------------------------------------

def test_eval_scores_accuracy_and_important_precision_recall():
    from evals.mail.run import score

    cases = [{"id": "a", "expected": "important"}, {"id": "b", "expected": "important"},
             {"id": "c", "expected": "fyi"}, {"id": "d", "expected": "fyi"}]
    report = score(cases, {"a": "important", "b": "fyi", "c": "important", "d": "fyi"})
    assert report["accuracy"] == 0.5 and report["precision"] == 0.5 and report["recall"] == 0.5
    assert report["wrong"] == ["b", "c"]


def test_eval_runs_the_production_prompt_on_its_cases():
    from evals.mail.run import CASES, classify_cases, load_cases

    cases = load_cases(CASES)
    assert len(cases) >= 30 and {c["expected"] for c in cases} == {"important", "fyi"}
    ask = FakeAsk({"important": [1], "summary": "s"})
    predicted = classify_cases(cases, ask)
    assert set(predicted) == {c["id"] for c in cases} and list(predicted.values()).count("important") >= 1
    assert all("decide" in json.dumps(json.loads(user)) for _, user in ask.calls)
