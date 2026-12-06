"""Install / update / uninstall from the registry (SPEC-P3.3): verification, approvals, rollback, isolation, API."""
from __future__ import annotations

import asyncio
import json
import shutil
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core import config, desktop, settings_store
from app.extensions.core_runtime import CONTEXT_ENV, CoreRuntime
from app.extensions.envs import EnvError
from app.extensions.host import ExtensionHost
from app.extensions.host_api import HOST_TOKEN_ENV, HostAccess, HostTokens
from app.extensions.installer import Approval, ExtensionInstaller, InstallerDeps, InstallError, InstallErrorKind
from app.extensions.loader import ExtensionRoot, ManifestCache, discover
from app.extensions.manifest import Permission
from app.extensions.registry import RegistryClient, RegistryError
from app.extensions.runner import CoreLaunch
from app.extensions.signing import ReleaseStatement, TrustedKeys, generate_keypair, sha256_file, sign_statement
from app.extensions.supervisor import Supervisor, SupervisorOptions
from app.routers import extensions as extensions_router
from app.routers import settings as settings_router

PRIVATE_PEM, PUBLIC_B64 = generate_keypair()
OTHER_PEM, _ = generate_keypair()
KEYS = TrustedKeys({"agentos": [PUBLIC_B64]})
LOCAL = "http://127.0.0.1:10000"
AUTH = {"Authorization": "Bearer tok"}


# --- a tiny registry --------------------------------------------------------------------------------------------

def manifest(ext_id: str = "notes", version: str = "1.0.0", permissions=("files.read",), **over) -> dict:
    base = {"manifest_version": 1, "id": ext_id, "name": ext_id.title(), "version": version, "publisher": "agentos",
            "core": {"min": "0.1.0"}, "permissions": list(permissions),
            "server": {"type": "python", "module": "notes_server"}}
    return base | over


def build_zip(path: Path, man: dict) -> Path:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", json.dumps(man))
        zf.writestr("server/requirements.txt", "")
        zf.writestr("server/notes_server.py", "print('hi')\n")
    return path


class Registry:
    """Serves index.json and release zips like the GitHub registry would."""

    def __init__(self, tmp: Path) -> None:
        self.tmp, self.entries, self.files = tmp, {}, {}

    def publish(self, man: dict, *, key: bytes = PRIVATE_PEM, signed: dict | None = None, **entry_over) -> dict:
        """Builds the zip for `man` and signs `signed` (defaults to the manifest's own id/version/publisher)."""
        name = f"{man['id']}-{man['version']}.zip"
        zip_path = build_zip(self.tmp / name, man)
        facts = {"id": man["id"], "version": man["version"], "publisher": man["publisher"]} | (signed or {})
        statement = ReleaseStatement(facts["id"], facts["version"], facts["publisher"], sha256_file(zip_path))
        url = f"https://reg.test/{name}"
        self.files[url] = zip_path
        entry = {**facts, "name": man["name"], "url": url, "sha256": statement.sha256,
                 "signature": sign_statement(statement, key), "permissions": man.get("permissions", [])} | entry_over
        self.entries[entry["id"]] = entry
        return entry

    async def get(self, url, *, max_bytes):
        return json.dumps({"format": 1, "extensions": list(self.entries.values())}).encode()

    async def download(self, url, dest, *, max_bytes):
        if url not in self.files:
            raise RegistryError("https://reg.test answered HTTP 404")
        shutil.copyfile(self.files[url], dest)


class FakeEnvs:
    def __init__(self) -> None:
        self.built: list[Path] = []
        self.fail = False

    async def ensure(self, ext):
        if self.fail:
            raise EnvError("uv pip install failed (exit 1): no matching distribution")
        self.built.append(ext.folder)
        return ext.folder / ".venv" / "python.exe"


class FakeHost:
    """HostControl over real discovery of a built-in folder + the user folder."""

    def __init__(self, builtin: Path, root: Path) -> None:
        self.roots = [ExtensionRoot(builtin, builtin=True), ExtensionRoot(root)]
        self.log: list[tuple[str, str]] = []
        self.discovery = self._discover()

    def _discover(self):
        return discover(self.roots, core_version=None, cache=ManifestCache())

    def installed(self, extension_id):
        return self.discovery.get(extension_id)

    async def reload(self):
        self.discovery = self._discover()

    async def unload(self, extension_id):
        self.log.append(("unload", extension_id))

    async def load(self, extension_id):
        self.log.append(("load", extension_id))


