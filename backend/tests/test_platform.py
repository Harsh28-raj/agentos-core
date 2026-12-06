"""The platform layer (app/platform): per-OS selection, AgentOS folders, keychain, Unsupported results."""
import re
import sys
from pathlib import Path

import keyring
import pytest
from keyring.backend import KeyringBackend
from keyring.backends.fail import Keyring as NoKeyring
from keyring.errors import PasswordDeleteError

from app.platform import Platform, Unsupported, current, for_os
from app.platform.linux import LinuxPlatform
from app.platform.macos import MacOSPlatform
from app.platform.windows import WindowsPlatform

APP = Path(__file__).resolve().parents[1] / "app"


class MemoryKeyring(KeyringBackend):
    """In-memory keychain so tests never touch the real OS keychain."""
    priority = 1

    def __init__(self):
        super().__init__()
        self.store = {}

    def get_password(self, service, username):
        return self.store.get((service, username))

    def set_password(self, service, username, password):
        self.store[(service, username)] = password

    def delete_password(self, service, username):
        if (service, username) not in self.store:
            raise PasswordDeleteError("not found")
        del self.store[(service, username)]


@pytest.fixture
def memory_keyring():
    previous = keyring.get_keyring()
    backend = MemoryKeyring()
    keyring.set_keyring(backend)
    yield backend
    keyring.set_keyring(previous)


def test_each_os_gets_its_own_implementation():
    assert isinstance(for_os("win32"), WindowsPlatform)
    assert isinstance(for_os("darwin"), MacOSPlatform)
    assert isinstance(for_os("linux"), LinuxPlatform)
    assert type(for_os("sunos5")) is Platform
    assert current() is current()  # cached


def test_agentos_folders_live_in_the_home_directory(monkeypatch, tmp_path):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    p = current()
    assert p.home_dir() == tmp_path / ".agentos"
    assert p.data_dir() == tmp_path / ".agentos" / "data"
    assert p.config_file() == tmp_path / ".agentos" / "config.toml"
    assert p.ensure_dirs() == tmp_path / ".agentos" / "data" and p.data_dir().is_dir()
    if sys.platform != "win32":
        assert (p.home_dir().stat().st_mode & 0o777) == 0o700


def test_keychain_round_trip(memory_keyring):
    p = current()
    assert p.get_secret("groq_api_key") is None
    assert p.set_secret("groq_api_key", "gsk_test") is None
    assert p.get_secret("groq_api_key") == "gsk_test"
    assert memory_keyring.store == {("agentos", "groq_api_key"): "gsk_test"}  # namespaced under "agentos"
    assert p.delete_secret("groq_api_key") is None
    assert p.delete_secret("groq_api_key") is None  # deleting twice is fine
    assert p.get_secret("groq_api_key") is None


def test_no_keychain_backend_is_unsupported_not_a_crash():
    previous = keyring.get_keyring()
    keyring.set_keyring(NoKeyring())  # e.g. headless Linux without Secret Service
    try:
        result = current().get_secret("x")
        assert isinstance(result, Unsupported) and not result and result.feature == "keychain"
        assert isinstance(current().set_secret("x", "y"), Unsupported)
    finally:
        keyring.set_keyring(previous)


def test_unimplemented_features_return_unsupported():
    for result in (current().foreground_app(), current().pending_os_updates(),
                   current().enable_autostart(["agentos", "serve"])):
        assert isinstance(result, Unsupported) and not result
        assert current().name in str(result)
    base = Platform()  # startup apps and battery health exist on Windows (SPEC-P2.5), not in the base class
    for result in (base.battery_health(), base.startup_apps()):
        assert isinstance(result, Unsupported) and not result


def test_os_specific_modules_are_only_imported_inside_app_platform():
    """Vision rule: all OS-specific code goes in platform/. Features must call app.platform instead."""
    forbidden = re.compile(r"^\s*(import|from)\s+(winreg|win32\w*|pywintypes|wmi|AppKit|Foundation|objc|Quartz|"
                           r"dbus|Xlib|ctypes\.windll)\b", re.MULTILINE)
    offenders = [str(f.relative_to(APP)) for f in APP.rglob("*.py")
                 if "platform" not in f.relative_to(APP).parts and forbidden.search(f.read_text(encoding="utf-8"))]
    assert offenders == []
