"""Extensions page (SPEC-P2.6): the disabled setting, the host's page operations and the API."""
from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core import config, desktop, settings_store
from app.extensions.host import ExtensionDisabled, ExtensionHost
from app.extensions.loader import DiscoveryResult, LoadedExtension, Problem
from app.extensions.manifest import ExtensionManifest
from app.extensions.supervisor import ExtensionState, ExtensionStatus, UnknownExtension
from app.extensions.usage import CallOutcome
from app.routers import settings as settings_router

LOCAL = "http://127.0.0.1:10000"
AUTH = {"Authorization": "Bearer tok"}


def make_ext(ext_id: str, *, builtin: bool = True, ui_slot: str | None = None) -> LoadedExtension:
    manifest = ExtensionManifest.model_validate({
        "manifest_version": 1, "id": ext_id, "name": ext_id.title(), "version": "1.2.0", "publisher": "Test",
        "description": f"{ext_id} things", "core": {"min": "0.1.0"},
        "server": {"type": "python", "module": "server"},
        **({"ui": {"module": "ui/index.js", "slot": ui_slot}} if ui_slot else {})})
    return LoadedExtension(manifest, Path("ext") / ext_id, builtin)


class FakeSupervisor:
    """Tracks what the host asks for; extensions run as soon as they start."""

    def __init__(self) -> None:
        self.states: dict[str, ExtensionState] = {}
        self.log: list[tuple[str, str]] = []

    def _status(self, ext_id: str) -> ExtensionStatus:
        state = self.states[ext_id]
        tools = ("status",) if state is ExtensionState.RUNNING else ()
        return ExtensionStatus(ext_id, state, None, ("line 1", "line 2"), tools, 0, ())

    async def start(self, ext):
        self.log.append(("start", ext.id))
        self.states[ext.id] = ExtensionState.RUNNING
        return self._status(ext.id)

    async def start_all(self, extensions):
        return {ext.id: await self.start(ext) for ext in extensions}

    async def stop(self, ext_id):
        self.log.append(("stop", ext_id))
        self.states[ext_id] = ExtensionState.STOPPED
        return self._status(ext_id)

    async def restart(self, ext_id):
        self.log.append(("restart", ext_id))
        self.states[ext_id] = ExtensionState.RUNNING
        return self._status(ext_id)

    async def stop_all(self):
        pass

    def status(self, ext_id):
        return self._status(ext_id) if ext_id in self.states else None

    def statuses(self):
        return {ext_id: self._status(ext_id) for ext_id in self.states}

    def tools(self):
        return {i: ("status",) for i, state in self.states.items() if state is ExtensionState.RUNNING}


def make_host(*, disabled=()) -> tuple[ExtensionHost, FakeSupervisor]:
    discovery = DiscoveryResult((make_ext("alpha"), make_ext("beta", builtin=False)),
                                (Problem("broken", Path("/home/someone/.agentos/extensions/broken"), "bad manifest"),))
    sup = FakeSupervisor()
    return ExtensionHost(discovery, sup, disabled=disabled), sup


# --- setting --------------------------------------------------------------------------------------------------

def test_view_names_the_ui_slot_for_the_radial_menu():
    from app.extensions.views import build_view

    def slot(ext):
        return build_view(ext, None, None, enabled=True).as_dict()["ui_slot"]

    assert slot(make_ext("notes", ui_slot="radial")) == "radial"
    assert slot(make_ext("notes", ui_slot="panel")) == "panel"
    assert slot(make_ext("notes")) is None


def test_disabled_extensions_setting_validates_ids_and_drops_duplicates(tmp_path):
    path = tmp_path / "config.toml"
    settings_store.update(path, {"disabled_extensions": ["alpha", "beta", "alpha"]})
    assert settings_store.app_setting(path, "disabled_extensions") == ["alpha", "beta"]
    for bad in (["Bad Id"], "alpha", [1], ["con"]):
        with pytest.raises(settings_store.SettingError):
            settings_store.update(path, {"disabled_extensions": bad})


