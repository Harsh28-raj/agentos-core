"""Connect Google from the desktop app (SPEC-P5.1b): PKCE sign-in state, the loopback callback, the store."""
from __future__ import annotations

import json
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

from app.core import config, desktop
from app.core.google_desktop_auth import MAX_PENDING, DesktopSignIn, SignInExpired, google_flow_factory
from app.platform import Platform, Unsupported
from app.routers import google_desktop
from app.routers import settings as settings_router

LOCAL = "http://127.0.0.1:10000"
AUTH = {"Authorization": "Bearer tok"}
REDIRECT = "http://127.0.0.1:10000/api/v1/integrations/google/desktop/callback"


class FakeFlow:
    instances: list[FakeFlow] = []

    def __init__(self, redirect_uri: str, verifier: str | None) -> None:
        self.redirect_uri, self.code_verifier = redirect_uri, verifier or "generated-verifier"
        self.codes: list[str] = []
        self.credentials = type("C", (), {"to_json": lambda _s: json.dumps({"token": "t", "refresh_token": "r"})})()
        FakeFlow.instances.append(self)

    def authorization_url(self, **kwargs):
        return f"https://accounts.google.com/o/oauth2/auth?state={kwargs['state']}&code_challenge=x", kwargs["state"]

    def fetch_token(self, code: str):
        if code == "bad":
            raise ValueError("invalid_grant")
        self.codes.append(code)


def state_of(url: str) -> str:
    return parse_qs(urlsplit(url).query)["state"][0]


# --- sign-in state --------------------------------------------------------------------------------------------------

def test_start_then_finish_uses_the_same_verifier_and_redirect():
    FakeFlow.instances.clear()
    sign_in = DesktopSignIn(FakeFlow)
    url = sign_in.start("7", REDIRECT)
    assert url.startswith("https://accounts.google.com/") and "code_challenge" in url
    user_id, info = sign_in.finish(state_of(url), "the-code")
    exchange = FakeFlow.instances[-1]
    assert user_id == "7" and info == {"token": "t", "refresh_token": "r"}
    assert exchange.code_verifier == "generated-verifier" and exchange.redirect_uri == REDIRECT
    assert exchange.codes == ["the-code"]


def test_state_is_single_use_unguessable_and_expires():
    now = [0.0]
    sign_in = DesktopSignIn(FakeFlow, clock=lambda: now[0])
    first, second = sign_in.start("1", REDIRECT), sign_in.start("1", REDIRECT)
    assert state_of(first) != state_of(second) and len(state_of(first)) >= 40
    sign_in.finish(state_of(first), "c")
    with pytest.raises(SignInExpired):
        sign_in.finish(state_of(first), "c")
    with pytest.raises(SignInExpired):
        sign_in.finish("made-up", "c")
    now[0] = 601
    with pytest.raises(SignInExpired):
        sign_in.finish(state_of(second), "c")


def test_failed_exchange_still_consumes_the_state():
    sign_in = DesktopSignIn(FakeFlow)
    url = sign_in.start("1", REDIRECT)
    with pytest.raises(ValueError):
        sign_in.finish(state_of(url), "bad")
    with pytest.raises(SignInExpired):
        sign_in.finish(state_of(url), "good")


def test_pending_is_capped():
    sign_in = DesktopSignIn(FakeFlow)
    urls = [sign_in.start("1", REDIRECT) for _ in range(MAX_PENDING + 1)]
    with pytest.raises(SignInExpired):
        sign_in.finish(state_of(urls[0]), "c")  # the oldest was dropped
    sign_in.finish(state_of(urls[-1]), "c")


def test_real_factory_builds_a_pkce_google_url():
    make = google_flow_factory("cid.apps.googleusercontent.com", "csecret", ["https://www.googleapis.com/auth/gmail.readonly"])
    url = DesktopSignIn(make).start("1", REDIRECT)
    query = parse_qs(urlsplit(url).query)
    assert url.startswith("https://accounts.google.com/o/oauth2/auth")
    assert query["code_challenge_method"] == ["S256"] and query["redirect_uri"] == [REDIRECT]
    assert query["access_type"] == ["offline"] and "csecret" not in url


