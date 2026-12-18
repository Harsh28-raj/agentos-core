"""`orbavel doctor` (SPEC-P7.3): every check's ok / warn / fail paths, the runner, output and the CLI."""
from __future__ import annotations

import json
import sqlite3
import time
from dataclasses import replace
from pathlib import Path

import pytest

from app import doctor
from app.doctor import CheckResult, DoctorEnv
from app.platform import Platform, Unsupported


class TmpPlatform(Platform):
    def __init__(self, home: Path, *, keychain: bool = True, features: bool = True,
                 secrets: dict[str, str] | None = None) -> None:
        super().__init__()
        self._home, self._keychain, self._features = home, keychain, features
        self.secrets = dict(secrets or {})

    def home_dir(self) -> Path:
        return self._home

    def get_secret(self, name):
        return self.secrets.get(name) if self._keychain else Unsupported("keychain", "test", "no backend")

    def foreground_window(self):
        return None if self._features else Unsupported("foreground_window", "test")

    def idle_seconds(self):
        return 1.0 if self._features else Unsupported("idle_seconds", "test")

    def startup_apps(self):
        return [] if self._features else Unsupported("startup_apps", "test")


def make_env(tmp_path: Path, **overrides) -> DoctorEnv:
    platform = overrides.pop("platform", None) or TmpPlatform(tmp_path / ".orbavel")
    data = platform.ensure_dirs()
    base = DoctorEnv(platform=platform, config_file=platform.config_file(), data_dir=data,
                     database_url=f"sqlite:///{(data / 'orbavel.db').as_posix()}",
                     ollama_base_url="http://127.0.0.1:11434", http_ok=lambda url, t: True,
                     disk_free=lambda p: 50 * 1024**3, python_version=(3, 11, 9))
    return replace(base, **overrides)


# --- checks ---

@pytest.mark.parametrize(("version", "status"), [((3, 11, 0), "ok"), ((3, 13, 1), "ok"), ((3, 10, 9), "fail"),
                                                 ((3, 14, 0), "fail")])
def test_python_version(tmp_path, version, status):
    assert doctor.check_python(make_env(tmp_path, python_version=version)).status == status


@pytest.mark.parametrize(("free", "status"), [(50 * 1024**3, "ok"), (1024**3, "warn"), (100 * 1024**2, "fail")])
def test_data_folder_free_space(tmp_path, free, status):
    result = doctor.check_data_folder(make_env(tmp_path, disk_free=lambda p: free))
    assert result.status == status
    assert list(make_env(tmp_path).data_dir.glob(".doctor-*")) == []  # the probe file is removed


def test_data_folder_missing(tmp_path):
    result = doctor.check_data_folder(make_env(tmp_path, data_dir=tmp_path / "nope"))
    assert result.status == "fail" and result.fix


def test_old_data_folder(tmp_path):
    """After the rename (SPEC-P7.4): a folder that was not moved, or a second one, is reported with a fix."""
    assert doctor.check_data_folder_name(make_env(tmp_path / "a")).status == "ok"
    kept = doctor.check_data_folder_name(make_env(tmp_path / "b", platform=TmpPlatform(tmp_path / "b" / ".agentos")))
    assert kept.status == "warn" and "old name" in kept.message and kept.fix
    (tmp_path / "c" / ".agentos" / "data").mkdir(parents=True)
    both = doctor.check_data_folder_name(make_env(tmp_path / "c"))
    assert both.status == "warn" and ".agentos" in both.message and both.fix


def test_config_missing_is_fine(tmp_path):
    assert doctor.check_config(make_env(tmp_path)).status == "ok"


def test_config_parse_error_fails_with_line(tmp_path):
    env = make_env(tmp_path)
    env.config_file.write_text("groq_model = \n", encoding="utf-8")
    result = doctor.check_config(env)
    assert result.status == "fail" and "line 1" in result.message


def test_config_invalid_setting_warns_with_key(tmp_path):
    env = make_env(tmp_path)
    env.config_file.write_text('default_timezone = "Mars/Olympus"\n', encoding="utf-8")
    result = doctor.check_config(env)
    assert result.status == "warn" and "default_timezone" in result.message


