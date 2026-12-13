"""Desktop settings: `config.toml` values and keychain key status (SPEC-P1.6).

- A fixed registry of settings (`SETTINGS`): adding a setting is one entry. Env-mapped settings are flat keys that
  `desktop.apply()` loads at startup (so changing them needs a backend restart); app settings live in the `[app]`
  table, which `apply()` ignores, and take effect immediately.
- Writes are atomic (temp file + `os.replace`) and keep keys this module doesn't know. Comments are not kept.
- Secrets never touch the file: provider keys go to the OS keychain through an injected `Platform`.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
import tomllib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.extensions.manifest import validate_extension_id

APP_TABLE = "app"
MAX_KEY_LENGTH = 512
MAX_SEARCH_FOLDERS = 50
MAX_DISABLED_EXTENSIONS = 200
_SECRET_WORDS = ("KEY", "SECRET", "TOKEN", "PASSWORD")


class SettingError(ValueError):
    """A value a setting doesn't accept; the message is shown to the user next to the field."""


class KeychainUnavailable(RuntimeError):
    """The OS keychain can't be used (no backend on this OS)."""


def _text(max_len: int) -> Callable[[Any], str]:
    def parse(value: Any) -> str:
        if not isinstance(value, str) or not value.strip() or len(value.strip()) > max_len:
            raise SettingError(f"must be text of 1-{max_len} characters")
        return value.strip()
    return parse


def _timezone(value: Any) -> str:
    name = _text(64)(value)
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        raise SettingError(f"{name!r} is not a known timezone (e.g. Europe/Berlin, Asia/Kolkata)") from None
    return name