# --- API ------------------------------------------------------------------------------------------------------------

class OpeningPlatform(Platform):
    def __init__(self) -> None:
        super().__init__()
        self.opened: list[str] = []

    def open_url(self, url: str):
        self.opened.append(url)
        return None


@pytest.fixture
def api(client, monkeypatch):
    monkeypatch.setattr(config, "DESKTOP", True)
    monkeypatch.setattr(config, "GOOGLE_CLIENT_ID", "cid")
    monkeypatch.setattr(config, "GOOGLE_CLIENT_SECRET", "csecret")
    monkeypatch.setattr(desktop, "_local_token", "tok")
    platform, sign_in, saved = OpeningPlatform(), DesktopSignIn(FakeFlow), {}
    store = type("S", (), {"save": lambda _s, uid, info: saved.update({uid: info})})()
    monkeypatch.setattr(google_desktop, "token_store", lambda: store)
    client.app.dependency_overrides[google_desktop.get_sign_in] = lambda: sign_in
    client.app.dependency_overrides[settings_router.get_platform] = lambda: platform
    yield TestClient(client.app, base_url=LOCAL), platform, saved
    client.app.dependency_overrides.pop(google_desktop.get_sign_in, None)
    client.app.dependency_overrides.pop(settings_router.get_platform, None)


def test_desktop_only(client):
    assert client.post("/api/v1/integrations/google/desktop/start").status_code == 404


def test_start_opens_google_and_callback_saves_for_the_starting_user(api):
    http, platform, saved = api
    assert http.post("/api/v1/integrations/google/desktop/start").status_code == 401
    body = http.post("/api/v1/integrations/google/desktop/start", headers=AUTH).json()
    assert body["opened"] is True and platform.opened == [body["url"]]
    me = http.get("/api/v1/auth/me", headers=AUTH).json()
    res = http.get(f"/api/v1/integrations/google/desktop/callback?code=c1&state={state_of(body['url'])}")
    assert res.status_code == 200 and "connected" in res.text
    assert saved == {str(me["id"]): {"token": "t", "refresh_token": "r"}}
    again = http.get(f"/api/v1/integrations/google/desktop/callback?code=c1&state={state_of(body['url'])}")
    assert again.status_code == 400 and "expired" in again.text


@pytest.mark.parametrize("query", ["error=access_denied&state=x", "code=c", "state=x", "code=c&state=unknown",
                                   "code=c&state=<script>alert(1)</script>"])
def test_callback_failures_save_nothing_and_echo_nothing(api, query):
    http, _, saved = api
    res = http.get(f"/api/v1/integrations/google/desktop/callback?{query}")
    assert res.status_code == 400 and saved == {} and "<script>" not in res.text
    assert res.headers["cache-control"] == "no-store"


def test_start_unconfigured(api, monkeypatch):
    http, platform, _ = api
    monkeypatch.setattr(config, "GOOGLE_CLIENT_SECRET", None)
    res = http.post("/api/v1/integrations/google/desktop/start", headers=AUTH)
    assert res.status_code == 503 and "keys set google" in res.json()["detail"] and platform.opened == []


def test_status_reports_desktop_configuration(api, monkeypatch):
    http, _, _ = api
    monkeypatch.setattr("app.routers.integrations.is_connected", lambda uid: False)
    assert http.get("/api/v1/integrations/google/status", headers=AUTH).json() == {"configured": True,
                                                                                 "connected": False}


def test_open_url_unsupported_on_the_base_platform():
    assert isinstance(Platform().open_url("https://accounts.google.com/x"), Unsupported)


def test_google_secret_is_a_keychain_provider():
    assert desktop.PROVIDERS["google"] == "google_client_secret"
    assert desktop.KEYCHAIN_SECRETS["GOOGLE_CLIENT_SECRET"] == "google_client_secret"
