"""Extension → core host API with per-extension tokens, and the `calendar` built-in (SPEC-P5.4b, D-48)."""
from __future__ import annotations

import asyncio
import importlib
import json
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core import config, desktop
from app.core.calendar_agenda import CalendarAgenda
from app.extensions.host_api import HOST_TOKEN_ENV, HOST_URL_ENV, HostAccess, HostTokens, host_env
from app.extensions.loader import LoadedExtension
from app.extensions.manifest import ExtensionManifest
from app.extensions.runner import LaunchSpec, ToolInfo
from app.extensions.supervisor import Supervisor, SupervisorOptions

REPO = Path(__file__).resolve().parents[2]
LOCAL = "http://127.0.0.1:10000"


def make_ext(ext_id: str = "cal", permissions=("calendar",)) -> LoadedExtension:
    manifest = ExtensionManifest.model_validate({
        "manifest_version": 1, "id": ext_id, "name": "Cal", "version": "1.0.0", "publisher": "Test",
        "core": {"min": "0.1.0"}, "server": {"type": "python", "module": "server"},
        "permissions": list(permissions)})
    return LoadedExtension(manifest, Path("ext") / ext_id, False)


# --- HostTokens / host_env --------------------------------------------------------------------------------------------

def test_tokens_resolve_replace_and_revoke():
    tokens, ext = HostTokens(), make_ext()
    first = tokens.issue(ext)
    assert len(first) >= 40 and tokens.resolve(first) is ext
    second = tokens.issue(ext)
    assert second != first and tokens.resolve(first) is None and tokens.resolve(second) is ext
    tokens.revoke(ext.id)
    assert tokens.resolve(second) is None
    assert tokens.resolve("") is None and tokens.resolve("nope") is None


def test_host_env_only_for_mediated_permissions():
    access = HostAccess(HostTokens(), lambda: LOCAL)
    env = host_env(access, make_ext())
    assert env[HOST_URL_ENV] == LOCAL and access.tokens.resolve(env[HOST_TOKEN_ENV]).id == "cal"
    assert host_env(access, make_ext("notes", permissions=("files.read", "network"))) == {}
    assert host_env(None, make_ext()) == {}


# --- supervisor --------------------------------------------------------------------------------------------------------

class CapturingRunner:
    launches: list[LaunchSpec] = []

    def __init__(self, launch: LaunchSpec) -> None:
        CapturingRunner.launches.append(launch)
        self._exited = asyncio.Event()

    async def start(self):
        return (ToolInfo("calendar_agenda", None, "", {}),)

    async def call_tool(self, name: str, arguments: Mapping[str, Any], *, timeout_s: float | None = None):
        raise NotImplementedError

    async def wait_exited(self) -> None:
        await self._exited.wait()

    async def stop(self) -> None:
        self._exited.set()

    def stderr_tail(self):
        return ()


class NoEnvs:
    async def ensure(self, ext):
        return Path(sys.executable)


def test_supervisor_passes_the_host_env_and_revokes_on_stop():
    access = HostAccess(HostTokens(), lambda: LOCAL)
    CapturingRunner.launches = []

    async def scenario():
        sup = Supervisor(NoEnvs(), lambda ext: {}, CapturingRunner, SupervisorOptions(host=access))
        ext = make_ext()
        await sup.start(ext)
        token = CapturingRunner.launches[-1].env[HOST_TOKEN_ENV]
        assert access.tokens.resolve(token) is ext
        assert CapturingRunner.launches[-1].env[HOST_URL_ENV] == LOCAL
        await sup.stop(ext.id)
        assert access.tokens.resolve(token) is None
        await sup.stop_all()

    asyncio.run(scenario())


# --- API ---------------------------------------------------------------------------------------------------------------

class FakeFetch:
    def __init__(self):
        self.calls = []

    def __call__(self, user_id, start, end):
        self.calls.append(user_id)
        return [{"summary": "Standup", "start": {"dateTime": "2026-12-07T10:00:00+00:00"},
                 "end": {"dateTime": "2026-12-07T10:30:00+00:00"}}]