class FakeSecrets:
    def __init__(self) -> None:
        self.deleted: list[tuple[str, str]] = []

    def delete(self, ext, name):
        self.deleted.append((ext.id, name))


@pytest.fixture
def env(tmp_path):
    builtin, root, releases = tmp_path / "builtin", tmp_path / "user", tmp_path / "releases"
    for folder in (builtin, root, releases):
        folder.mkdir()
    (builtin / "search").mkdir()
    (builtin / "search" / "manifest.json").write_text(json.dumps(manifest("search")), encoding="utf-8")
    build_zip(releases / "unused.zip", manifest("search"))
    with zipfile.ZipFile(releases / "unused.zip") as zf:
        zf.extractall(builtin / "search")
    registry, envs, host, secrets = Registry(releases), FakeEnvs(), FakeHost(builtin, root), FakeSecrets()
    deps = InstallerDeps(registry=RegistryClient("https://reg.test/index.json", registry), keys=KEYS, root=root,
                         envs=envs, secrets=secrets)
    return ExtensionInstaller(deps, host), registry, envs, host, secrets, root


def approve(version="1.0.0", *permissions: str, full_trust=False) -> Approval:
    return Approval(version, frozenset(Permission(p) for p in (permissions or ("files.read",))), full_trust)


def leftovers(root: Path) -> list[str]:
    return sorted(p.name for p in root.iterdir())


def run(coro):
    return asyncio.run(coro)


def expect(kind: InstallErrorKind, coro) -> InstallError:
    with pytest.raises(InstallError) as info:
        run(coro)
    assert info.value.kind is kind, str(info.value)
    return info.value


# --- install ----------------------------------------------------------------------------------------------------

def test_a_signed_release_installs_gets_its_env_and_starts(env):
    installer, registry, envs, host, _, root = env
    registry.publish(manifest())
    run(installer.install("notes", approve()))
    assert leftovers(root) == ["notes"]  # no staging folder or zip left
    assert json.loads((root / "notes" / "manifest.json").read_text())["version"] == "1.0.0"
    assert envs.built == [root / "notes"]
    assert host.log == [("load", "notes")] and host.installed("notes").builtin is False


def test_the_manifest_may_ask_for_less_than_approved(env):
    installer, registry, *_ = env
    registry.publish(manifest(permissions=()))
    run(installer.install("notes", approve("1.0.0", "files.read", "network")))


@pytest.mark.parametrize("case", ["other_key", "unknown_publisher", "wrong_hash", "tampered_version"])
def test_nothing_installs_without_a_valid_signature_and_checksum(env, case):
    installer, registry, envs, host, _, root = env
    if case == "other_key":
        registry.publish(manifest(), key=OTHER_PEM)
    elif case == "unknown_publisher":
        registry.publish(manifest(publisher="someone"))
    elif case == "wrong_hash":
        registry.publish(manifest())
        build_zip(registry.files["https://reg.test/notes-1.0.0.zip"], manifest(permissions=("shell",)))
    else:  # the zip says 1.0.1 but the signature covers 1.0.0
        registry.publish(manifest(version="1.0.1"), signed={"version": "1.0.0"})
    error = expect(InstallErrorKind.VERIFICATION, installer.install("notes", approve()))
    assert "could not be verified" in str(error) or "does not match the signed release" in str(error)
    assert leftovers(root) == [] and envs.built == [] and host.log == []


def test_a_release_asking_for_an_unapproved_permission_is_refused(env):
    installer, registry, envs, _, _, root = env
    registry.publish(manifest(permissions=("files.read", "network")), permissions=["files.read"])
    error = expect(InstallErrorKind.UNAPPROVED, installer.install("notes", approve()))
    assert "network" in str(error) and leftovers(root) == [] and envs.built == []


def test_full_trust_must_be_approved_explicitly(env):
    installer, registry, *_ = env
    registry.publish(manifest(permissions=("shell",)))
    expect(InstallErrorKind.UNAPPROVED, installer.install("notes", approve("1.0.0", "shell")))
    run(installer.install("notes", approve("1.0.0", "shell", full_trust=True)))


def test_the_core_runtime_is_refused_for_installed_extensions(env):
    installer, registry, _, _, _, root = env
    man = manifest(server={"type": "python", "module": "notes_server", "runtime": "core"})
    registry.publish(man)
    error = expect(InstallErrorKind.VERIFICATION, installer.install("notes", approve()))
    assert "reserved for built-in" in str(error) and leftovers(root) == []