def _non_negative(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or value < 0:
        raise SettingError("must be a number of 0 or more (0 turns it off)")
    return float(value)


def _boolean(value: Any) -> bool:
    if not isinstance(value, bool):
        raise SettingError("must be true or false")
    return value


def _folders(value: Any) -> list[str]:
    if not isinstance(value, list) or len(value) > MAX_SEARCH_FOLDERS:
        raise SettingError(f"must be a list of up to {MAX_SEARCH_FOLDERS} folders")
    folders: list[str] = []
    for item in value:
        path = Path(_text(1024)(item))
        if not path.is_absolute() or not path.is_dir():
            raise SettingError(f"{item!r} is not an existing folder (use a full path)")
        resolved = str(path.resolve())
        if resolved not in folders:
            folders.append(resolved)
    return folders


def _extension_ids(value: Any) -> list[str]:
    if not isinstance(value, list) or len(value) > MAX_DISABLED_EXTENSIONS:
        raise SettingError(f"must be a list of up to {MAX_DISABLED_EXTENSIONS} extension ids")
    ids: list[str] = []
    for item in value:
        if not isinstance(item, str):
            raise SettingError("must be a list of extension ids")
        try:
            validate_extension_id(item)
        except ValueError as e:
            raise SettingError(str(e)) from None
        if item not in ids:
            ids.append(item)
    return ids


_GOOGLE_CLIENT_ID = re.compile(r"^[A-Za-z0-9-]{1,100}\.apps\.googleusercontent\.com$")


def _google_client_id(value: Any) -> str:
    """A "Desktop app" OAuth client id from Google Cloud (SPEC-P5.1b); its secret goes in the keychain."""
    text = _text(200)(value).strip()
    if not _GOOGLE_CLIENT_ID.match(text):
        raise SettingError("must be a Google OAuth client id ending in .apps.googleusercontent.com")
    return text


@dataclass(frozen=True, slots=True)
class Setting:
    key: str
    parse: Callable[[Any], Any]
    env: str | None = None  # read by desktop.apply() at startup → changing it needs a restart
    default: Any = None  # only for app settings; env settings show the running value instead

    @property
    def restart_required(self) -> bool:
        return self.env is not None


SETTINGS: tuple[Setting, ...] = (
    Setting("groq_model", _text(200), env="GROQ_MODEL"),
    Setting("default_timezone", _timezone, env="DEFAULT_TIMEZONE"),
    Setting("usage_budget_weekly_usd", _non_negative, env="USAGE_BUDGET_WEEKLY_USD"),
    Setting("usage_budget_monthly_usd", _non_negative, env="USAGE_BUDGET_MONTHLY_USD"),
    Setting("scheduler_enabled", _boolean, env="SCHEDULER_ENABLED"),
    Setting("google_client_id", _google_client_id, env="GOOGLE_CLIENT_ID"),
    Setting("search_folders", _folders, default=[]),
    Setting("disabled_extensions", _extension_ids, default=[]),  # written by the Extensions page (SPEC-P2.6)
)
FIRST_RUN_KEY = "first_run_complete"
_BY_KEY = {setting.key: setting for setting in SETTINGS}


def read_file(path: Path) -> dict[str, Any]:
    """The whole config.toml as a dict ({} when it doesn't exist)."""
    if not path.exists():
        return {}
    return tomllib.loads(path.read_text(encoding="utf-8"))


def values(path: Path) -> dict[str, Any]:
    """Every registered setting explicitly set in config.toml (unset ones are absent)."""
    data = read_file(path)
    app = data.get(APP_TABLE, {}) if isinstance(data.get(APP_TABLE), dict) else {}
    out = {}
    for setting in SETTINGS:
        source = data if setting.env else app
        if setting.key in source:
            out[setting.key] = source[setting.key]
    return out


def first_run_complete(path: Path) -> bool:
    app = read_file(path).get(APP_TABLE, {})
    return isinstance(app, dict) and app.get(FIRST_RUN_KEY) is True


def effective(path: Path, running: Mapping[str, Any]) -> dict[str, Any]:
    """What applies now: env settings from the running config (`running` maps ENV name → value), app settings
    from the file or their default."""
    current = values(path)
    return {s.key: running.get(s.env) if s.env else current.get(s.key, s.default) for s in SETTINGS}


def app_setting(path: Path, key: str) -> Any:
    """One app setting from config.toml, validated; its default when unset or invalid (a hand-edited file must not
    stop the app from starting)."""
    setting = _BY_KEY[key]
    raw = values(path).get(key)
    if raw is None:
        return setting.default
    try:
        return setting.parse(raw)
    except SettingError:
        return setting.default


def update(path: Path, changes: Mapping[str, Any]) -> bool:
    """Validates and writes `changes` ({key: value, or None to reset}). Returns whether a restart is needed.
    Raises SettingError (with `.key`) on the first bad value; nothing is written then."""
    data = read_file(path)
    app = dict(data.get(APP_TABLE, {})) if isinstance(data.get(APP_TABLE), dict) else {}
    restart = False
    for key, raw in changes.items():
        setting = _BY_KEY.get(key)
        if setting is None:
            raise _keyed(SettingError("is not a setting"), key)
        target = data if setting.env else app
        if raw is None:
            target.pop(key, None)
        else:
            try:
                target[key] = setting.parse(raw)
            except SettingError as e:
                raise _keyed(e, key) from None
        restart = restart or setting.restart_required
    _write(path, data, app)
    return restart


def mark_first_run_complete(path: Path) -> None:
    data = read_file(path)
    app = dict(data.get(APP_TABLE, {})) if isinstance(data.get(APP_TABLE), dict) else {}
    app[FIRST_RUN_KEY] = True
    _write(path, data, app)


def _keyed(error: SettingError, key: str) -> SettingError:
    error.key = key  # type: ignore[attr-defined]
    return error


def _write(path: Path, data: dict[str, Any], app: dict[str, Any]) -> None:
    data = {k: v for k, v in data.items() if k != APP_TABLE}
    if app:
        data[APP_TABLE] = app
    text = toml_dumps(data)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".config-", suffix=".toml", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def toml_dumps(data: Mapping[str, Any]) -> str:
    """TOML for flat scalars / string lists plus one level of tables (all config.toml needs). JSON string escaping
    is valid TOML basic-string escaping."""
    lines: list[str] = []
    tables = []
    for key, value in data.items():
        if isinstance(value, dict):
            tables.append((key, value))
        else:
            lines.append(f"{key} = {_toml_value(key, value)}")
    for name, table in tables:
        lines.append(f"\n[{name}]")
        lines.extend(f"{key} = {_toml_value(key, value)}" for key, value in table.items())
    return "\n".join(lines).lstrip("\n") + "\n"


def _toml_value(key: str, value: Any) -> str:
    if any(word in key.upper() for word in _SECRET_WORDS):
        raise SettingError(f"{key}: secrets belong in the keychain, not config.toml")
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return repr(value)
    if isinstance(value, str):
        return json.dumps(value)
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return "[" + ", ".join(json.dumps(item) for item in value) + "]"
    raise SettingError(f"{key}: unsupported value type {type(value).__name__}")


# --- provider keys (OS keychain) ---

def key_status(platform: Any, providers: Mapping[str, str]) -> dict[str, str]:
    """{provider: "set" | "not_set" | "unavailable"}. Values are never returned."""
    from app.platform import Unsupported

    out = {}
    for provider, secret in providers.items():
        value = platform.get_secret(secret)
        out[provider] = "unavailable" if isinstance(value, Unsupported) else ("set" if value else "not_set")
    return out


def set_key(platform: Any, secret_name: str, value: str) -> None:
    value = value.strip()
    if not value or len(value) > MAX_KEY_LENGTH:
        raise SettingError(f"must be 1-{MAX_KEY_LENGTH} characters")
    if platform.set_secret(secret_name, value) is not None:
        raise KeychainUnavailable("The OS keychain is not available")


def delete_key(platform: Any, secret_name: str) -> None:
    if platform.delete_secret(secret_name) is not None:
        raise KeychainUnavailable("The OS keychain is not available")