def test_a_hand_broken_setting_falls_back_to_the_default(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text('[app]\ndisabled_extensions = "alpha"\n', encoding="utf-8")
    assert settings_store.app_setting(path, "disabled_extensions") == []


# --- host -----------------------------------------------------------------------------------------------------

def test_disabled_extensions_never_start():
    host, sup = make_host(disabled=["beta"])

    async def run():
        await host.ensure_started()
        return host.overview()

    views = asyncio.run(run())
    assert sup.log == [("start", "alpha")]
    assert [(v.id, v.enabled, v.state) for v in views] == [("alpha", True, "running"), ("beta", False, "stopped")]


def test_overview_merges_manifest_status_and_call_accounting():
    host, _ = make_host()
    host.gateway.ledger.record("alpha", CallOutcome.OK, duration_s=0.5)
    host.gateway.ledger.record("alpha", CallOutcome.TOOL_ERROR, duration_s=0.25)
    alpha, beta = host.overview()  # nothing started yet: first use starts them
    assert alpha.state is ExtensionState.STOPPED and alpha.tools == ()
    assert alpha.usage.calls == 2 and alpha.usage.tool_errors == 1 and alpha.usage.busy_s == 0.75
    assert beta.usage.calls == 0 and beta.builtin is False
    body = alpha.as_dict()
    assert body["state"] == "stopped" and body["version"] == "1.2.0" and body["usage"]["calls"] == 2
    assert [p.id for p in host.problems()] == ["broken"]


def test_turning_off_stops_and_turning_on_starts_again():
    host, sup = make_host()

    async def run():
        await host.ensure_started()
        assert [e.id for e in host.running()] == ["alpha", "beta"]
        off = await host.set_enabled("alpha", False)
        assert off.enabled is False and off.state is ExtensionState.STOPPED
        assert [e.id for e in host.running()] == ["beta"]  # its tools leave the agent at once
        assert host.disabled() == ["alpha"]
        on = await host.set_enabled("alpha", True)
        assert on.enabled and on.state is ExtensionState.RUNNING

    asyncio.run(run())
    assert sup.log == [("start", "alpha"), ("start", "beta"), ("stop", "alpha"), ("start", "alpha")]


def test_turning_on_before_first_use_starts_nothing_yet():
    host, sup = make_host(disabled=["alpha"])

    async def run():
        await host.set_enabled("alpha", True)
        assert sup.log == []  # extensions still start on first use (idle RAM)
        await host.ensure_started()

    asyncio.run(run())
    assert sorted(sup.log) == [("start", "alpha"), ("start", "beta")]


def test_turning_off_a_never_started_extension_only_remembers_it():
    host, sup = make_host()
    asyncio.run(host.set_enabled("beta", False))
    assert sup.log == [] and host.disabled() == ["beta"]


def test_restart_starts_or_restarts_and_refuses_disabled_or_unknown():
    host, sup = make_host(disabled=["beta"])

    async def run():
        await host.restart("alpha")  # never started: a plain start
        await host.restart("alpha")
        with pytest.raises(ExtensionDisabled):
            await host.restart("beta")
        with pytest.raises(UnknownExtension):
            await host.restart("gamma")

    asyncio.run(run())
    assert sup.log == [("start", "alpha"), ("restart", "alpha")]


def test_logs_are_the_stderr_tail_or_empty_before_start():
    host, _ = make_host()
    assert host.logs("alpha") == ()
    asyncio.run(host.restart("alpha"))
    assert host.logs("alpha") == ("line 1", "line 2")
    with pytest.raises(UnknownExtension):
        host.logs("gamma")


def test_disabled_keeps_unknown_ids():
    host, _ = make_host(disabled=["removed-one", "beta"])
    assert host.disabled() == ["beta", "removed-one"]


# --- API ------------------------------------------------------------------------------------------------------

class FakePlatform:
    def __init__(self, root: Path) -> None:
        self.root = root

    def config_file(self) -> Path:
        return self.root / "config.toml"


@pytest.fixture
def api(client, monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DESKTOP", True)
    monkeypatch.setattr(desktop, "_local_token", "tok")
    platform = FakePlatform(tmp_path)
    client.app.dependency_overrides[settings_router.get_platform] = lambda: platform
    host, sup = make_host()
    client.app.state.extensions = host
    yield TestClient(client.app, base_url=LOCAL), host, sup, platform
    client.app.state.extensions = None
    client.app.dependency_overrides.pop(settings_router.get_platform, None)


def test_api_is_desktop_only(client):
    assert client.get("/api/v1/extensions").status_code == 404


def test_api_needs_the_local_token(api):
    http, *_ = api
    assert http.get("/api/v1/extensions").status_code == 401


def test_api_lists_extensions_and_problems_without_full_paths(api):
    http, *_ = api
    body = http.get("/api/v1/extensions", headers=AUTH).json()
    assert body["available"] is True
    assert [e["id"] for e in body["extensions"]] == ["alpha", "beta"]
    assert body["problems"] == [{"id": "broken", "folder": "broken", "reason": "bad manifest"}]


def test_api_says_when_extensions_are_off(api, client):
    http, *_ = api
    client.app.state.extensions = None
    body = http.get("/api/v1/extensions", headers=AUTH).json()
    assert body["available"] is False and "EXTENSIONS_ENABLED" in body["reason"]
    assert http.post("/api/v1/extensions/alpha/restart", headers=AUTH).status_code == 409


def test_api_toggle_is_saved_and_applied(api):
    http, host, sup, platform = api
    r = http.put("/api/v1/extensions/alpha/enabled", headers=AUTH, json={"enabled": False})
    assert r.status_code == 200 and r.json()["enabled"] is False
    assert settings_store.app_setting(platform.config_file(), "disabled_extensions") == ["alpha"]
    r = http.put("/api/v1/extensions/alpha/enabled", headers=AUTH, json={"enabled": True})
    assert r.json()["enabled"] is True
    assert settings_store.app_setting(platform.config_file(), "disabled_extensions") == []
    assert http.put("/api/v1/extensions/gamma/enabled", headers=AUTH, json={"enabled": False}).status_code == 404
    assert http.put("/api/v1/extensions/alpha/enabled", headers=AUTH, json={"enabled": 1, "x": 2}).status_code == 422


def test_api_restart_and_logs(api):
    http, host, sup, _ = api
    assert http.post("/api/v1/extensions/alpha/restart", headers=AUTH).json()["state"] == "running"
    assert http.get("/api/v1/extensions/alpha/logs", headers=AUTH).json() == {"lines": ["line 1", "line 2"]}
    assert http.get("/api/v1/extensions/gamma/logs", headers=AUTH).status_code == 404
    http.put("/api/v1/extensions/beta/enabled", headers=AUTH, json={"enabled": False})
    r = http.post("/api/v1/extensions/beta/restart", headers=AUTH)
    assert r.status_code == 409 and "Turn the extension on" in r.json()["detail"]
