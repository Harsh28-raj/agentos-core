"""Extension permissions and secrets (SPEC-P3.1)."""
from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core import config, desktop
from app.extensions.host import ExtensionHost
from app.extensions.loader import DiscoveryResult, LoadedExtension
from app.extensions.manifest import ExtensionManifest, Permission
from app.extensions.permissions import (
    PERMISSION_INFO,
    KeychainSecrets,
    KeychainUnavailable,
    PermissionDenied,
    UndeclaredSecret,
    describe,
    require,
    secret_key,
)
from app.extensions.supervisor import ExtensionState, ExtensionStatus
from app.platform import Unsupported

LOCAL = "http://127.0.0.1:10000"
AUTH = {"Authorization": "Bearer tok"}


def make_ext(ext_id="notes", *, permissions=(), secrets=(), executable=False) -> LoadedExtension:
    server = {"type": "executable", "path": "bin/server.exe"} if executable else {"type": "python", "module": "server"}
    manifest = ExtensionManifest.model_validate({
        "manifest_version": 1, "id": ext_id, "name": "Notes", "version": "1.0.0", "publisher": "Test",
        "core": {"min": "0.1.0"}, "server": server, "permissions": list(permissions),
        "secrets": [{"name": n, "description": f"{n} for the API"} for n in secrets]})
    return LoadedExtension(manifest, Path("ext") / ext_id, False)


class FakeKeychain:
    def __init__(self, down=False):
        self.store: dict[str, str] = {}
        self.down = down

    def get_secret(self, name):
        return Unsupported("keychain", "test") if self.down else self.store.get(name)

    def set_secret(self, name, value):
        if self.down:
            return Unsupported("keychain", "test")
        self.store[name] = value
        return None

    def delete_secret(self, name):
        if self.down:
            return Unsupported("keychain", "test")
        self.store.pop(name, None)
        return None


# --- permissions ----------------------------------------------------------------------------------------------------

def test_every_permission_has_plain_language_info():
    assert set(PERMISSION_INFO) == set(Permission)
    assert all(info.label and info.description.endswith(".") for info in PERMISSION_INFO.values())


def test_describe_lists_full_trust_first():
    shown = describe(make_ext(permissions=["network", "shell"]).manifest)
    assert [p["id"] for p in shown] == ["full_trust", "network", "shell"]
    assert shown[0]["risk"] == "high"
    assert [p["id"] for p in describe(make_ext(executable=True).manifest)] == ["full_trust"]
    assert describe(make_ext().manifest) == []


def test_core_mediated_apis_refuse_undeclared_permissions():
    ext = make_ext(permissions=["shell", "notifications"])
    require(ext, Permission.NOTIFICATIONS)
    with pytest.raises(PermissionDenied, match="gmail"):
        require(ext, Permission.GMAIL)  # full trust does not imply a declaration


# --- secrets --------------------------------------------------------------------------------------------------------

def test_only_declared_secrets_are_read_from_the_extension_namespace():
    keychain = FakeKeychain()
    keychain.store.update({secret_key("notes", "API_TOKEN"): "t-1", secret_key("other", "API_TOKEN"): "theirs",
                           secret_key("notes", "UNDECLARED"): "x", "GROQ_API_KEY": "core-key"})
    secrets = KeychainSecrets(keychain)
    assert secrets(make_ext(secrets=["API_TOKEN", "REGION"])) == {"API_TOKEN": "t-1"}
    assert secret_key("notes", "API_TOKEN") == "ext.notes.API_TOKEN"


def test_set_and_delete_accept_only_declared_names_and_sane_values():
    keychain = FakeKeychain()
    secrets, ext = KeychainSecrets(keychain), make_ext(secrets=["API_TOKEN"])
    secrets.set(ext, "API_TOKEN", "abc")
    assert keychain.store == {"ext.notes.API_TOKEN": "abc"} and secrets.is_set(ext, "API_TOKEN")
    with pytest.raises(UndeclaredSecret):
        secrets.set(ext, "OTHER", "abc")
    with pytest.raises(ValueError):
        secrets.set(ext, "API_TOKEN", "")
    secrets.delete(ext, "API_TOKEN")
    assert keychain.store == {} and not secrets.is_set(ext, "API_TOKEN")


