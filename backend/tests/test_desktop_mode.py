"""Desktop mode (AGENTOS_MODE=desktop): config.toml, keychain secrets, local token, one local user, Host check."""
from pathlib import Path
from zoneinfo import ZoneInfo

import keyring
import pytest
from fastapi.testclient import TestClient
from test_platform import MemoryKeyring

from app import cli
from app.core import config, desktop
from app.platform.base import Platform
from conftest import route

LOCAL = "http://127.0.0.1:10000"


@pytest.fixture
def memory_keyring():
    previous = keyring.get_keyring()
    backend = MemoryKeyring()
    keyring.set_keyring(backend)
    yield backend
    keyring.set_keyring(previous)


class TmpPlatform(Platform):
    def __init__(self, home):
        self._home = home

    def home_dir(self):
        return self._home


# ------------------------------------------------------------ settings and secrets

def test_config_toml_supplies_defaults_but_never_secrets(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text('groq_model = "qwen/qwen3.8-27b"\ndaily_message_quota = 50\nlangsmith_tracing = false\n'
                    'groq_api_key = "gsk_plaintext"\n[nested]\nx = 1\n', encoding="utf-8")
    values, ignored = desktop.toml_defaults(path)
    assert values == {"GROQ_MODEL": "qwen/qwen3.8-27b", "DAILY_MESSAGE_QUOTA": "50", "LANGSMITH_TRACING": "false"}
    assert set(ignored) == {"GROQ_API_KEY", "NESTED"}
    assert desktop.toml_defaults(tmp_path / "missing.toml") == ({}, [])


def test_apply_prepares_storage_and_secrets(tmp_path, memory_keyring):
    platform = TmpPlatform(tmp_path / ".agentos")
    platform.config_file().parent.mkdir(parents=True)
    platform.config_file().write_text('groq_model = "from-toml"\ncors_origins = "tauri://localhost"\n', encoding="utf-8")
    platform.set_secret("groq_api_key", "gsk_from_keychain")
    env = {"CORS_ORIGINS": "http://env-wins"}

    desktop.apply(env, platform)
    assert env["DATABASE_URL"] == f"sqlite:///{(tmp_path / '.agentos' / 'data' / 'agentos.db').as_posix()}"
    assert Path(env["UPLOAD_DIR"]) == tmp_path / ".agentos" / "data" / "uploads"
    assert Path(env["EMBEDDING_CACHE_DIR"]) == tmp_path / ".agentos" / "data" / "models"  # not the cleaned temp dir
    assert env["GROQ_MODEL"] == "from-toml" and env["CORS_ORIGINS"] == "http://env-wins"  # environment wins
    assert env["GROQ_API_KEY"] == "gsk_from_keychain"
    assert env["JWT_SECRET_KEY"] and env["ENCRYPTION_KEY"]  # generated on first start ...
    stored = dict(memory_keyring.store)

    again = {}
    desktop.apply(again, platform)
    assert again["JWT_SECRET_KEY"] == env["JWT_SECRET_KEY"] and again["ENCRYPTION_KEY"] == env["ENCRYPTION_KEY"]
    assert memory_keyring.store == stored  # ... and reused, not regenerated


def test_apply_preserves_explicit_upload_directory(tmp_path, memory_keyring):
    env = {"UPLOAD_DIR": str(tmp_path / "custom")}
    desktop.apply(env, TmpPlatform(tmp_path / ".agentos"))
    assert env["UPLOAD_DIR"] == str(tmp_path / "custom")


def test_apply_uses_the_computers_timezone_unless_one_is_set(tmp_path, memory_keyring):
    platform = TmpPlatform(tmp_path / ".agentos")
    env = {}
    desktop.apply(env, platform, local_zone=lambda: "Asia/Kolkata")
    assert env["DEFAULT_TIMEZONE"] == "Asia/Kolkata"
    chosen = {"DEFAULT_TIMEZONE": "Europe/Berlin"}  # Settings / config.toml / environment win
    desktop.apply(chosen, platform, local_zone=lambda: "Asia/Kolkata")
    assert chosen["DEFAULT_TIMEZONE"] == "Europe/Berlin"
    unknown = {}
    desktop.apply(unknown, platform, local_zone=lambda: None)
    assert "DEFAULT_TIMEZONE" not in unknown  # config falls back to UTC


def test_local_timezone_is_a_valid_zone_or_none():
    zone = desktop.local_timezone()
    assert zone is None or ZoneInfo(zone)


def test_apply_refuses_to_start_without_a_keychain(tmp_path):
    from keyring.backends.fail import Keyring as NoKeyring
    previous = keyring.get_keyring()
    keyring.set_keyring(NoKeyring())
    try:
        with pytest.raises(desktop.DesktopSetupError, match="keychain"):
            desktop.apply({}, TmpPlatform(tmp_path / ".agentos"))
    finally:
        keyring.set_keyring(previous)


def test_local_token_is_created_once_and_kept(memory_keyring, monkeypatch, tmp_path):
    monkeypatch.setattr(desktop, "_local_token", None)
    platform = TmpPlatform(tmp_path)
    token = desktop.local_token(platform)
    assert len(token) >= 40 and memory_keyring.store[("agentos", "local_token")] == token
    monkeypatch.setattr(desktop, "_local_token", None)
    assert desktop.local_token(platform) == token


@pytest.mark.parametrize("host,ok", [
    ("127.0.0.1:10000", True), ("localhost:10000", True), ("LOCALHOST", True), ("[::1]:10000", True),
    ("evil.example:10000", False), ("127.0.0.1.evil.example", False), ("", False), ("192.168.1.5:10000", False),
])
def test_host_check(host, ok):
    assert desktop.host_allowed(host) is ok


# ------------------------------------------------------------ the API in desktop mode

@pytest.fixture
def desktop_api(client, monkeypatch):
    """The app (already started by `client`) switched to desktop mode with local token "tok"."""
    monkeypatch.setattr(config, "DESKTOP", True)
    monkeypatch.setattr(desktop, "_local_token", "tok")
    return TestClient(client.app, base_url=LOCAL)


def test_local_token_identifies_the_one_local_user(desktop_api):
    me = desktop_api.get("/api/v1/auth/me", headers={"Authorization": "Bearer tok"})
    assert me.status_code == 200 and me.json()["email"] == desktop.LOCAL_USER_EMAIL
    again = desktop_api.get("/api/v1/auth/me", headers={"Authorization": "Bearer tok"}).json()
    assert again["id"] == me.json()["id"]  # same user every time


def test_wrong_or_missing_token_is_rejected(desktop_api):
    assert desktop_api.get("/api/v1/auth/me", headers={"Authorization": "Bearer nope"}).status_code == 401
    assert desktop_api.get("/api/v1/auth/me").status_code == 401


def test_server_jwts_are_not_accepted_in_desktop_mode(client, make_user, monkeypatch):
    user = make_user()  # a real server-mode account and JWT
    monkeypatch.setattr(config, "DESKTOP", True)
    monkeypatch.setattr(desktop, "_local_token", "tok")
    local = TestClient(client.app, base_url=LOCAL)
    assert local.get("/api/v1/auth/me", headers=user["headers"]).status_code == 401


def test_host_check_is_in_addition_to_the_token(desktop_api, client):
    rebound = TestClient(client.app, base_url="http://evil.example:10000")
    # right token, wrong host: blocked (DNS rebinding)
    assert rebound.get("/api/v1/auth/me", headers={"Authorization": "Bearer tok"}).status_code == 403
    # right host, no token: still rejected
    assert desktop_api.get("/api/v1/chat/threads").status_code == 401


def test_accounts_are_disabled_in_desktop_mode(desktop_api):
    assert desktop_api.post("/api/v1/auth/register", json={"email": "a@b.co", "password": "password123"}).status_code == 403
    assert desktop_api.post("/api/v1/auth/login", json={"email": "a@b.co", "password": "password123"}).status_code == 403


def test_chat_works_and_is_scoped_to_the_local_user(desktop_api, llms):
    router_llm, worker_llm = llms
    router_llm.script += [route("research_agent"), route("FINISH")]
    worker_llm.script += ["Hello from desktop!"]
    headers = {"Authorization": "Bearer tok"}
    res = desktop_api.post("/api/v1/chat", json={"message": "hi", "thread_id": "d1"}, headers=headers)
    assert res.json()["reply"] == "Hello from desktop!"
    threads = desktop_api.get("/api/v1/chat/threads", headers=headers).json()
    assert [t["thread_id"] for t in threads["threads"]] == ["d1"]


def test_server_mode_is_unchanged(client):
    assert config.DESKTOP is False
    assert client.post("/api/v1/auth/register", json={"email": "s@b.co", "password": "password123"}).status_code == 201


# ------------------------------------------------------------ CLI

def test_cli_keys_set_list_delete(memory_keyring, monkeypatch, capsys):
    monkeypatch.setattr("getpass.getpass", lambda prompt: "gsk_secret_value")
    assert cli.main(["keys", "set", "groq"]) == 0
    assert memory_keyring.store[("agentos", "groq_api_key")] == "gsk_secret_value"
    assert cli.main(["keys", "list"]) == 0
    out = capsys.readouterr().out
    assert "groq" in out and "set" in out and "gsk_secret_value" not in out  # values never printed
    assert cli.main(["keys", "delete", "groq"]) == 0
    assert ("agentos", "groq_api_key") not in memory_keyring.store
    assert cli.main(["keys", "set", "nope"]) == 2


def test_cli_token_prints_the_local_token(memory_keyring, monkeypatch, capsys):
    monkeypatch.setattr(desktop, "_local_token", None)
    assert cli.main(["token"]) == 0
    assert capsys.readouterr().out.strip() == memory_keyring.store[("agentos", "local_token")]


MEMKEYRING = '''
from keyring.backend import KeyringBackend
_store = {}
class MemKeyring(KeyringBackend):
    priority = 1
    def get_password(self, s, u): return _store.get((s, u))
    def set_password(self, s, u, p): _store[(s, u)] = p
    def delete_password(self, s, u): _store.pop((s, u), None)
'''


def test_desktop_mode_never_reads_backend_env(tmp_path):
    """Regression: a server .env (e.g. a Postgres DATABASE_URL) must not steer a desktop daemon to that database.
    Runs in a fresh process: config is evaluated at import time. Only config is imported - no DB connection."""
    import os
    import subprocess
    import sys
    (tmp_path / "memkeyring.py").write_text(MEMKEYRING, encoding="utf-8")
    home = tmp_path / "home"
    home.mkdir()
    code = (
        "import dotenv\n"
        "calls = []\n"
        "dotenv.load_dotenv = lambda *a, **k: calls.append(1)\n"
        "import app.core.config as c\n"
        "assert c.DESKTOP, c.AGENTOS_MODE\n"
        "assert calls == [], 'backend/.env was loaded in desktop mode'\n"
        "assert c.DATABASE_URL.startswith('sqlite:///') and c.DATABASE_URL.endswith('/.agentos/data/agentos.db'), c.DATABASE_URL\n"
        "assert c.JWT_SECRET_KEY and c.ENCRYPTION_KEY\n"
        "print('ok')\n"
    )
    env = {k: v for k, v in os.environ.items()
           if k not in {"DATABASE_URL", "NEON_DATABASE_URL", "JWT_SECRET_KEY", "ENCRYPTION_KEY"}}
    env.update({"AGENTOS_MODE": "desktop", "HOME": str(home), "USERPROFILE": str(home),
                "PYTHONPATH": str(tmp_path), "PYTHON_KEYRING_BACKEND": "memkeyring.MemKeyring"})
    result = subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).resolve().parents[1], env=env,
                            capture_output=True, text=True, timeout=120)
    assert result.returncode == 0 and result.stdout.strip() == "ok", result.stderr[-2000:]