@pytest.fixture
def host_api(client, monkeypatch):
    from app.routers.calendar import get_agenda

    monkeypatch.setattr(config, "DESKTOP", True)
    monkeypatch.setattr(desktop, "_local_token", "tok")
    tokens, fetch = HostTokens(), FakeFetch()
    client.app.state.host_tokens = tokens
    client.app.dependency_overrides[get_agenda] = lambda: CalendarAgenda(fetch, "UTC")
    yield TestClient(client.app, base_url=LOCAL), tokens, fetch
    client.app.dependency_overrides.pop(get_agenda, None)
    client.app.state.host_tokens = None


def test_api_declared_permission_gets_the_local_users_agenda(host_api):
    http, tokens, fetch = host_api
    token = tokens.issue(make_ext())
    r = http.get("/api/v1/ext-host/calendar/agenda?day=tomorrow", headers={"X-Extension-Token": token})
    assert r.status_code == 200 and r.json()["connected"] is True and r.json()["day"] == "tomorrow"
    local = http.get("/api/v1/auth/me", headers={"Authorization": "Bearer tok"}).json()["id"]
    assert fetch.calls == [local]


def test_api_unknown_token_is_401_and_undeclared_permission_403(host_api):
    http, tokens, fetch = host_api
    assert http.get("/api/v1/ext-host/calendar/agenda").status_code == 401
    assert http.get("/api/v1/ext-host/calendar/agenda", headers={"X-Extension-Token": "x"}).status_code == 401
    # the local token is not an extension token
    assert http.get("/api/v1/ext-host/calendar/agenda", headers={"X-Extension-Token": "tok"}).status_code == 401
    token = tokens.issue(make_ext("notes", permissions=("network",)))
    r = http.get("/api/v1/ext-host/calendar/agenda", headers={"X-Extension-Token": token})
    assert r.status_code == 403 and fetch.calls == []


def test_api_is_desktop_only(client, monkeypatch):
    monkeypatch.setattr(config, "DESKTOP", False)
    assert client.get("/api/v1/ext-host/calendar/agenda", headers={"X-Extension-Token": "x"}).status_code == 404


# --- the calendar built-in --------------------------------------------------------------------------------------------

@pytest.fixture
def calendar_ext(monkeypatch):
    monkeypatch.syspath_prepend(str(REPO / "extensions" / "calendar" / "server"))
    return importlib.import_module("calendar_ext.server")


def test_manifest_declares_calendar_and_read_only_tool():
    data = json.loads((REPO / "extensions" / "calendar" / "manifest.json").read_text(encoding="utf-8"))
    manifest = ExtensionManifest.model_validate(data)
    assert list(manifest.permissions) == ["calendar"] and list(manifest.read_only_tools) == ["calendar_agenda"]
    assert manifest.server.uses_core_runtime


def test_client_sends_the_token_and_returns_the_agenda(calendar_ext):
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"connected": True, "day": "today", "events": [], "free": []})

    client = calendar_ext.HostClient.from_env({HOST_URL_ENV: LOCAL, HOST_TOKEN_ENV: "t0k"},
                                              transport=httpx.MockTransport(handler))
    assert calendar_ext.agenda(client, "today")["connected"] is True
    assert str(seen[0].url) == f"{LOCAL}/api/v1/ext-host/calendar/agenda?day=today"
    assert seen[0].headers["X-Extension-Token"] == "t0k"


def test_client_errors_are_plain(calendar_ext):
    with pytest.raises(calendar_ext.CalendarUnavailable):
        calendar_ext.HostClient.from_env({})
    client = calendar_ext.HostClient.from_env({HOST_URL_ENV: LOCAL, HOST_TOKEN_ENV: "t"},
                                              transport=httpx.MockTransport(lambda r: httpx.Response(502, json={})))
    with pytest.raises(calendar_ext.CalendarUnavailable, match="not reachable"):
        calendar_ext.agenda(client, "tomorrow")
    assert calendar_ext.normalize_day("yesterday") == "today"