def test_a_broken_keychain_means_missing_secrets_not_a_crash():
    secrets, ext = KeychainSecrets(FakeKeychain(down=True)), make_ext(secrets=["API_TOKEN"])
    assert secrets(ext) == {}
    with pytest.raises(KeychainUnavailable):
        secrets.set(ext, "API_TOKEN", "abc")


# --- host -----------------------------------------------------------------------------------------------------------

class FakeSupervisor:
    def __init__(self):
        self.states: dict[str, ExtensionState] = {}
        self.restarts: list[str] = []

    def status(self, ext_id):
        state = self.states.get(ext_id)
        return ExtensionStatus(ext_id, state, None, (), (), 0, ()) if state else None

    def statuses(self):
        return {i: self.status(i) for i in self.states}

    async def restart(self, ext_id):
        self.restarts.append(ext_id)

    def tools(self):
        return {}


def make_host(ext, keychain=None):
    sup = FakeSupervisor()
    return ExtensionHost(DiscoveryResult((ext,), ()), sup, secrets=KeychainSecrets(keychain or FakeKeychain())), sup


def test_setting_a_secret_restarts_a_running_extension_only():
    ext = make_ext(secrets=["API_TOKEN"], permissions=["network"])
    host, sup = make_host(ext)
    view = asyncio.run(host.set_secret("notes", "API_TOKEN", "abc"))
    assert sup.restarts == []  # never started: it reads the secret when it starts
    assert view.secrets == ({"name": "API_TOKEN", "description": "API_TOKEN for the API", "set": True},)
    assert [p["id"] for p in view.permissions] == ["network"] and view.full_trust is False
    sup.states["notes"] = ExtensionState.RUNNING
    asyncio.run(host.delete_secret("notes", "API_TOKEN"))
    assert sup.restarts == ["notes"]
    assert "abc" not in str(host.view("notes").as_dict())


# --- API ------------------------------------------------------------------------------------------------------------

@pytest.fixture
def api(client, monkeypatch):
    monkeypatch.setattr(config, "DESKTOP", True)
    monkeypatch.setattr(desktop, "_local_token", "tok")
    keychain = FakeKeychain()
    host, sup = make_host(make_ext(secrets=["API_TOKEN"], permissions=["shell"]), keychain)
    client.app.state.extensions = host
    yield TestClient(client.app, base_url=LOCAL), keychain
    client.app.state.extensions = None


def test_api_sets_and_deletes_declared_secrets_without_echoing_them(api):
    http, keychain = api
    url = "/api/v1/extensions/notes/secrets/API_TOKEN"
    r = http.put(url, headers=AUTH, json={"value": "s3cret-value"})
    assert r.status_code == 200 and "s3cret-value" not in r.text
    assert r.json()["secrets"][0]["set"] is True and r.json()["full_trust"] is True
    assert keychain.store == {"ext.notes.API_TOKEN": "s3cret-value"}
    listed = http.get("/api/v1/extensions", headers=AUTH)
    assert "s3cret-value" not in listed.text and listed.json()["extensions"][0]["permissions"][0]["id"] == "full_trust"
    assert http.delete(url, headers=AUTH).json()["secrets"][0]["set"] is False


def test_api_secret_errors(api):
    http, keychain = api
    assert http.put("/api/v1/extensions/notes/secrets/OTHER", headers=AUTH, json={"value": "x"}).status_code == 400
    assert http.put("/api/v1/extensions/nope/secrets/API_TOKEN", headers=AUTH, json={"value": "x"}).status_code == 404
    assert http.put("/api/v1/extensions/notes/secrets/API_TOKEN", headers=AUTH, json={"value": ""}).status_code == 422
    keychain.down = True
    assert http.put("/api/v1/extensions/notes/secrets/API_TOKEN", headers=AUTH, json={"value": "x"}).status_code == 503
