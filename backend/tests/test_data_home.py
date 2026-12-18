"""Existing data after the product rename (SPEC-P7.4 "Existing data"): which data folder is used, the one-time move, and
the old-named database. Temporary folders only; the home directory is always injected."""
from __future__ import annotations

import logging
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from app.ai.checkpointer import sqlite_checkpoint_path
from app.core import brand, desktop
from app.platform import data_home
from app.platform.base import Platform

NEW, OLD = brand.HOME_DIRNAME, brand.LEGACY_HOME_DIRNAMES[0]
OLD_DB = f"{brand.LEGACY_NAMES[0]}.db"


class HomePlatform(Platform):
    """The real folder logic under an injected home directory."""

    def __init__(self, user_home: Path) -> None:
        self.user_home = user_home

    def home_dir(self) -> Path:
        return data_home.current_home(self.user_home)

    def adopt_legacy_home(self, settings=()) -> Path:
        return data_home.adopt_legacy_home(self.user_home, settings)


def make_old_home(user_home: Path) -> Path:
    data = user_home / OLD / "data"
    (data / "uploads").mkdir(parents=True)
    (data / OLD_DB).write_bytes(b"db")
    (data / "uploads" / "a.png").write_bytes(b"png")
    (user_home / OLD / "config.toml").write_text("daily_message_quota = 5\n", encoding="utf-8")
    (user_home / OLD / "extensions" / "mine").mkdir(parents=True)
    return user_home / OLD


def contents(folder: Path) -> dict[str, bytes | None]:
    return {p.relative_to(folder).as_posix(): p.read_bytes() if p.is_file() else None for p in folder.rglob("*")}


# --- the move ---

def test_first_start_moves_the_whole_old_folder(tmp_path):
    before = contents(make_old_home(tmp_path))
    assert data_home.adopt_legacy_home(tmp_path) == tmp_path / NEW
    assert contents(tmp_path / NEW) == before and not (tmp_path / OLD).exists()
    assert data_home.adopt_legacy_home(tmp_path) == tmp_path / NEW  # later starts change nothing
    assert contents(tmp_path / NEW) == before