def test_the_registry_must_still_offer_the_approved_version(env):
    installer, registry, *_ = env
    registry.publish(manifest(version="1.1.0"))
    error = expect(InstallErrorKind.CONFLICT, installer.install("notes", approve("1.0.0")))
    assert "review it again" in str(error)
    expect(InstallErrorKind.NOT_FOUND, installer.install("missing", approve()))


def test_installed_and_builtin_ids_are_conflicts(env):
    installer, registry, *_ = env
    registry.publish(manifest())
    registry.publish(manifest("search"))
    run(installer.install("notes", approve()))
    expect(InstallErrorKind.CONFLICT, installer.install("notes", approve()))
    expect(InstallErrorKind.CONFLICT, installer.install("search", approve()))


def test_a_failed_env_build_leaves_nothing_behind(env):
    installer, registry, envs, host, _, root = env
    registry.publish(manifest())
    envs.fail = True
    error = expect(InstallErrorKind.ENVIRONMENT, installer.install("notes", approve()))
    assert "no matching distribution" in str(error)
    assert leftovers(root) == [] and host.log == []


def test_a_download_failure_is_reported_and_cleaned_up(env):
    installer, registry, _, _, _, root = env
    registry.publish(manifest())
    registry.files.clear()
    expect(InstallErrorKind.DOWNLOAD, installer.install("notes", approve()))
    assert leftovers(root) == []


# --- update -----------------------------------------------------------------------------------------------------

def test_update_swaps_in_the_newer_version(env):
    installer, registry, envs, host, _, root = env
    registry.publish(manifest())
    run(installer.install("notes", approve()))
    registry.publish(manifest(version="1.1.0"))
    run(installer.update("notes", approve("1.1.0")))
    assert host.installed("notes").manifest.version == "1.1.0"
    assert leftovers(root) == ["notes"]
    assert host.log == [("load", "notes"), ("unload", "notes"), ("load", "notes")]


def test_a_failed_update_restores_and_restarts_the_old_version(env):
    installer, registry, envs, host, _, root = env
    registry.publish(manifest())
    run(installer.install("notes", approve()))
    registry.publish(manifest(version="1.1.0"))
    envs.fail = True
    expect(InstallErrorKind.ENVIRONMENT, installer.update("notes", approve("1.1.0")))
    assert host.installed("notes").manifest.version == "1.0.0"
    assert leftovers(root) == ["notes"] and host.log[-1] == ("load", "notes")


def test_update_needs_a_newer_installed_user_extension(env):
    installer, registry, *_ = env
    registry.publish(manifest())
    expect(InstallErrorKind.NOT_FOUND, installer.update("notes", approve()))
    run(installer.install("notes", approve()))
    expect(InstallErrorKind.CONFLICT, installer.update("notes", approve()))
    registry.publish(manifest("search", version="9.0.0"))
    expect(InstallErrorKind.CONFLICT, installer.update("search", approve("9.0.0")))


def test_an_update_asking_for_more_keeps_the_old_version_running(env):
    installer, registry, _, host, _, root = env
    registry.publish(manifest())
    run(installer.install("notes", approve()))
    registry.publish(manifest(version="1.1.0", permissions=("files.read", "gmail")))
    expect(InstallErrorKind.UNAPPROVED, installer.update("notes", approve("1.1.0")))
    assert host.installed("notes").manifest.version == "1.0.0" and ("unload", "notes") not in host.log
    assert leftovers(root) == ["notes"]


# --- uninstall --------------------------------------------------------------------------------------------------

def test_uninstall_stops_and_deletes_the_folder_and_its_secrets(env):
    installer, registry, _, host, secrets, root = env
    registry.publish(manifest(secrets=[{"name": "API_KEY", "description": "key"}]))
    run(installer.install("notes", approve()))
    run(installer.uninstall("notes"))
    assert leftovers(root) == [] and host.installed("notes") is None
    assert ("unload", "notes") in host.log and secrets.deleted == [("notes", "API_KEY")]


