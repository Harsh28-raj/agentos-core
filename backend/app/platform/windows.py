"""Windows (ships first). P2.5: startup apps and battery health; P4.5: open/reveal; P6.4: foreground window, idle."""
from __future__ import annotations

import logging
import os
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from collections.abc import Iterable
from pathlib import Path

from app.core import brand
from app.platform.base import ForegroundWindow, Platform, Unsupported
from app.platform.sandbox import SandboxResult, SandboxRun

logger = logging.getLogger(__name__)

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
APPROVED_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"
APPROVED_FOLDER_KEY = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\StartupFolder"
# 32-bit apps on 64-bit Windows register in the WOW6432Node view; Task Manager keeps their on/off flag in Run32
RUN32_KEY = r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Run"
APPROVED_RUN32_KEY = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run32"
STORE_APPS_TIMEOUT_S = 30.0  # Get-StartApps takes 1-4 s; it runs in the background at app start
# Store (packaged) apps have no .lnk; Get-StartApps lists them with an AppUserModelID containing "!". UTF-8 out for names
# like "B＆O Audio Control"; one "name<TAB>id" per line.
_STORE_APPS_SCRIPT = ("[Console]::OutputEncoding = [Text.Encoding]::UTF8; Get-StartApps | Where-Object AppID -like '*!*' "
                      "| ForEach-Object { $_.Name + [char]9 + $_.AppID }")