def test_a_new_install_gets_the_new_name_and_nothing_is_created(tmp_path):
    assert data_home.adopt_legacy_home(tmp_path) == tmp_path / NEW == data_home.current_home(tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_both_folders_are_never_merged(tmp_path, caplog):
    before = contents(make_old_home(tmp_path))
    (tmp_path / NEW / "data").mkdir(parents=True)
    assert data_home.adopt_legacy_home(tmp_path) == tmp_path / NEW == data_home.current_home(tmp_path)
    assert contents(tmp_path / OLD) == before and contents(tmp_path / NEW) == {"data": None}
    assert "Both" in caplog.text


def test_a_failed_move_keeps_using_the_old_folder_and_says_so(tmp_path, monkeypatch, caplog):
    old = make_old_home(tmp_path)
    before = contents(old)

    def in_use(self, target):
        raise PermissionError(13, "in use")

    with monkeypatch.context() as patch:
        patch.setattr(Path, "rename", in_use)
        assert data_home.adopt_legacy_home(tmp_path) == old
    assert contents(old) == before and not (tmp_path / NEW).exists()
    assert data_home.current_home(tmp_path) == old  # every process agrees, so nothing starts empty
    assert "still using" in caplog.text
    assert data_home.adopt_legacy_home(tmp_path) == tmp_path / NEW  # the next start tries again


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows refuses to rename a folder with an open file")
def test_windows_refuses_the_move_while_another_process_has_the_database_open(tmp_path):
    old = make_old_home(tmp_path)
    before = contents(old)
    hold = "import sqlite3, sys; c = sqlite3.connect(sys.argv[1]); c.execute('CREATE TABLE IF NOT EXISTS t (x)'); " \
           "print('open', flush=True); sys.stdin.read()"
    other = old / "data" / "other.db"
    process = subprocess.Popen([sys.executable, "-c", hold, str(other)], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        assert process.stdout.readline().strip() == b"open"
        assert data_home.adopt_legacy_home(tmp_path) == old
        assert {k: v for k, v in contents(old).items() if k != "data/other.db"} == before
        assert not (tmp_path / NEW).exists()
    finally:
        process.communicate(b"")
    assert data_home.adopt_legacy_home(tmp_path) == tmp_path / NEW


def test_an_existing_empty_new_folder_does_not_hide_the_old_data(tmp_path, caplog):
    old = make_old_home(tmp_path)
    (tmp_path / NEW).mkdir()
    assert data_home.adopt_legacy_home(tmp_path) == old == data_home.current_home(tmp_path)
    assert "already exists" in caplog.text


def test_a_folder_of_another_program_is_left_alone(tmp_path):
    (tmp_path / OLD / "plugins").mkdir(parents=True)  # the old name was a common one: no data/ and no config.toml
    assert data_home.adopt_legacy_home(tmp_path) == tmp_path / NEW
    assert (tmp_path / OLD / "plugins").is_dir()


# --- settings that point into the old folder ---

@pytest.mark.parametrize("name", ["DATABASE_URL", "UPLOAD_DIR", "EMBEDDING_CACHE_DIR"])
def test_an_environment_path_inside_the_old_folder_wins(tmp_path, name, caplog):
    old = make_old_home(tmp_path)
    desktop.adopt_legacy_home({name: str(old / "data" / "somewhere")}, HomePlatform(tmp_path))
    assert old.is_dir() and not (tmp_path / NEW).exists() and "A setting points into" in caplog.text


def test_a_config_toml_path_inside_the_old_folder_wins_but_a_comment_does_not(tmp_path):
    old = make_old_home(tmp_path)
    (old / "config.toml").write_text(f"upload_dir = '{old}\\uploads'\n", encoding="utf-8")
    desktop.adopt_legacy_home({}, HomePlatform(tmp_path))
    assert old.is_dir()
    (old / "config.toml").write_text(f"# see ~/{OLD}/config.toml\nx = 1\n", encoding="utf-8")
    desktop.adopt_legacy_home({}, HomePlatform(tmp_path))
    assert (tmp_path / NEW).is_dir() and not old.exists()


def test_a_setting_elsewhere_does_not_stop_the_move(tmp_path):
    make_old_home(tmp_path)
    environ = {"UPLOAD_DIR": str(tmp_path / f"{OLD}-backup"), "DATABASE_URL": "sqlite:///D:/db/mine.db"}
    desktop.adopt_legacy_home(environ, HomePlatform(tmp_path))
    assert (tmp_path / NEW).is_dir()


def test_an_unreadable_config_moves_nothing(tmp_path):
    old = make_old_home(tmp_path)
    (old / "config.toml").write_text("not toml [", encoding="utf-8")
    desktop.adopt_legacy_home({}, HomePlatform(tmp_path))
    assert old.is_dir() and not (tmp_path / NEW).exists()


# --- the database file ---

def test_the_old_database_keeps_its_name_so_wal_writes_survive(tmp_path):
    """The newest rows may exist only in `<name>.db-wal`: after the move they must still be read."""
    data = tmp_path / OLD / "data"
    data.mkdir(parents=True)
    crash = ("import os, sqlite3, sys; c = sqlite3.connect(sys.argv[1]); c.execute('PRAGMA journal_mode=WAL'); "
             "c.execute('CREATE TABLE t (x)'); c.execute('INSERT INTO t VALUES (42)'); c.commit(); os._exit(0)")
    subprocess.run([sys.executable, "-c", crash, str(data / OLD_DB)], check=True)
    assert (data / f"{OLD_DB}-wal").stat().st_size > 0
    (data / OLD_DB.replace(".db", ".checkpoints.db")).write_bytes(b"checkpoints")

    data_home.adopt_legacy_home(tmp_path)
    database = data_home.database_file(tmp_path / NEW / "data")
    assert database == tmp_path / NEW / "data" / OLD_DB
    conn = sqlite3.connect(database)
    assert conn.execute("SELECT x FROM t").fetchall() == [(42,)]
    conn.close()
    assert sqlite_checkpoint_path(f"sqlite:///{database.as_posix()}").read_bytes() == b"checkpoints"


def test_a_new_install_and_a_renamed_database_use_the_new_name(tmp_path):
    current = tmp_path / f"{brand.NAME}.db"
    assert data_home.database_file(tmp_path) == current
    (tmp_path / OLD_DB).touch()
    assert data_home.database_file(tmp_path) == tmp_path / OLD_DB
    current.touch()
    assert data_home.database_file(tmp_path) == current


# --- a real desktop start (fresh process: config is evaluated at import) ---

MEMORY_KEYRING = '''
from keyring.backend import KeyringBackend
store = {("agentos", "encryption_key"): "old-encryption-key", ("agentos", "groq_api_key"): "old-groq-key"}
class MemKeyring(KeyringBackend):
    priority = 1
    def get_password(self, s, u): return store.get((s, u))
    def set_password(self, s, u, p): store[(s, u)] = p
    def delete_password(self, s, u): store.pop((s, u), None)
'''


@pytest.mark.parametrize("mode_variable", ["ORBAVEL_MODE", "AGENTOS_MODE"])
def test_a_desktop_start_keeps_data_and_secrets(tmp_path, mode_variable):
    (tmp_path / "memkeyring.py").write_text(MEMORY_KEYRING, encoding="utf-8")
    home = tmp_path / "home"
    make_old_home(home)
    code = ("import app.core.config as c, os, memkeyring\n"
            "assert c.DESKTOP\n"
            "assert c.DATABASE_URL.endswith('/.orbavel/data/agentos.db'), c.DATABASE_URL\n"
            "assert c.ENCRYPTION_KEY == 'old-encryption-key' and os.environ['GROQ_API_KEY'] == 'old-groq-key'\n"
            "assert memkeyring.store[('orbavel', 'encryption_key')] == 'old-encryption-key'\n"
            "assert os.environ['DAILY_MESSAGE_QUOTA'] == '5'\n"
            "print('ok')\n")
    skip = {*brand.env_names("MODE"), "DATABASE_URL", "NEON_DATABASE_URL", "JWT_SECRET_KEY", "ENCRYPTION_KEY",
            "GROQ_API_KEY", "UPLOAD_DIR", "EMBEDDING_CACHE_DIR", "DAILY_MESSAGE_QUOTA"}
    env = {k: v for k, v in os.environ.items() if k not in skip}
    env |= {mode_variable: "desktop", "HOME": str(home), "USERPROFILE": str(home), "PYTHONPATH": str(tmp_path),
            "PYTHON_KEYRING_BACKEND": "memkeyring.MemKeyring"}
    result = subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).resolve().parents[1], env=env,
                            capture_output=True, text=True, timeout=120)
    assert result.returncode == 0 and result.stdout.strip() == "ok", result.stderr[-2000:]
    assert (home / NEW / "data" / "uploads" / "a.png").is_file() and not (home / OLD).exists()


def test_the_move_is_logged(tmp_path, caplog):
    make_old_home(tmp_path)
    with caplog.at_level(logging.INFO):
        data_home.adopt_legacy_home(tmp_path)
    assert "Moved the data folder" in caplog.text
