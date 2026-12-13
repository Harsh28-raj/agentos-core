"""SPEC-P1.6: desktop settings (config.toml + keychain) - the store and the /api/v1/settings API."""
from __future__ import annotations

import tomllib

import pytest
from fastapi.testclient import TestClient

from app.core import config, desktop, settings_store
from app.platform import Unsupported
from app.routers import settings as settings_router

LOCAL = "http://127.0.0.1:10000"
AUTH = {"Authorization": "Bearer tok"}


class FakePlatform:
    """Keychain in a dict, config.toml in tmp_path."""

    name = "fake"

    def __init__(self, root, keychain_works=True):
        self.root, self.secrets, self.works = root, {}, keychain_works

    def config_file(self):
        return self.root / "config.toml"

    def data_dir(self):
        return self.root / "data"

    def get_secret(self, name):
        return self.secrets.get(name) if self.works else Unsupported("keychain", "fake")

    def set_secret(self, name, value):
        if not self.works:
            return Unsupported("keychain", "fake")
        self.secrets[name] = value
        return None

    def delete_secret(self, name):
        if not self.works:
            return Unsupported("keychain", "fake")
        self.secrets.pop(name, None)
        return None


# ------------------------------------------------------------------ store

def test_unset_file_has_no_values_and_app_defaults(tmp_path):
    path = tmp_path / "config.toml"
    assert settings_store.values(path) == {}
    eff = settings_store.effective(path, {"GROQ_MODEL": "m", "DEFAULT_TIMEZONE": "UTC"})
    assert eff["groq_model"] == "m" and eff["search_folders"] == []
    assert not settings_store.first_run_complete(path)