POWERCFG_TIMEOUT_S = 30.0  # the report takes 1-5 s; a stuck WMI provider must not hang a health check
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class WindowsPlatform(Platform):
    name = "windows"

    def has_code_sandbox(self) -> bool:
        return True

    def run_sandboxed(self, run: SandboxRun) -> SandboxResult:
        from app.platform import win_sandbox  # ctypes setup only when code actually runs

        return win_sandbox.run(run)

    def remove_code_sandbox(self) -> bool:
        from app.platform import win_sandbox

        return any([win_sandbox.delete_profile(name) for name in win_sandbox.ALL_PROFILE_NAMES])

    def foreground_window(self) -> ForegroundWindow | None:
        import ctypes
        from ctypes import wintypes

        import psutil

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return None  # the desktop, a locked screen or a window that is closing
        length = user32.GetWindowTextLengthW(hwnd)
        buffer = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buffer, length + 1)
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        try:
            app = psutil.Process(pid.value).name()
        except (psutil.Error, ValueError):
            app = "unknown"  # an elevated or exiting process
        return ForegroundWindow(app, buffer.value)

    def idle_seconds(self) -> float:
        import ctypes
        from ctypes import wintypes

        class LastInputInfo(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

        info = LastInputInfo(ctypes.sizeof(LastInputInfo), 0)
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        if not user32.GetLastInputInfo(ctypes.byref(info)):
            return 0.0
        kernel32.GetTickCount.restype = wintypes.DWORD
        return ((kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF) / 1000.0  # both wrap every 49.7 days

    def start_menu_shortcuts(self) -> list[Path]:
        """`.lnk` / `.url` files in the user's Start Menu, then the machine-wide one (the user's copy wins)."""
        roots = [(os.environ.get("APPDATA"), "Microsoft/Windows/Start Menu/Programs"),
                 (os.environ.get("PROGRAMDATA"), "Microsoft/Windows/Start Menu/Programs")]
        found: list[Path] = []
        for base, rel in roots:
            folder = Path(base) / rel if base else None
            if folder and folder.is_dir():
                found += sorted(p for p in folder.rglob("*") if p.suffix.lower() in {".lnk", ".url"})
        return found

    def packaged_apps(self) -> list[tuple[str, str]]:
        """Store apps in the Start Menu (Notepad, Calculator, Settings…) as (name, AppUserModelID); [] if the listing
        fails (the shortcuts still work)."""
        try:
            done = subprocess.run(  # noqa: S603 - fixed command, no user input
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _STORE_APPS_SCRIPT],
                capture_output=True, encoding="utf-8", errors="replace", timeout=STORE_APPS_TIMEOUT_S,
                creationflags=_NO_WINDOW, check=False)
        except (OSError, subprocess.SubprocessError) as e:
            logger.warning("Could not list Store apps: %s", e)
            return []
        return [(name, aumid.strip()) for name, _, aumid in
                (line.partition("\t") for line in done.stdout.splitlines()) if aumid.strip()]

    def open_packaged_app(self, aumid: str) -> None:
        # shell:AppsFolder\<AppUserModelID> is how the Start Menu launches a Store app; a new explorer.exe comes to the front
        subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{aumid}"], close_fds=True)  # noqa: S603

    def shell_data_dirs(self) -> list[Path]:
        """Tauri keeps its WebView data under the bundle identifier in both AppData folders (SPEC-P7.2);
        old identifiers included, so `wipe` leaves nothing of an install from before a rename."""
        roots = (os.environ.get("LOCALAPPDATA"), os.environ.get("APPDATA"))
        identifiers = (brand.APP_IDENTIFIER, *brand.LEGACY_APP_IDENTIFIERS)
        return [Path(root) / identifier for identifier in identifiers for root in roots if root]

    def open_path(self, path: str) -> None:
        if os.path.isdir(path):
            # os.startfile hands a folder to the running Explorer, whose window then opens behind the app (Windows
            # gives a background process no right to take the foreground). A new explorer.exe comes to the front.
            subprocess.Popen(["explorer.exe", os.path.normpath(path)], close_fds=True)  # noqa: S603
            return
        os.startfile(path)  # type: ignore[attr-defined]  # Windows only; the "open" verb of the file's default app

    def open_url(self, url: str) -> None:
        os.startfile(url)  # type: ignore[attr-defined]  # the default browser; callers allow only known https URLs

    def reveal_path(self, path: str) -> None:
        # One argument, no shell: explorer parses "/select,<path>" itself. Explorer's exit code is meaningless.
        subprocess.Popen(["explorer.exe", f"/select,{os.path.normpath(path)}"], close_fds=True)  # noqa: S603

    def startup_apps(self) -> list[str] | Unsupported:
        """Names of the apps that start at sign-in and are not disabled in Task Manager (Run keys, 32-bit included, +
        Startup folders)."""
        import winreg

        names: list[str] = []
        run_keys = ((winreg.HKEY_CURRENT_USER, RUN_KEY, APPROVED_RUN_KEY),
                    (winreg.HKEY_LOCAL_MACHINE, RUN_KEY, APPROVED_RUN_KEY),
                    (winreg.HKEY_LOCAL_MACHINE, RUN32_KEY, APPROVED_RUN32_KEY))
        for hive, run_key, approved_key in run_keys:
            disabled = _disabled(hive, approved_key)
            names += [n for n in _value_names(hive, run_key) if n not in disabled]
        disabled_files = _disabled(winreg.HKEY_CURRENT_USER, APPROVED_FOLDER_KEY) | _disabled(
            winreg.HKEY_LOCAL_MACHINE, APPROVED_FOLDER_KEY)
        for folder in _startup_folders():
            names += [p.stem for p in _files(folder) if p.name not in disabled_files and p.name != "desktop.ini"]
        return sorted(set(names), key=str.lower)

    def battery_health(self) -> float | Unsupported:
        """Full-charge capacity as a percentage of design capacity, from `powercfg /batteryreport`."""
        with tempfile.TemporaryDirectory(prefix="battery-") as tmp:
            out = Path(tmp) / "report.xml"
            try:
                subprocess.run(["powercfg", "/batteryreport", "/xml", "/output", str(out)], capture_output=True,
                               timeout=POWERCFG_TIMEOUT_S, check=True, creationflags=_NO_WINDOW)
                text = out.read_text(encoding="utf-8", errors="replace")
            except (OSError, subprocess.SubprocessError) as e:
                logger.info("battery report unavailable: %s", type(e).__name__)
                return Unsupported("battery health", self.name)
        health = parse_battery_report(text)
        return health if health is not None else Unsupported("battery health (no battery)", self.name)


def parse_battery_report(xml_text: str) -> float | None:
    """Sums FullChargeCapacity / DesignCapacity over all batteries; None when there is no usable battery."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return None
    design = full = 0
    for battery in root.iter():
        if _local(battery.tag) != "Battery":
            continue
        values = {_local(child.tag): (child.text or "").strip() for child in battery}
        try:
            design += int(values.get("DesignCapacity", "0"))
            full += int(values.get("FullChargeCapacity", "0"))
        except ValueError:
            continue
    if design <= 0:
        return None
    return round(100.0 * full / design, 1)


def is_disabled_flag(data: bytes) -> bool:
    """StartupApproved values: the first byte is even (0x02/0x06) when enabled, odd (0x03/0x07) when disabled."""
    return bool(data) and data[0] & 1 == 1


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _value_names(hive: int, key: str) -> list[str]:
    import winreg

    try:
        with winreg.OpenKey(hive, key) as handle:
            count = winreg.QueryInfoKey(handle)[1]
            return [winreg.EnumValue(handle, i)[0] for i in range(count)]
    except OSError:
        return []


def _disabled(hive: int, key: str) -> set[str]:
    import winreg

    try:
        with winreg.OpenKey(hive, key) as handle:
            count = winreg.QueryInfoKey(handle)[1]
            entries = [winreg.EnumValue(handle, i) for i in range(count)]
    except OSError:
        return set()
    return {name for name, data, _kind in entries if isinstance(data, bytes) and is_disabled_flag(data)}


def _startup_folders() -> list[Path]:
    roots = [(os.environ.get("APPDATA"), "Microsoft/Windows/Start Menu/Programs/Startup"),
             (os.environ.get("PROGRAMDATA"), "Microsoft/Windows/Start Menu/Programs/StartUp")]
    return [Path(base) / rel for base, rel in roots if base]


def _files(folder: Path) -> Iterable[Path]:
    try:
        return [p for p in folder.iterdir() if p.is_file()]
    except OSError:
        return []
