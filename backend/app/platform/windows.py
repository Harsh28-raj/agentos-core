"""Windows (ships first). P2.5: startup apps and battery health; later: autostart, OS updates, foreground app."""
from __future__ import annotations

import logging
import os
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from collections.abc import Iterable
from pathlib import Path

from app.platform.base import Platform, Unsupported

logger = logging.getLogger(__name__)

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
APPROVED_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"
APPROVED_FOLDER_KEY = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\StartupFolder"
POWERCFG_TIMEOUT_S = 30.0  # the report takes 1-5 s; a stuck WMI provider must not hang a health check
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class WindowsPlatform(Platform):
    name = "windows"

    def open_path(self, path: str) -> None:
        os.startfile(path)  # type: ignore[attr-defined]  # Windows only; the "open" verb of the file's default app

    def reveal_path(self, path: str) -> None:
        # One argument, no shell: explorer parses "/select,<path>" itself. Explorer's exit code is meaningless.
        subprocess.Popen(["explorer.exe", f"/select,{os.path.normpath(path)}"], close_fds=True)  # noqa: S603

    def startup_apps(self) -> list[str] | Unsupported:
        """Names of the apps that start at sign-in and are not disabled in Task Manager (Run keys + Startup folders)."""
        import winreg

        names: list[str] = []
        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            disabled = _disabled(hive, APPROVED_RUN_KEY)
            names += [n for n in _value_names(hive, RUN_KEY) if n not in disabled]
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
