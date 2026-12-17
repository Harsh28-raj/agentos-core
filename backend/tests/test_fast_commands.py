"""Fast commands (SPEC-P6.3): safe math, the Start Menu app catalog, the host glue and the API."""
from __future__ import annotations

import math
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core import config, desktop
from app.core.fast_commands import AppsUnsupported, FastCommands
from app.fast import AppCatalog, app_id, evaluate, parse
from app.platform import Platform, Unsupported
from app.routers import fast as fast_router

LOCAL = "http://127.0.0.1"
AUTH = {"Authorization": "Bearer tok"}
START = Path("C:/Users/u/AppData/Roaming/Microsoft/Windows/Start Menu/Programs")
SHORTCUTS = [START / "Google Chrome.lnk", START / "Visual Studio Code" / "Visual Studio Code.lnk",
             START / "Visual Studio Code" / "Uninstall Visual Studio Code.lnk", START / "Notepad++.lnk",
             START / "Zoom" / "Zoom Workplace.lnk", START / "Python 3.11" / "Python 3.11 Manuals.url",
             START / "Python 3.11" / "Python 3.11 (64-bit).lnk", START / "desktop.ini",
             START / "Steam" / "Steam Support Center.url", START / "VLC media player.lnk"]
NOTEPAD = "Microsoft.WindowsNotepad_8wekyb3d8bbwe!App"
PACKAGED = [("Notepad", NOTEPAD), ("Calculator", "Microsoft.WindowsCalculator_8wekyb3d8bbwe!App"),
            ("Google Chrome", "Google.Chrome_abcdefghijklm!App"), ("Get Help", "Microsoft.GetHelp_8wekyb3d8bbwe!App"),
            ("Evil", "C:/Windows/System32/cmd.exe"), ("Odd", "x_8wekyb3d8bbwe!App & calc")]


# --- math -------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize(("text", "value"), [
    ("2+2", 4), ("2 + 3 * 4", 14), ("(2 + 3) * 4", 20), ("7 // 2", 3), ("7 % 4", 3), ("2^10", 1024),
    ("2**-1", 0.5), ("-(3 - 5)", 2), ("1,200 * 3", 3600), ("3 × 4", 12), ("3 ÷ 4", 0.75), ("15% of 2400", 360),
    ("200 + 15%", 230), ("100 - 10%", 90), ("sqrt(16) + abs(-2)", 6), ("max(3, 7, 2)", 7), ("round(2.567, 2)", 2.57),
    ("log10(1000)", 3), ("pi*2", 2 * math.pi), ("1e3 + 1", 1001), ("12 * 3 =", 36),
])
def test_math_values(text, value):
    answer = evaluate(text)
    assert answer is not None and answer.value == pytest.approx(value)


@pytest.mark.parametrize("text", [
    "2024", "-5", "pi", "", "hello", "open chrome", "10/0", "sqrt(-1)", "2 +", "9**9**9", "2**1001", "10**200",
    "__import__('os').system('x')", "(1).real", "[1,2][0] + 1", "x + 1", "lambda: 1", "print(1)", "(2).__class__",
    "sqrt(4, key=1)", "1" + "+1" * 150,
])
def test_not_math_or_refused(text):
    assert evaluate(text) is None


def test_math_is_fast_even_for_large_powers():
    started = time.perf_counter()
    for text in ["999999 ** 1000", "(10**99) ** 1000", "2 ** 1000 ** 1"]:
        evaluate(text)
    assert time.perf_counter() - started < 1.0


def test_display_groups_thousands():
    assert evaluate("1000 * 1000").display == "1,000,000"
    assert evaluate("1 / 3").display == "0.3333333333"


# --- apps -------------------------------------------------------------------------------------------------------

def test_catalog_keeps_apps_only():
    names = {e.name for e in AppCatalog.from_paths(SHORTCUTS)._entries}
    assert names == {"Google Chrome", "Visual Studio Code", "Notepad++", "Zoom Workplace", "Python 3.11 (64-bit)",
                     "VLC media player"}


def test_catalog_ranking():
    catalog = AppCatalog.from_paths(SHORTCUTS)
    assert [e.name for e in catalog.match("chrome")] == ["Google Chrome"]
    assert catalog.match("visual studio code")[0].name == "Visual Studio Code"
    assert catalog.match("zoom")[0].name == "Zoom Workplace"
    assert catalog.match("studio")[0].name == "Visual Studio Code"   # word prefix
    assert catalog.match("x") == [] and catalog.match("nothing here") == []


