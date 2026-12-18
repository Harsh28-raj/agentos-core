"""The platform layer: every OS-specific call goes through `Platform` (docs/AGENTOS_VISION.md §4.1.8, §4.2).

Features never call Windows/macOS/Linux APIs directly. They call `current()` (app/platform/__init__.py) and get
the implementation for this OS. Anything an OS doesn't support yet returns an `Unsupported` value instead of
raising, so a segment can show "not available on this OS" rather than crash.

v0.1 (this skeleton): Orbavel folders and the OS keychain. Later releases fill in the per-OS methods below
(v0.3 Windows, v1.2 macOS, v1.3 Linux).
"""
from __future__ import annotations

import logging
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from app.core import brand
from app.platform import data_home
from app.platform.sandbox import SandboxResult, SandboxRun

logger = logging.getLogger(__name__)

KEYCHAIN_SERVICE = brand.KEYCHAIN_SERVICE


@dataclass(frozen=True)
class Unsupported:
    """Returned (never raised) when this OS can't do something yet. Falsy, so `if not result:` works."""
    feature: str
    os: str
    reason: str = "not implemented on this OS yet"

    def __bool__(self) -> bool:
        return False


@dataclass(frozen=True, slots=True)
class ForegroundWindow:
    """The window the user is looking at: its process name (e.g. `chrome.exe`) and its title (SPEC-P6.4: callers
    hash the title; it is never stored)."""
    app: str
    title: str

    def __str__(self) -> str:
        return f"{self.feature} is not available on {self.os}: {self.reason}"