def test_config_valid(tmp_path):
    env = make_env(tmp_path)
    env.config_file.write_text('default_timezone = "Asia/Kolkata"\n', encoding="utf-8")
    assert doctor.check_config(env).status == "ok"


def test_keychain_unavailable_fails(tmp_path):
    env = make_env(tmp_path, platform=TmpPlatform(tmp_path / ".orbavel", keychain=False))
    result = doctor.check_keychain(env)
    assert result.status == "fail" and "no backend" in result.message
    assert doctor.check_keychain(make_env(tmp_path)).status == "ok"


def test_ai_keys_names_only(tmp_path):
    platform = TmpPlatform(tmp_path / ".orbavel", secrets={"groq_api_key": "gsk-secret-value"})
    result = doctor.check_ai_keys(make_env(tmp_path, platform=platform))
    assert result.status == "ok" and "groq" in result.message and "gsk-secret-value" not in result.message


def test_ai_keys_from_environment_and_missing_groq(tmp_path):
    env = make_env(tmp_path, environ={"TAVILY_API_KEY": "t"})
    result = doctor.check_ai_keys(env)
    assert result.status == "warn" and "tavily" in result.message and "keys set groq" in result.fix
    assert doctor.check_ai_keys(make_env(tmp_path, environ={"GROQ_API_KEY": "g"})).status == "ok"


def test_databases_missing_readable_and_broken(tmp_path):
    env = make_env(tmp_path)
    assert doctor.check_databases(env).status == "ok"  # nothing created yet
    sqlite3.connect(env.data_dir / "collectors.db").close()
    with sqlite3.connect(env.data_dir / "search.db") as conn:
        conn.execute("CREATE TABLE t (x)")
    conn.close()
    ok = doctor.check_databases(env)
    assert ok.status == "ok" and "search.db" in ok.message and "not created yet" in ok.message
    (env.data_dir / "content.db").write_bytes(b"this is not a database at all, just bytes" * 50)
    broken = doctor.check_databases(env)
    assert broken.status == "fail" and "content.db" in broken.message


def test_databases_skips_non_sqlite_url(tmp_path):
    env = make_env(tmp_path, database_url="postgresql://db.example/orbavel")
    assert doctor.check_databases(env).status == "ok"
    assert doctor.check_migrations(env).status == "ok"


def _alembic_db(path: Path, versions: list[str]) -> None:
    conn = sqlite3.connect(path)
    with conn:
        conn.execute("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)")
        conn.executemany("INSERT INTO alembic_version VALUES (?)", [(v,) for v in versions])
    conn.close()


def test_migrations(tmp_path):
    heads, known = doctor._alembic_revisions()
    older = sorted(known - heads)[0]
    env = make_env(tmp_path)
    db = env.data_dir / "orbavel.db"
    assert doctor.check_migrations(env).status == "ok"  # not created yet
    sqlite3.connect(db).close()
    assert doctor.check_migrations(env).status == "warn"  # no alembic_version table
    db.unlink()
    _alembic_db(db, sorted(heads))
    assert doctor.check_migrations(env).status == "ok"
    db.unlink()
    _alembic_db(db, [older])
    assert doctor.check_migrations(env).status == "warn"
    db.unlink()
    _alembic_db(db, ["ffffffffffff"])
    assert doctor.check_migrations(env).status == "fail"


def test_ollama_up_down_and_remote_not_probed(tmp_path):
    called = []
    env = make_env(tmp_path, http_ok=lambda url, t: called.append(url) or False)
    assert doctor.check_ollama(env).status == "warn"
    assert called == ["http://127.0.0.1:11434/api/tags"]
    assert doctor.check_ollama(make_env(tmp_path)).status == "ok"
    remote = make_env(tmp_path, ollama_base_url="http://gpu-box.example:11434",
                      http_ok=lambda url, t: pytest.fail("probed a remote address"))
    assert doctor.check_ollama(remote).status == "ok"
    assert doctor.check_ollama(make_env(tmp_path, ollama_base_url="http://localhost:11434/")).status == "ok"