def test_ids_are_stable_and_not_paths():
    catalog = AppCatalog.from_paths(SHORTCUTS)
    entry = catalog.match("chrome")[0]
    assert entry.id == app_id(START / "Google Chrome.lnk") and len(entry.id) == 16 and "/" not in entry.id
    assert catalog.get(entry.id) is entry and catalog.get(str(entry.path)) is None


def test_user_shortcut_wins_duplicates():
    user, machine = START / "Chrome.lnk", Path("C:/ProgramData/Start Menu/Programs/Chrome.lnk")
    assert AppCatalog.from_paths([user, machine]).match("chrome")[0].path == user


def test_catalog_adds_store_apps_with_checked_ids():
    catalog = AppCatalog.from_paths(SHORTCUTS, PACKAGED)
    notepad = catalog.match("open notepad".removeprefix("open "))[0]
    assert (notepad.name, notepad.aumid, notepad.path) == ("Notepad", NOTEPAD, None) and notepad.id == app_id(NOTEPAD)
    assert catalog.match("calculator")[0].aumid.startswith("Microsoft.WindowsCalculator")
    assert catalog.match("chrome")[0].path == START / "Google Chrome.lnk"  # the shortcut wins over a same-name Store app
    names = {e.name for e in catalog._entries}
    assert {"Get Help", "Evil", "Odd"}.isdisjoint(names)  # not an app to open; not an AppUserModelID


def test_parse_open_prefix_and_plain_text():
    catalog = AppCatalog.from_paths(SHORTCUTS)
    assert [a.name for a in parse("open chrome", catalog).apps] == ["Google Chrome"]
    assert parse("launch zoom", catalog).math is None
    mixed = parse("2*21", catalog)
    assert mixed.math.display == "42" and mixed.apps == []
    assert parse("vlc", catalog).apps[0].name == "VLC media player"
    assert parse("2+2", None).math.value == 4 and parse("chrome", None).apps == []
    assert parse("   ", catalog).math is None


# --- host glue ----------------------------------------------------------------------------------------------------

class FakePlatform(Platform):
    def __init__(self, shortcuts=None) -> None:
        super().__init__()
        self.shortcuts = SHORTCUTS if shortcuts is None else shortcuts
        self.listed = 0
        self.opened: list[str] = []

    def start_menu_shortcuts(self):
        self.listed += 1
        return self.shortcuts

    def packaged_apps(self):
        return PACKAGED

    def open_path(self, path: str):
        self.opened.append(path)
        return None

    def open_packaged_app(self, aumid: str):
        self.opened.append(f"store:{aumid}")
        return None


def test_catalog_cached_then_refreshed_in_the_background():
    now, queued = [0.0], []
    platform = FakePlatform()
    fast = FastCommands(platform, clock=lambda: now[0], spawn=queued.append)
    fast.parse("chrome")
    fast.parse("zoom")
    assert platform.listed == 1 and queued == []
    now[0] = 601
    old = fast.catalog()
    assert fast.parse("zoom").apps[0].name == "Zoom Workplace"  # the stale list still answers, nobody waits
    assert fast.catalog() is old and len(queued) == 1  # one refresh only, however many keystrokes
    queued.pop()()
    assert platform.listed == 2 and fast.catalog() is not old


def test_warm_lists_once_ahead_of_the_first_keystroke():
    platform = FakePlatform()
    fast = FastCommands(platform, spawn=lambda task: task())
    fast.warm()
    fast.parse("notepad")
    assert platform.listed == 1


def test_open_store_app_by_id():
    platform = FakePlatform()
    fast = FastCommands(platform)
    assert fast.open_app(fast.parse("open notepad").apps[0].id) == "Notepad"
    assert platform.opened == [f"store:{NOTEPAD}"]


def test_open_app_by_id_only():
    platform = FakePlatform()
    fast = FastCommands(platform)
    entry = fast.parse("chrome").apps[0]
    assert fast.open_app(entry.id) == "Google Chrome"
    assert platform.opened == [str(START / "Google Chrome.lnk")]
    with pytest.raises(KeyError):
        fast.open_app(str(START / "Google Chrome.lnk"))