def test_an_uninstall_that_cannot_move_the_folder_keeps_it_running(env, monkeypatch):
    installer, registry, _, host, secrets, root = env
    registry.publish(manifest())
    run(installer.install("notes", approve()))

    def locked(src, dst):
        raise PermissionError(13, "The process cannot access the file")

    monkeypatch.setattr("app.extensions.installer.os.replace", locked)
    error = expect(InstallErrorKind.FILESYSTEM, installer.uninstall("notes"))
    assert "could not change the extensions folder" in str(error)
    assert (root / "notes").exists() and host.log[-1] == ("load", "notes") and secrets.deleted == []


def test_builtins_and_unknown_ids_cannot_be_uninstalled(env):
    installer, *_ = env
    expect(InstallErrorKind.CONFLICT, installer.uninstall("search"))
    expect(InstallErrorKind.NOT_FOUND, installer.uninstall("notes"))


# --- isolation: what an installed extension's process receives ---------------------------------------------------

class CapturingRunner:
    launches: list = []

    def __init__(self, launch) -> None:
        CapturingRunner.launches.append(launch)
        self.exit_error = None
        self._exited = asyncio.Event()

    async def start(self):
        return ()

    async def call_tool(self, name, arguments, *, timeout_s=None):
        raise AssertionError("not used")

    async def wait_exited(self):
        await self._exited.wait()

    async def stop(self):
        self._exited.set()

    def stderr_tail(self):
        return ()


@pytest.mark.parametrize(("permissions", "gets_token"), [(("files.read",), False), (("notifications",), True)])
def test_installed_extensions_get_no_core_context_and_a_token_only_when_declared(env, permissions, gets_token):
    installer, registry, *_ , root = env
    registry.publish(manifest(permissions=permissions))
    run(installer.install("notes", approve("1.0.0", *permissions)))
    ext = discover([ExtensionRoot(root)], core_version=None, cache=ManifestCache()).get("notes")
    options = SupervisorOptions(core=CoreLaunch(CoreRuntime.current(), '{"user_id": "u"}'),
                                host=HostAccess(HostTokens(), lambda: LOCAL))
    CapturingRunner.launches = []

    async def start_and_stop():
        sup = Supervisor(FakeEnvs(), lambda _ext: {}, CapturingRunner, options)
        await sup.start(ext)
        await sup.stop_all()

    run(start_and_stop())
    launch_env = CapturingRunner.launches[0].env
    assert CONTEXT_ENV not in launch_env
    assert (HOST_TOKEN_ENV in launch_env) is gets_token


# --- host ---------------------------------------------------------------------------------------------------------

def test_the_host_reloads_after_an_install_and_starts_it(env, tmp_path):
    _, registry, _, fake, _, root = env

    class Sup:
        def __init__(self):
            self.started, self.stopped = [], []

        async def start(self, ext):
            self.started.append(ext.id)

        async def stop(self, ext_id):
            self.stopped.append(ext_id)

        def status(self, ext_id):
            return object() if ext_id in self.started else None

    sup = Sup()
    host = ExtensionHost(fake.discovery, sup, disabled=["off"],
                         rediscover=lambda: discover(fake.roots, core_version=None, cache=ManifestCache()))
    registry.publish(manifest())
    installer = ExtensionInstaller(InstallerDeps(RegistryClient("https://reg.test/i.json", registry), KEYS, root,
                                                 FakeEnvs()), host)
    run(installer.install("notes", approve()))
    assert host.installed("notes") is not None and sup.started == ["notes"]
    run(installer.uninstall("notes"))
    assert host.installed("notes") is None and sup.stopped == ["notes"]


# --- API ----------------------------------------------------------------------------------------------------------

class FakePlatform:
    def __init__(self, root: Path) -> None:
        self.root = root

    def config_file(self) -> Path:
        return self.root / "config.toml"


@pytest.fixture
def api(client, monkeypatch, env, tmp_path):
    installer, registry, envs, fake, secrets, root = env
    monkeypatch.setattr(config, "DESKTOP", True)
    monkeypatch.setattr(desktop, "_local_token", "tok")
    platform = FakePlatform(tmp_path)

    class Sup:
        async def start(self, ext): ...
        async def stop(self, ext_id): ...
        def status(self, ext_id): return None
        def statuses(self): return {}
        def tools(self): return {}

    host = ExtensionHost(fake.discovery, Sup(),
                         rediscover=lambda: discover(fake.roots, core_version=None, cache=ManifestCache()))
    installer._host = host  # the API's installer acts on the app's host
    client.app.dependency_overrides[settings_router.get_platform] = lambda: platform
    client.app.dependency_overrides[extensions_router.get_installer] = lambda: installer
    client.app.state.extensions = host
    yield TestClient(client.app, base_url=LOCAL), registry, platform, root
    client.app.state.extensions = None
    client.app.dependency_overrides.pop(settings_router.get_platform, None)
    client.app.dependency_overrides.pop(extensions_router.get_installer, None)