class Platform:
    """Default behaviour shared by every OS. Subclasses override what their OS can do."""

    name = "unknown"

    # --- App folders: ~/.<name>/ on every OS (vision §4.1.9; name from app/core/brand.py, D-31) ---------------
    def home_dir(self) -> Path:
        """~/.<name>, or the old-named folder while its data has not been moved (SPEC-P7.4)."""
        return data_home.current_home(Path.home())

    def adopt_legacy_home(self, settings: Iterable[str] = ()) -> Path:
        """Once per start, before anything is opened: moves the data folder of an old product name to the new one."""
        return data_home.adopt_legacy_home(Path.home(), settings)

    def data_homes(self) -> list[Path]:
        """Every existing data folder, old names included (`wipe` deletes them all). Derived from `home_dir()`, so a
        platform with another root never reaches the real home directory."""
        home = self.home_dir()
        root = home.parent
        found = [path for path in (home, root / brand.HOME_DIRNAME) if path.exists()]
        return list(dict.fromkeys([*found, *data_home.legacy_homes(root)]))

    def data_dir(self) -> Path:
        return self.home_dir() / "data"

    def config_file(self) -> Path:
        return self.home_dir() / "config.toml"

    def ensure_dirs(self) -> Path:
        """Creates ~/.<name>/data (user-only permissions where the OS supports it) and returns the data dir."""
        data = self.data_dir()
        data.mkdir(parents=True, exist_ok=True)
        if sys.platform != "win32":  # on Windows the profile folder is already private to the user
            self.home_dir().chmod(0o700)
        return data

    # --- OS keychain (Credential Manager / Keychain / Secret Service) via `keyring` ---------------------------
    # After a rename, entries of the old service are still read (and copied forward) and deleted (SPEC-P7.4).
    def get_secret(self, name: str) -> str | None | Unsupported:
        keyring = self._keyring()
        if isinstance(keyring, Unsupported):
            return keyring
        try:
            value = keyring.get_password(KEYCHAIN_SERVICE, name)
            if value is not None:
                return value
            # A failure here must not look like "nothing stored": the caller would generate a new encryption key.
            value = next((v for service in brand.LEGACY_KEYCHAIN_SERVICES
                          if (v := keyring.get_password(service, name)) is not None), None)
        except Exception as e:  # no backend (e.g. headless Linux without Secret Service), locked keychain, ...
            return Unsupported("keychain", self.name, str(e) or type(e).__name__)
        if value is not None and self.set_secret(name, value) is not None:
            logger.warning("Keychain entry %s could not be copied to the new name; the old entry stays in use", name)
        return value

    def set_secret(self, name: str, value: str) -> None | Unsupported:
        keyring = self._keyring()
        if isinstance(keyring, Unsupported):
            return keyring
        try:
            keyring.set_password(KEYCHAIN_SERVICE, name, value)
        except Exception as e:
            return Unsupported("keychain", self.name, str(e) or type(e).__name__)
        return None

    def delete_secret(self, name: str) -> None | Unsupported:
        keyring = self._keyring()
        if isinstance(keyring, Unsupported):
            return keyring
        # The old service first: if that fails, the current entry is still there and the error is reported, instead of
        # the old value coming back on the next read.
        for service in (*brand.LEGACY_KEYCHAIN_SERVICES, KEYCHAIN_SERVICE):
            try:
                keyring.delete_password(service, name)
            except Exception as e:
                if type(e).__name__ != "PasswordDeleteError":  # that one means nothing stored: already deleted
                    return Unsupported("keychain", self.name, str(e) or type(e).__name__)
        return None

    def _keyring(self):
        try:
            import keyring
        except ImportError as e:
            return Unsupported("keychain", self.name, f"keyring is not installed ({e})")
        return keyring

    # --- Filled in by later releases (vision §4.2 table) -----------------------------------------------------
    def enable_autostart(self, command: list[str]) -> None | Unsupported:  # v0.3 Windows
        return Unsupported("autostart", self.name)

    def startup_apps(self) -> list[str] | Unsupported:  # v0.3 Windows
        return Unsupported("startup apps", self.name)

    def pending_os_updates(self) -> int | Unsupported:  # v0.3 Windows
        return Unsupported("OS update check", self.name)

    def foreground_window(self) -> ForegroundWindow | None | Unsupported:  # Windows (SPEC-P6.4); None = no window
        return Unsupported("foreground app", self.name)

    def idle_seconds(self) -> float | Unsupported:  # Windows: seconds since the last keyboard or mouse input
        return Unsupported("idle time", self.name)

    def start_menu_shortcuts(self) -> list[Path] | Unsupported:  # Windows: apps for "open <app>" (SPEC-P6.3)
        return Unsupported("start_menu_shortcuts", self.name)

    def packaged_apps(self) -> list[tuple[str, str]] | Unsupported:  # Windows: Store apps as (name, AppUserModelID)
        return Unsupported("packaged apps", self.name)

    def open_packaged_app(self, aumid: str) -> None | Unsupported:  # Windows: callers pass only a listed, checked id
        return Unsupported("opening packaged apps", self.name)

    def shell_data_dirs(self) -> list[Path]:  # the desktop shell's own folders (WebView data); `wipe` removes them
        return []

    def battery_health(self) -> float | Unsupported:  # v0.4 Windows: full-charge / design capacity
        return Unsupported("battery health", self.name)

    # --- Opening search results (SPEC-P4.5); callers check the path first -------------------------------------
    def open_path(self, path: str) -> None | Unsupported:
        """Opens a document with its default app (never called for programs or scripts)."""
        return Unsupported("opening files", self.name)

    def open_url(self, url: str) -> None | Unsupported:
        """Opens a web address in the default browser (callers check the address first, SPEC-P5.1b)."""
        return Unsupported("opening web pages", self.name)

    def reveal_path(self, path: str) -> None | Unsupported:
        """Shows the file selected in the OS file manager."""
        return Unsupported("showing files in their folder", self.name)

    # --- Code sandbox (SPEC-P3.4) ------------------------------------------------------------------------------
    def has_code_sandbox(self) -> bool:
        """True when `run_sandboxed` can run code here; checked before preparing anything for a run."""
        return False

    def run_sandboxed(self, run: SandboxRun) -> SandboxResult | Unsupported:
        """Runs untrusted code with no network and no access outside `run.workdir`. Raises `SandboxError` when a
        supported sandbox fails to start."""
        return Unsupported("code sandbox", self.name)

    def remove_code_sandbox(self) -> bool | Unsupported:
        """Deletes the OS state the code sandbox created (for `wipe`, SPEC-P7.2b). True = deleted, False = none.
        Raises `OSError` when it exists but can't be deleted."""
        return Unsupported("code sandbox", self.name)
