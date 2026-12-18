"""`orbavel wipe` (SPEC-P7.2): plan, all-or-nothing execution, keychain entries by name, CLI confirmation."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from app import wipe
from app.core import brand
from app.platform import Platform, Unsupported

REPO = Path(__file__).resolve().parents[2]


class TmpPlatform(Platform):
    def __init__(self, root: Path, *, keychain_ok: bool = True) -> None:
        super().__init__()
        self.root, self.keychain_ok = root, keychain_ok
        self.secrets = {"groq_api_key": "g", "local_token": "t", "ext.mail.TOKEN": "m", "other_app": "keep"}
        self.deleted: list[str] = []

    def home_dir(self) -> Path:
        return self.root / brand.HOME_DIRNAME

    def shell_data_dirs(self) -> list[Path]:
        return [self.root / "Local" / brand.APP_IDENTIFIER, self.root / "Roaming" / brand.APP_IDENTIFIER]

    def delete_secret(self, name):
        if not self.keychain_ok:
            return Unsupported("keychain", "test", "locked")
        self.deleted.append(name)
        self.secrets.pop(name, None)
        return None


def ext(ext_id: str, *names: str):
    return SimpleNamespace(id=ext_id, manifest=SimpleNamespace(secrets=[SimpleNamespace(name=n) for n in names]))


def populate(platform: TmpPlatform) -> None:
    data = platform.ensure_dirs()
    (data / "orbavel.db").write_bytes(b"db")
    (platform.home_dir() / "config.toml").write_text("x = 1\n", encoding="utf-8")
    (platform.home_dir() / "extensions" / "mine").mkdir(parents=True)
    (platform.shell_data_dirs()[0] / "EBWebView").mkdir(parents=True)


# --- plan ---

def test_plan_lists_core_and_extension_secret_names(tmp_path):
    platform = TmpPlatform(tmp_path)
    populate(platform)
    plan = wipe.plan(platform, [ext("mail", "TOKEN"), ext("search")])
    for name in ("groq_api_key", "anthropic_api_key", "jwt_secret_key", "encryption_key", "local_token",
                 "ext.mail.TOKEN"):
        assert name in plan.secrets
    assert "other_app" not in plan.secrets
    assert plan.homes == (platform.home_dir(),)
    assert plan.shell_dirs == (platform.shell_data_dirs()[0],)  # the missing Roaming folder is left out


def test_plan_without_data_and_wrong_home_name(tmp_path):
    assert wipe.plan(TmpPlatform(tmp_path)).homes == ()

    class Wrong(TmpPlatform):
        def home_dir(self) -> Path:
            return self.root / "Documents"

    with pytest.raises(ValueError, match="refusing"):
        wipe.plan(Wrong(tmp_path))


# --- execute ---

def test_execute_removes_everything_in_the_plan(tmp_path):
    platform = TmpPlatform(tmp_path)
    populate(platform)
    (tmp_path / "unrelated.txt").write_text("keep", encoding="utf-8")
    report = wipe.execute(wipe.plan(platform, [ext("mail", "TOKEN")]), platform)
    assert not platform.home_dir().exists() and not platform.shell_data_dirs()[0].exists()
    assert (tmp_path / "unrelated.txt").exists()
    assert [p.name for p in tmp_path.iterdir() if p.name.startswith(".orbavel")] == []
    assert platform.secrets == {"other_app": "keep"}
    assert report.failed == [] and any("keychain entries" in r for r in report.removed)


def test_execute_app_running_changes_nothing(tmp_path, monkeypatch):
    platform = TmpPlatform(tmp_path)
    populate(platform)

    def locked(self, target):
        raise PermissionError(32, "The process cannot access the file")

    monkeypatch.setattr(Path, "rename", locked)
    with pytest.raises(wipe.AppRunning):
        wipe.execute(wipe.plan(platform), platform)
    assert platform.deleted == [] and (platform.data_dir() / "orbavel.db").exists()
    assert platform.shell_data_dirs()[0].exists()


def test_execute_keychain_errors_recorded_rest_continues(tmp_path):
    platform = TmpPlatform(tmp_path, keychain_ok=False)
    populate(platform)
    report = wipe.execute(wipe.plan(platform), platform)
    assert not platform.home_dir().exists()
    assert report.failed and all("locked" in f for f in report.failed)
    assert not any("keychain entries" in r for r in report.removed)


def test_execute_records_folders_it_cannot_remove(tmp_path, monkeypatch):
    platform = TmpPlatform(tmp_path)
    populate(platform)
    shell = platform.shell_data_dirs()[0]
    real = wipe._rmtree
    monkeypatch.setattr(wipe, "_rmtree", lambda p: ["EBWebView: in use"] if p == shell else real(p))
    report = wipe.execute(wipe.plan(platform), platform)
    assert any(str(shell) in f for f in report.failed)
    assert not platform.home_dir().exists()


def test_rmtree_reports_nothing_on_success(tmp_path):
    (tmp_path / "a" / "b").mkdir(parents=True)
    assert wipe._rmtree(tmp_path / "a") == [] and not (tmp_path / "a").exists()


# --- data under the old product name (SPEC-P7.4) ---

def populate_old_home(root: Path) -> Path:
    old = root / brand.LEGACY_HOME_DIRNAMES[0]
    (old / "data").mkdir(parents=True)
    (old / "data" / "agentos.db").write_bytes(b"old db")
    return old


def test_wipe_removes_old_and_new_data_folders(tmp_path):
    platform = TmpPlatform(tmp_path)
    populate(platform)
    old = populate_old_home(tmp_path)
    plan = wipe.plan(platform)
    assert plan.homes == (platform.home_dir(), old)
    assert wipe.execute(plan, platform).failed == []
    assert not platform.home_dir().exists() and not old.exists()


def test_wipe_covers_an_old_folder_that_was_never_moved(tmp_path):
    old = populate_old_home(tmp_path)

    class NotMoved(TmpPlatform):
        def home_dir(self) -> Path:
            return old

    plan = wipe.plan(NotMoved(tmp_path))
    assert plan.homes == (old,)


def test_a_folder_in_use_puts_the_ones_already_moved_back(tmp_path, monkeypatch):
    platform = TmpPlatform(tmp_path)
    populate(platform)
    old = populate_old_home(tmp_path)
    real = wipe._move_aside

    def old_in_use(home):
        if home == old:
            raise wipe.AppRunning("in use")
        return real(home)

    monkeypatch.setattr(wipe, "_move_aside", old_in_use)
    with pytest.raises(wipe.AppRunning):
        wipe.execute(wipe.plan(platform), platform)
    assert (platform.data_dir() / "orbavel.db").exists() and (old / "data" / "agentos.db").exists()
    assert platform.deleted == []


def test_stored_user_ids_reads_old_and_new_database_names(tmp_path):
    import sqlite3

    for folder, name, user in ((".orbavel", "agentos.db", 1), (".orbavel", "orbavel.db", 2), (".agentos", "agentos.db", 3)):
        (tmp_path / folder / "data").mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(tmp_path / folder / "data" / name)
        with conn:
            conn.execute("CREATE TABLE users (id INTEGER PRIMARY KEY)")
            conn.execute("INSERT INTO users VALUES (?)", (user,))
        conn.close()
    assert sorted(wipe.stored_user_ids([tmp_path / ".orbavel", tmp_path / ".agentos"])) == ["1", "2", "3"]


def test_windows_removes_the_old_sandbox_profile_too(monkeypatch):
    pytest.importorskip("msvcrt", reason="win_sandbox imports on Windows only")
    from app.platform import win_sandbox
    from app.platform.windows import WindowsPlatform

    asked: list[str] = []
    monkeypatch.setattr(win_sandbox, "delete_profile", lambda name: asked.append(name) or name.startswith("agentos"))
    assert WindowsPlatform().remove_code_sandbox() is True
    assert asked == ["orbavel.code-sandbox", "agentos.code-sandbox"]


# --- CLI ---

@pytest.fixture
def cli_platform(tmp_path, monkeypatch):
    from app import cli
    from app import platform as platform_pkg

    platform = TmpPlatform(tmp_path)
    populate(platform)
    monkeypatch.setattr(platform_pkg, "current", lambda: platform)
    return cli, platform


def test_cli_dry_run_deletes_nothing(cli_platform, capsys):
    cli, platform = cli_platform
    assert cli.main(["wipe", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "Dry run" in out and "keychain entries" in out
    assert platform.home_dir().exists() and platform.deleted == []


def test_cli_needs_confirmation(cli_platform, monkeypatch):
    cli, platform = cli_platform
    monkeypatch.setattr("sys.stdin", SimpleNamespace(isatty=lambda: False))
    assert cli.main(["wipe"]) == 2
    monkeypatch.setattr("sys.stdin", SimpleNamespace(isatty=lambda: True))
    monkeypatch.setattr("builtins.input", lambda prompt: "yes")
    assert cli.main(["wipe"]) == 2
    assert platform.home_dir().exists() and platform.deleted == []
    monkeypatch.setattr("builtins.input", lambda prompt: "wipe")
    assert cli.main(["wipe"]) == 0
    assert not platform.home_dir().exists()


def test_cli_yes_wipes_and_reports_app_running(cli_platform, monkeypatch, capsys):
    cli, platform = cli_platform
    monkeypatch.setattr(wipe, "execute", lambda plan, p: (_ for _ in ()).throw(wipe.AppRunning("in use")))
    assert cli.main(["wipe", "--yes"]) == 1
    assert "Quit" in capsys.readouterr().err


def test_identifier_matches_tauri_config():
    conf = json.loads((REPO / "apps" / "desktop" / "src-tauri" / "tauri.conf.json").read_text(encoding="utf-8"))
    assert conf["identifier"] == brand.APP_IDENTIFIER


def test_windows_shell_dirs(monkeypatch, tmp_path):
    from app.platform.windows import WindowsPlatform

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "L"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "R"))
    assert WindowsPlatform().shell_data_dirs() == [
        tmp_path / "L" / "dev.orbavel.desktop", tmp_path / "R" / "dev.orbavel.desktop",
        tmp_path / "L" / "dev.agentos.desktop", tmp_path / "R" / "dev.agentos.desktop"]


def test_plan_includes_google_entries_per_local_user(tmp_path):
    import sqlite3

    db = tmp_path / "orbavel.db"
    conn = sqlite3.connect(db)
    with conn:
        conn.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, email TEXT)")
        conn.execute("INSERT INTO users VALUES (1, 'local@agentos.desktop')")
    conn.close()
    users = wipe.local_user_ids(db)
    assert users == ["1"]
    assert "google_token.1" in wipe.plan(TmpPlatform(tmp_path), user_ids=users).secrets
    assert wipe.local_user_ids(tmp_path / "missing.db") == []
    (tmp_path / "bad.db").write_bytes(b"not a database" * 100)
    assert wipe.local_user_ids(tmp_path / "bad.db") == []


# --- code sandbox profile + uninstaller hook (SPEC-P7.2b) ---

class SandboxPlatform(TmpPlatform):
    def __init__(self, root: Path, result) -> None:
        super().__init__(root)
        self.result, self.sandbox_calls = result, 0

    def remove_code_sandbox(self):
        self.sandbox_calls += 1
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def test_execute_removes_the_code_sandbox_profile(tmp_path):
    platform = SandboxPlatform(tmp_path, True)
    populate(platform)
    report = wipe.execute(wipe.plan(platform), platform)
    assert platform.sandbox_calls == 1 and "code sandbox profile" in report.removed and report.failed == []


@pytest.mark.parametrize("result", [False, Unsupported("code sandbox", "test")])
def test_execute_without_a_sandbox_profile_reports_nothing(tmp_path, result):
    platform = SandboxPlatform(tmp_path, result)
    populate(platform)
    report = wipe.execute(wipe.plan(platform), platform)
    assert not any("code sandbox profile" in r for r in report.removed + report.failed)


def test_execute_records_a_sandbox_profile_error_and_finishes(tmp_path):
    platform = SandboxPlatform(tmp_path, OSError("access denied"))
    populate(platform)
    report = wipe.execute(wipe.plan(platform), platform)
    assert any("code sandbox profile" in f and "access denied" in f for f in report.failed)
    assert not platform.home_dir().exists()


def test_base_platform_has_no_code_sandbox_to_remove():
    assert isinstance(Platform().remove_code_sandbox(), Unsupported)


@pytest.mark.skipif(sys.platform != "win32", reason="AppContainer profiles exist on Windows only")
def test_windows_deletes_a_sandbox_profile_it_created():
    from app.platform import win_sandbox

    name = f"{brand.NAME}.wipe-test-{os.getpid()}"
    win_sandbox.create_profile(name)
    assert win_sandbox.delete_profile(name) is True
    assert win_sandbox.delete_profile(name) is False


def test_uninstaller_hook_runs_wipe_only_when_asked():
    tauri = REPO / "apps" / "desktop" / "src-tauri"
    conf = json.loads((tauri / "tauri.conf.json").read_text(encoding="utf-8"))
    hooks = tauri / conf["bundle"]["windows"]["nsis"]["installerHooks"]
    text = hooks.read_text(encoding="utf-8")
    assert "!macro NSIS_HOOK_PREUNINSTALL" in text
    assert "$DeleteAppDataCheckboxState = 1" in text and "$UpdateMode <> 1" in text
    assert "!insertmacro CheckIfAppIsRunning" in text
    assert text.index("!insertmacro CheckIfAppIsRunning") < text.index("nsExec::ExecToLog")
    assert r"""nsExec::ExecToLog '"$INSTDIR\orbaveld\orbaveld.exe" wipe --yes'""" in text