def test_update_round_trips_types_and_keeps_unknown_keys(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text('log_level = "DEBUG"\n\n[other]\nx = 1\n', encoding="utf-8")
    restart = settings_store.update(path, {
        "groq_model": "  qwen/x  ", "usage_budget_weekly_usd": 5, "scheduler_enabled": False,
        "default_timezone": "Asia/Kolkata", "search_folders": [str(tmp_path), str(tmp_path)],
    })
    assert restart is True
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    assert data["log_level"] == "DEBUG" and data["other"] == {"x": 1}
    assert data["groq_model"] == "qwen/x" and data["usage_budget_weekly_usd"] == 5.0
    assert data["scheduler_enabled"] is False and data["default_timezone"] == "Asia/Kolkata"
    assert data["app"]["search_folders"] == [str(tmp_path.resolve())]  # deduplicated, in the app table
    assert "search_folders" not in data


def test_app_only_changes_need_no_restart_and_none_resets(tmp_path):
    path = tmp_path / "config.toml"
    assert settings_store.update(path, {"search_folders": [str(tmp_path)]}) is False
    settings_store.update(path, {"groq_model": "a"})
    settings_store.update(path, {"groq_model": None, "search_folders": None})
    assert settings_store.values(path) == {}


@pytest.mark.parametrize(("key", "value"), [
    ("groq_model", ""), ("groq_model", 3), ("default_timezone", "Mars/Olympus"),
    ("usage_budget_weekly_usd", -1), ("usage_budget_weekly_usd", True), ("scheduler_enabled", "yes"),
    ("search_folders", ["relative/path"]), ("search_folders", "C:/not-a-list"), ("nope", 1),
])
def test_bad_values_are_rejected_and_nothing_is_written(tmp_path, key, value):
    path = tmp_path / "config.toml"
    with pytest.raises(settings_store.SettingError) as error:
        settings_store.update(path, {key: value})
    assert error.value.key == key
    assert not path.exists()


def test_google_client_id_is_checked_and_read_as_an_environment_setting(tmp_path):
    path = tmp_path / "c.toml"
    path.write_text("[app]\nfirst_run_complete = true\n", encoding="utf-8")
    assert settings_store.update(path, {"google_client_id": " 123-abc.apps.googleusercontent.com "}) is True
    assert desktop.toml_defaults(path)[0]["GOOGLE_CLIENT_ID"] == "123-abc.apps.googleusercontent.com"
    for bad in ("nope", "x.apps.googleusercontent.com.evil.com", "a b.apps.googleusercontent.com"):
        with pytest.raises(settings_store.SettingError, match="google_client_id|client id"):
            settings_store.update(path, {"google_client_id": bad})


def test_missing_folder_is_rejected(tmp_path):
    with pytest.raises(settings_store.SettingError, match="not an existing folder"):
        settings_store.update(tmp_path / "c.toml", {"search_folders": [str(tmp_path / "missing")]})


def test_first_run_flag(tmp_path):
    path = tmp_path / "config.toml"
    settings_store.mark_first_run_complete(path)
    assert settings_store.first_run_complete(path)


def test_the_app_table_is_not_read_as_environment(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text('groq_model = "m"\n\n[app]\nsearch_folders = ["C:/x"]\n', encoding="utf-8")
    values, ignored = desktop.toml_defaults(path)
    assert values == {"GROQ_MODEL": "m"} and ignored == []


def test_writer_refuses_secrets_escapes_strings_and_leaves_no_temp_file(tmp_path):
    with pytest.raises(settings_store.SettingError, match="keychain"):
        settings_store.toml_dumps({"groq_api_key": "x"})
    path = tmp_path / "config.toml"
    tricky = 'quote " backslash \\ unicode é'
    settings_store.update(path, {"groq_model": tricky})
    assert tomllib.loads(path.read_text(encoding="utf-8"))["groq_model"] == tricky
    assert [p.name for p in tmp_path.iterdir()] == ["config.toml"]


# ------------------------------------------------------------------ API

@pytest.fixture
def platform(tmp_path):
    return FakePlatform(tmp_path)


@pytest.fixture
def api(client, monkeypatch, platform):
    monkeypatch.setattr(config, "DESKTOP", True)
    monkeypatch.setattr(desktop, "_local_token", "tok")
    client.app.dependency_overrides[settings_router.get_platform] = lambda: platform
    yield TestClient(client.app, base_url=LOCAL)
    client.app.dependency_overrides.pop(settings_router.get_platform, None)


def test_not_available_in_server_mode(client):
    assert client.get("/api/v1/settings").status_code == 404


def test_needs_the_local_token(api):
    assert api.get("/api/v1/settings").status_code == 401


def test_read_and_update(api, tmp_path):
    view = api.get("/api/v1/settings", headers=AUTH).json()
    assert view["values"] == {} and view["first_run_complete"] is False
    assert view["keys"] == {"groq": "not_set", "tavily": "not_set", "openai": "not_set", "anthropic": "not_set",
                            "google": "not_set"}
    assert view["effective"]["groq_model"] == config.GROQ_MODEL

    patched = api.patch("/api/v1/settings", headers=AUTH, json={"values": {"search_folders": [str(tmp_path)]}})
    assert patched.status_code == 200
    assert patched.json()["restart_required"] is False
    assert patched.json()["effective"]["search_folders"] == [str(tmp_path.resolve())]
    restart = api.patch("/api/v1/settings", headers=AUTH, json={"values": {"groq_model": "x"}})
    assert restart.json()["restart_required"] is True


def test_changing_search_folders_indexes_them_now(api, client, tmp_path):
    class Content:
        calls = 0

        def index_soon(self):
            Content.calls += 1

    old = getattr(client.app.state, "content_search", None)
    client.app.state.content_search = Content()
    try:
        api.patch("/api/v1/settings", headers=AUTH, json={"values": {"groq_model": "x"}})
        assert Content.calls == 0
        api.patch("/api/v1/settings", headers=AUTH, json={"values": {"search_folders": [str(tmp_path)]}})
        assert Content.calls == 1
        bad = api.patch("/api/v1/settings", headers=AUTH, json={"values": {"search_folders": ["relative"]}})
        assert bad.status_code == 422 and Content.calls == 1  # nothing saved, nothing indexed
    finally:
        client.app.state.content_search = old


def test_index_soon_runs_once_for_changes_made_while_it_waits():
    import asyncio

    from app.core.content_search import ContentSearch

    async def run():
        runs = []

        class Counting(ContentSearch):
            async def _index(self):
                runs.append(1)
                await asyncio.sleep(0)

        content = Counting(index=None, indexer=None, embedder=None, platform=None)
        async with content._lock:  # a scheduled run is in progress
            content.index_soon()
            content.index_soon()  # a second change while the first waits: folded into it
            await asyncio.sleep(0)
            assert runs == []
        await content._soon
        assert runs == [1]
        content.index_soon()  # a later change runs again
        await content._soon
        assert runs == [1, 1]
        await content.stop()

    asyncio.run(run())


def test_validation_errors_name_the_field(api):
    response = api.patch("/api/v1/settings", headers=AUTH, json={"values": {"default_timezone": "Nowhere/X"}})
    assert response.status_code == 422 and response.json()["detail"].startswith("default_timezone:")
    assert api.patch("/api/v1/settings", headers=AUTH, json={"values": {}, "extra": 1}).status_code == 422


def test_keys_are_stored_in_the_keychain_and_never_returned(api, platform):
    secret = "gsk_" + "s3cr3t" * 5
    response = api.put("/api/v1/settings/keys/groq", headers=AUTH, json={"value": f"  {secret}  "})
    assert response.status_code == 200
    assert response.json() == {"provider": "groq", "status": "set", "restart_required": True}
    assert platform.secrets["groq_api_key"] == secret
    assert secret not in response.text
    assert secret not in api.get("/api/v1/settings", headers=AUTH).text
    config_file = platform.root / "config.toml"
    assert not config_file.exists() or secret not in config_file.read_text(encoding="utf-8")

    deleted = api.delete("/api/v1/settings/keys/groq", headers=AUTH)
    assert deleted.json()["status"] == "not_set" and "groq_api_key" not in platform.secrets


def test_unknown_provider_and_empty_key(api):
    assert api.put("/api/v1/settings/keys/nope", headers=AUTH, json={"value": "x"}).status_code == 404
    assert api.put("/api/v1/settings/keys/groq", headers=AUTH, json={"value": ""}).status_code == 422
    assert api.put("/api/v1/settings/keys/groq", headers=AUTH, json={"value": "   "}).status_code == 422


def test_no_keychain_is_a_503(api, platform):
    platform.works = False
    assert api.put("/api/v1/settings/keys/groq", headers=AUTH, json={"value": "k"}).status_code == 503
    assert api.get("/api/v1/settings", headers=AUTH).json()["keys"]["groq"] == "unavailable"


def test_first_run(api):
    assert api.post("/api/v1/settings/first-run", headers=AUTH).json()["first_run_complete"] is True
    assert api.get("/api/v1/settings", headers=AUTH).json()["first_run_complete"] is True
