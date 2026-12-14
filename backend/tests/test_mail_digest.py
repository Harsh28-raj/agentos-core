"""Mail digest, OTP codes and the mail API (SPEC-P5.2a)."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.ai.redaction import REDACTED
from app.ai.tools.google_auth import GoogleNotConnected
from app.core import config, desktop
from app.core.mail_digest import MailDigest, classify, parse_message

NOW = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
LOCAL = "http://127.0.0.1:10000"
AUTH = {"Authorization": "Bearer tok"}


def gmail(msg_id: str, *, subject: str = "Hello", snippet: str = "Hi there", sender: str = "a@x.com",
          minutes_ago: int = 5, labels=("INBOX",)) -> dict:
    received = NOW - timedelta(minutes=minutes_ago)
    return {"id": msg_id, "snippet": snippet, "labelIds": list(labels),
            "internalDate": str(int(received.timestamp() * 1000)),
            "payload": {"headers": [{"name": "From", "value": sender}, {"name": "Subject", "value": subject}]}}


class FakeFetch:
    def __init__(self, messages=(), error: Exception | None = None):
        self.messages, self.error, self.calls = list(messages), error, []

    def __call__(self, user_id, query, limit):
        self.calls.append((user_id, query, limit))
        if self.error:
            raise self.error
        return self.messages[:limit]


def test_parse_message():
    m = parse_message(gmail("m1", subject="Invoice", sender="Shop <s@shop.com>", labels=("IMPORTANT",)))
    assert (m.id, m.sender, m.subject, m.snippet, m.labels) == ("m1", "Shop <s@shop.com>", "Invoice", "Hi there",
                                                                 ("IMPORTANT",))
    assert m.received == NOW - timedelta(minutes=5)
    assert parse_message({"id": "m2"}).subject == "(no subject)"


@pytest.mark.parametrize("labels,expected", [
    (("SPAM", "IMPORTANT"), "spam"), (("CATEGORY_PROMOTIONS", "IMPORTANT"), "promo"), (("IMPORTANT",), "important"),
    (("STARRED", "CATEGORY_UPDATES"), "important"), (("CATEGORY_SOCIAL",), "fyi"), (("CATEGORY_UPDATES",), "fyi"),
    ((), "fyi"),
])
def test_classify(labels, expected):
    assert classify(labels) == expected


def test_digest_counts_orders_redacts_and_hides_spam():
    fetch = FakeFetch([
        gmail("old", subject="Report", minutes_ago=300, labels=("IMPORTANT",)),
        gmail("new", subject="Your login code", snippet="Hi,\n\n482913", minutes_ago=1),
        gmail("ad", subject="Sale", labels=("CATEGORY_PROMOTIONS",), minutes_ago=50),
        gmail("junk", labels=("SPAM",), minutes_ago=2),
    ])
    d = MailDigest(fetch, clock=lambda: NOW).digest("u1", hours=24)
    assert fetch.calls[0][0] == "u1" and fetch.calls[0][1] == f"after:{int((NOW - timedelta(hours=24)).timestamp())}"
    assert d["total"] == 4 and d["counts"] == {"important": 1, "fyi": 1, "promo": 1, "spam": 1}
    assert [m["id"] for m in d["messages"]] == ["new", "ad", "old"]
    assert "482913" not in str(d) and REDACTED in d["messages"][0]["snippet"]
    assert d["messages"][2]["class"] == "important"


# A real Meta recovery mail: no keyword in the subject, "code" only in the (HTML-escaped) snippet
META_SUBJECT = "Use 706626 to get back into your account"
META_SNIPPET = "Here&#39;s important information about your Meta Account. Here&#39;s your code to get back in"


def test_a_code_in_the_subject_is_hidden_when_only_the_snippet_names_it():
    fetch = FakeFetch([gmail("meta", subject=META_SUBJECT, snippet=META_SNIPPET, labels=("IMPORTANT",))])
    d = MailDigest(fetch, clock=lambda: NOW).digest("u1", hours=24)
    item = d["messages"][0]
    assert "706626" not in str(d)
    assert item["subject"] == f"Use {REDACTED} to get back into your account"
    assert item["snippet"].startswith("Here's important information")  # HTML entities decoded for display


def test_the_code_card_finds_a_code_in_the_subject_named_by_the_snippet():
    fetch = FakeFetch([gmail("meta", subject=META_SUBJECT, snippet=META_SNIPPET, minutes_ago=2)])
    assert [c["code"] for c in MailDigest(fetch, clock=lambda: NOW).codes("u1")] == ["706626"]


def test_digest_drops_messages_outside_the_window():
    fetch = FakeFetch([gmail("a", minutes_ago=60), gmail("b", minutes_ago=60 * 30)])
    d = MailDigest(fetch, clock=lambda: NOW).digest("u1", hours=24)
    assert [m["id"] for m in d["messages"]] == ["a"]


def test_codes_newest_first_with_expiry_and_keyword_needed():
    fetch = FakeFetch([
        gmail("c1", subject="Your verification code", snippet="Use 111111", minutes_ago=8),
        gmail("c2", subject="Sign in", snippet="Your code is 222222", minutes_ago=2),
        gmail("plain", subject="Order 12345 shipped", minutes_ago=1),
        gmail("old", subject="OTP", snippet="333333", minutes_ago=40),
    ])
    codes = MailDigest(fetch, clock=lambda: NOW).codes("u1", minutes=15)
    assert [c["code"] for c in codes] == ["222222", "111111"]
    assert codes[0]["message_id"] == "c2"
    assert codes[0]["expires_at"] == (NOW - timedelta(minutes=2) + timedelta(minutes=10)).isoformat()


def test_codes_already_expired_are_left_out():
    fetch = FakeFetch([gmail("c1", subject="OTP", snippet="Your code 123456", minutes_ago=12)])
    assert MailDigest(fetch, clock=lambda: NOW).codes("u1", minutes=15) == []


# --- API -----------------------------------------------------------------------------------------------------------

@pytest.fixture
def mail_api(client):
    from app.routers.mail import get_mail

    fetch = FakeFetch([gmail("m1", subject="Your login code", snippet="Code 482913", minutes_ago=1)])
    client.app.dependency_overrides[get_mail] = lambda: MailDigest(fetch, clock=lambda: NOW)
    yield fetch
    client.app.dependency_overrides.pop(get_mail, None)


def test_api_digest_for_the_signed_in_user(client, make_user, mail_api):
    user = make_user()
    body = client.get("/api/v1/mail/digest?hours=24", headers=user["headers"]).json()
    assert body["connected"] is True and body["total"] == 1 and "482913" not in str(body)
    assert mail_api.calls[0][0] == user["id"]


def test_api_digest_not_connected_and_errors(client, make_user, mail_api):
    headers = make_user()["headers"]
    mail_api.error = GoogleNotConnected("detail")
    assert client.get("/api/v1/mail/digest", headers=headers).json()["connected"] is False
    mail_api.error = RuntimeError("secret detail")
    r = client.get("/api/v1/mail/digest", headers=headers)
    assert r.status_code == 502 and "secret" not in r.text
    assert client.get("/api/v1/mail/digest?hours=0", headers=headers).status_code == 422
    assert client.get("/api/v1/mail/digest?hours=100", headers=headers).status_code == 422


def test_api_codes_are_desktop_only(client, make_user, mail_api):
    assert client.get("/api/v1/mail/codes", headers=make_user()["headers"]).status_code == 404


def test_api_codes_on_desktop_are_not_cached(client, mail_api, monkeypatch):
    monkeypatch.setattr(config, "DESKTOP", True)
    monkeypatch.setattr(desktop, "_local_token", "tok")
    http = TestClient(client.app, base_url=LOCAL)
    r = http.get("/api/v1/mail/codes", headers=AUTH)
    assert r.status_code == 200 and r.json()["codes"][0]["code"] == "482913"
    assert r.headers["cache-control"] == "no-store"


# --- host API + the mail built-in ----------------------------------------------------------------------------------

def _ext(ext_id: str, permissions):
    from pathlib import Path

    from app.extensions.loader import LoadedExtension
    from app.extensions.manifest import ExtensionManifest
    manifest = ExtensionManifest.model_validate({
        "manifest_version": 1, "id": ext_id, "name": "X", "version": "1.0.0", "publisher": "Test",
        "core": {"min": "0.1.0"}, "server": {"type": "python", "module": "server"}, "permissions": list(permissions)})
    return LoadedExtension(manifest, Path("ext") / ext_id, False)


def test_host_api_gmail_digest_needs_the_gmail_permission(client, mail_api, monkeypatch):
    from app.extensions.host_api import HostTokens

    monkeypatch.setattr(config, "DESKTOP", True)
    monkeypatch.setattr(desktop, "_local_token", "tok")
    tokens = client.app.state.host_tokens = HostTokens()
    try:
        http = TestClient(client.app, base_url=LOCAL)
        ok = http.get("/api/v1/ext-host/gmail/digest", headers={"X-Extension-Token": tokens.issue(_ext("mail", ["gmail"]))})
        assert ok.status_code == 200 and ok.json()["total"] == 1 and "482913" not in ok.text
        cal = tokens.issue(_ext("cal", ["calendar"]))
        assert http.get("/api/v1/ext-host/gmail/digest", headers={"X-Extension-Token": cal}).status_code == 403
        assert http.get("/api/v1/ext-host/gmail/codes", headers={"X-Extension-Token": cal}).status_code == 404
    finally:
        client.app.state.host_tokens = None


def test_mail_ext_asks_the_host_for_the_digest(monkeypatch):
    import importlib
    import json
    from pathlib import Path

    import httpx

    from app.extensions.host_api import HOST_TOKEN_ENV, HOST_URL_ENV
    from app.extensions.host_client import HostClient
    from app.extensions.manifest import ExtensionManifest

    repo = Path(__file__).resolve().parents[2]
    manifest = ExtensionManifest.model_validate(json.loads((repo / "extensions/mail/manifest.json").read_text("utf-8")))
    assert list(manifest.permissions) == ["gmail"] and list(manifest.read_only_tools) == ["mail_digest", "mail_summary"]
    monkeypatch.syspath_prepend(str(repo / "extensions" / "mail" / "server"))
    server = importlib.import_module("mail_ext.server")
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"connected": True, "total": 0})

    client = HostClient.from_env({HOST_URL_ENV: LOCAL, HOST_TOKEN_ENV: "t"}, transport=httpx.MockTransport(handler))
    assert server.digest(client, 500)["connected"] is True
    assert str(seen[0].url) == f"{LOCAL}/api/v1/ext-host/gmail/digest?hours=72"