def test_api_needs_the_local_token(api):
    http, *_ = api
    assert http.get("/api/v1/extensions/registry").status_code == 401
    assert http.post("/api/v1/extensions/install", json={"id": "notes", "version": "1.0.0"}).status_code == 401
    assert http.delete("/api/v1/extensions/notes").status_code == 401


def test_api_lists_the_registry_with_described_permissions(api):
    http, registry, *_ = api
    registry.publish(manifest(permissions=("shell",)), full_trust=True)
    registry.publish(manifest("search", version="9.0.0"))
    body = http.get("/api/v1/extensions/registry", headers=AUTH).json()
    notes, search = body["entries"]
    assert body["available"] is True
    assert notes["full_trust"] and [p["id"] for p in notes["permissions"]] == ["full_trust", "shell"]
    assert notes["installed_version"] is None and notes["update_available"] is False
    assert search["builtin"] is True and search["update_available"] is False


def test_api_install_update_uninstall_round_trip(api):
    http, registry, platform, root = api
    registry.publish(manifest())
    body = {"id": "notes", "version": "1.0.0", "permissions": ["files.read"], "full_trust": False}
    created = http.post("/api/v1/extensions/install", json=body, headers=AUTH)
    assert created.status_code == 201 and created.json()["id"] == "notes" and created.json()["builtin"] is False
    assert http.post("/api/v1/extensions/install", json=body, headers=AUTH).status_code == 409
    registry.publish(manifest(version="1.2.0"))
    listed = http.get("/api/v1/extensions/registry?refresh=true", headers=AUTH).json()["entries"]
    assert listed[0]["installed_version"] == "1.0.0" and listed[0]["update_available"] is True
    updated = http.post("/api/v1/extensions/notes/update", json={"version": "1.2.0", "permissions": ["files.read"]},
                        headers=AUTH)
    assert updated.status_code == 200 and updated.json()["version"] == "1.2.0"
    settings_store.update(platform.config_file(), {"disabled_extensions": ["notes"]})
    http.app.state.extensions._disabled.add("notes")
    assert http.delete("/api/v1/extensions/notes", headers=AUTH).status_code == 204
    assert settings_store.app_setting(platform.config_file(), "disabled_extensions") == []
    assert http.delete("/api/v1/extensions/notes", headers=AUTH).status_code == 404
    assert not (root / "notes").exists()


def test_api_maps_install_errors_to_statuses(api):
    http, registry, *_ = api
    registry.publish(manifest(permissions=("network",)), key=OTHER_PEM)
    bad_sig = http.post("/api/v1/extensions/install", json={"id": "notes", "version": "1.0.0", "permissions": ["network"]},
                        headers=AUTH)
    assert bad_sig.status_code == 400 and "could not be verified" in bad_sig.json()["detail"]
    registry.publish(manifest(permissions=("network",)))
    unapproved = http.post("/api/v1/extensions/install", json={"id": "notes", "version": "1.0.0"}, headers=AUTH)
    assert unapproved.status_code == 409 and "did not approve" in unapproved.json()["detail"]
    assert http.post("/api/v1/extensions/install", json={"id": "nope", "version": "1.0.0"},
                     headers=AUTH).status_code == 404
    assert http.post("/api/v1/extensions/install", json={"id": "notes", "version": "1.0.0", "extra": 1},
                     headers=AUTH).status_code == 422
    assert http.post("/api/v1/extensions/install", json={"id": "notes", "version": "1.0.0", "permissions": ["root"]},
                     headers=AUTH).status_code == 422
    assert http.delete("/api/v1/extensions/search", headers=AUTH).status_code == 409


def test_api_reports_an_unreachable_registry_without_failing(api, monkeypatch):
    http, registry, *_ = api

    async def broken(url, *, max_bytes):
        raise RegistryError("could not reach https://reg.test/index.json (ConnectError)")

    monkeypatch.setattr(registry, "get", broken)
    body = http.get("/api/v1/extensions/registry?refresh=true", headers=AUTH).json()
    assert body["available"] is False and "ConnectError" in body["reason"] and body["entries"] == []