def test_unsupported_os_still_does_math():
    fast = FastCommands(Platform())
    assert fast.parse("2+2").math.value == 4 and fast.parse("chrome").apps == []
    with pytest.raises(AppsUnsupported):
        fast.open_app("abc")


# --- API ----------------------------------------------------------------------------------------------------------

@pytest.fixture
def api(client, monkeypatch):
    monkeypatch.setattr(config, "DESKTOP", True)
    monkeypatch.setattr(desktop, "_local_token", "tok")
    platform = FakePlatform()
    client.app.dependency_overrides[fast_router.get_fast_commands] = lambda: FastCommands(platform)
    yield TestClient(client.app, base_url=LOCAL), platform
    client.app.dependency_overrides.pop(fast_router.get_fast_commands, None)


def test_api_is_desktop_only(client):
    assert client.post("/api/v1/fast/parse", json={"text": "2+2"}).status_code == 404


def test_api_parse_and_open(api):
    http, platform = api
    assert http.post("/api/v1/fast/parse", json={"text": "2+2"}).status_code == 401
    body = http.post("/api/v1/fast/parse", json={"text": "chrome"}, headers=AUTH).json()
    assert body["math"] is None and body["apps"][0]["name"] == "Google Chrome" and "path" not in body["apps"][0]
    assert http.post("/api/v1/fast/parse", json={"text": "6*7"}, headers=AUTH).json()["math"]["display"] == "42"
    assert http.post("/api/v1/fast/parse", json={"text": "x" * 201}, headers=AUTH).status_code == 422
    res = http.post("/api/v1/fast/open-app", json={"id": body["apps"][0]["id"]}, headers=AUTH)
    assert res.status_code == 204 and platform.opened == [str(START / "Google Chrome.lnk")]
    assert http.post("/api/v1/fast/open-app", json={"id": "0" * 16}, headers=AUTH).status_code == 404


def test_api_open_unsupported(client, monkeypatch):
    monkeypatch.setattr(config, "DESKTOP", True)
    monkeypatch.setattr(desktop, "_local_token", "tok")
    client.app.dependency_overrides[fast_router.get_fast_commands] = lambda: FastCommands(Platform())
    try:
        res = TestClient(client.app, base_url=LOCAL).post("/api/v1/fast/open-app", json={"id": "abc"}, headers=AUTH)
        assert res.status_code == 501
    finally:
        client.app.dependency_overrides.pop(fast_router.get_fast_commands, None)


def test_windows_start_menu_listing(monkeypatch, tmp_path):
    from app.platform.windows import WindowsPlatform

    user = tmp_path / "R" / "Microsoft/Windows/Start Menu/Programs"
    (user / "Tools").mkdir(parents=True)
    (user / "Tools" / "App.lnk").write_bytes(b"")
    (user / "desktop.ini").write_bytes(b"")
    monkeypatch.setenv("APPDATA", str(tmp_path / "R"))
    monkeypatch.setenv("PROGRAMDATA", str(tmp_path / "missing"))
    assert WindowsPlatform().start_menu_shortcuts() == [user / "Tools" / "App.lnk"]
    assert isinstance(Platform().start_menu_shortcuts(), Unsupported)


def test_windows_store_app_listing(monkeypatch):
    import subprocess

    from app.platform import windows

    out = f"Notepad\t{NOTEPAD}\r\nB＆O Audio Control\tB_0123456789abc!App\r\n\r\nno tab here\r\n"
    calls = []

    def fake_run(args, **kwargs):
        calls.append(args)
        return subprocess.CompletedProcess(args, 0, stdout=out, stderr="")

    monkeypatch.setattr(windows.subprocess, "run", fake_run)
    apps = windows.WindowsPlatform().packaged_apps()
    assert apps == [("Notepad", NOTEPAD), ("B＆O Audio Control", "B_0123456789abc!App")]
    assert calls[0][0] == "powershell.exe" and "Get-StartApps" in calls[0][-1]

    def broken(args, **kwargs):
        raise subprocess.TimeoutExpired(args, 30)

    monkeypatch.setattr(windows.subprocess, "run", broken)
    assert windows.WindowsPlatform().packaged_apps() == []
    assert isinstance(Platform().packaged_apps(), Unsupported)
    assert isinstance(Platform().open_packaged_app(NOTEPAD), Unsupported)