def test_extensions_problems_warn(tmp_path):
    from app.extensions import ExtensionRoot
    from app.extensions.host import default_builtin_dir

    user = tmp_path / "ext"
    (user / "broken").mkdir(parents=True)
    (user / "broken" / "manifest.toml").write_text("not = [valid", encoding="utf-8")
    env = make_env(tmp_path, extension_roots=[ExtensionRoot(default_builtin_dir(), builtin=True), ExtensionRoot(user)])
    result = doctor.check_extensions(env)
    assert result.status == "warn" and "broken" in result.message and "built-in" in result.message
    ok = doctor.check_extensions(make_env(tmp_path, extension_roots=[ExtensionRoot(default_builtin_dir(), builtin=True)]))
    assert ok.status == "ok"


def test_os_features(tmp_path):
    assert doctor.check_os_features(make_env(tmp_path)).status == "ok"
    env = make_env(tmp_path, platform=TmpPlatform(tmp_path / ".orbavel", features=False))
    result = doctor.check_os_features(env)
    assert result.status == "warn" and "foreground window" in result.message


# --- runner and output ---

def test_run_checks_keeps_order_and_isolates_failures(tmp_path):
    def check_boom(env):
        raise RuntimeError("kaput")

    def check_slow(env):
        time.sleep(2)
        return CheckResult("slow", "ok", "late")

    results = doctor.run_checks([doctor.check_python, check_boom, check_slow], make_env(tmp_path), timeout_s=0.3)
    assert [r.name for r in results] == ["python", "boom", "slow"]
    assert results[0].status == "ok"
    assert results[1].status == "fail" and "kaput" in results[1].message
    assert results[2].status == "fail" and "did not finish" in results[2].message


def test_render_tidies_home_and_counts(tmp_path):
    home = tmp_path / "home"
    results = [CheckResult("data folder", "ok", f"{home}/x"), CheckResult("Ollama", "warn", "down", "install it"),
               CheckResult("config", "fail", f"{home.as_posix()}/c.toml broken", "fix it")]
    text = doctor.render_text(results, home)
    assert str(home) not in text and "~/x" in text and "fix: install it" in text
    assert "1 failed, 1 warnings, 1 ok" in text
    text.encode("ascii")  # any console
    data = json.loads(doctor.as_json(results, home))
    assert data["ok"] is False and data["checks"][2]["message"] == "~/c.toml broken"
    assert doctor.exit_code(results) == 1 and doctor.exit_code(results[:2]) == 0


def test_every_check_listed_and_named():
    names = [doctor._check_name(c) for c in doctor.CHECKS]
    assert len(set(names)) == len(names) == 11


def test_default_env_reads_toml_defaults_without_config(tmp_path, monkeypatch):
    platform = TmpPlatform(tmp_path / ".orbavel")
    platform.ensure_dirs()
    platform.config_file().write_text('ollama_base_url = "http://127.0.0.1:9999"\n', encoding="utf-8")
    env = doctor.default_env(platform, environ={})
    assert env.ollama_base_url == "http://127.0.0.1:9999"
    assert env.database_url.endswith("/orbavel.db") and env.data_dir == platform.data_dir()
    assert doctor.default_env(platform, environ={"OLLAMA_BASE_URL": "http://localhost:1"}).ollama_base_url \
        == "http://localhost:1"


def test_doctor_does_not_import_config():
    source = (Path(doctor.__file__)).read_text(encoding="utf-8")
    assert "app.core.config" not in source.replace("`app.core.config`", "")
    assert "import config" not in source


def test_cli_doctor_json(tmp_path, monkeypatch, capsys):
    from app import cli

    platform = TmpPlatform(tmp_path / ".orbavel", secrets={"groq_api_key": "k", "local_token": "t"})
    monkeypatch.setattr(doctor, "default_env", lambda: make_env(tmp_path, platform=platform))
    code = cli.main(["doctor", "--json"])
    data = json.loads(capsys.readouterr().out)
    assert code == 0 and data["ok"] is True and len(data["checks"]) == 11
