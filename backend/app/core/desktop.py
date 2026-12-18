"""Desktop mode (ORBAVEL_MODE=desktop): the backend as a private local daemon (vision §4.1, D-1, D-5, D-18).

- Settings: ~/.orbavel/config.toml supplies defaults (environment variables still win). Secrets are never read
  from it: keys that look like secrets are ignored with a warning.
- Storage: SQLite in ~/.orbavel/data/orbavel.db unless DATABASE_URL is set (an install from before the rename keeps the
  name agentos.db, see app/platform/data_home.py).
- Secrets: LLM keys come from the OS keychain; JWT_SECRET_KEY and ENCRYPTION_KEY are generated on first start and
  kept there.
- Identity: one fixed local user. Every request needs the local token (also in the keychain), checked in
  `get_current_user`, so everything is still scoped by user.id. On top of that, requests must be addressed to
  localhost (Host-header check against DNS rebinding); the check never replaces the token.
"""
from __future__ import annotations

import logging
import os
import secrets
import tomllib
from collections.abc import Callable, Mapping, MutableMapping
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.core import brand
from app.core.settings_store import APP_TABLE
from app.platform.data_home import database_file

logger = logging.getLogger(__name__)

LOCAL_USER_EMAIL = "local@agentos.desktop"  # stored identity: never derived from brand.py (D-31)
LOCAL_TOKEN_SECRET = "local_token"
# environment variable -> keychain entry (looked up only when the variable is not set)
KEYCHAIN_SECRETS = {"GROQ_API_KEY": "groq_api_key", "TAVILY_API_KEY": "tavily_api_key",
                    "OPENAI_API_KEY": "openai_api_key", "ANTHROPIC_API_KEY": "anthropic_api_key",
                    "GOOGLE_CLIENT_SECRET": "google_client_secret"}  # Desktop app OAuth client (SPEC-P5.1b)
# settings that may name a place inside the data folder
_PATH_SETTINGS = ("DATABASE_URL", "UPLOAD_DIR", "EMBEDDING_CACHE_DIR")
# generated on first start if missing, then reused from the keychain
GENERATED_SECRETS = {"JWT_SECRET_KEY": "jwt_secret_key", "ENCRYPTION_KEY": "encryption_key"}
PROVIDERS = {"groq": "groq_api_key", "tavily": "tavily_api_key", "openai": "openai_api_key",
             "anthropic": "anthropic_api_key", "google": "google_client_secret"}
ALLOWED_HOSTS = {"localhost", "127.0.0.1", "::1"}
_SECRET_WORDS = ("KEY", "SECRET", "TOKEN", "PASSWORD")

_local_token: str | None = None


class DesktopSetupError(RuntimeError):
    """Desktop mode can't start safely (e.g. no OS keychain)."""


def _platform():
    from app.platform import current
    return current()


def toml_defaults(path: Path) -> tuple[dict[str, str], list[str]]:
    """Flat `name = value` settings from config.toml -> ({ENV_NAME: value}, [ignored secret-looking names])."""
    if not path.exists():
        return {}, []
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    values, ignored = {}, []
    for key, value in data.items():
        name = key.upper()
        if key == APP_TABLE and isinstance(value, dict):
            continue  # app settings (search folders, first run), read by settings_store, not environment variables
        if isinstance(value, dict | list):
            ignored.append(name)
        elif any(word in name for word in _SECRET_WORDS):
            ignored.append(name)  # secrets live in the keychain, never in plain-text config
        else:
            values[name] = str(value).lower() if isinstance(value, bool) else str(value)
    return values, ignored


def _generate(env_name: str) -> str:
    if env_name == "ENCRYPTION_KEY":
        from cryptography.fernet import Fernet
        return Fernet.generate_key().decode()
    return secrets.token_urlsafe(48)


def local_timezone() -> str | None:
    """The computer's own IANA zone (Windows' zone mapped by tzlocal), or None when it cannot be read."""
    try:
        from tzlocal import get_localzone_name

        name = get_localzone_name()
        ZoneInfo(name or "")
    except (ImportError, ZoneInfoNotFoundError, ValueError, OSError) as e:
        logger.warning(f"Cannot read the computer's timezone ({type(e).__name__}); using UTC")
        return None
    return name


def adopt_legacy_home(environ: Mapping[str, str] | None = None, platform=None) -> None:
    """Moves the data folder of an old product name to the new one (SPEC-P7.4). Called by app.core.config before
    `apply`, so nothing is open yet. Kept apart from `apply` because it changes the user's home directory."""
    environ = os.environ if environ is None else environ
    platform = platform or _platform()
    path = platform.config_file()
    try:
        settings = str(tomllib.loads(path.read_text(encoding="utf-8"))) if path.exists() else ""  # comments left out
    except (OSError, ValueError) as e:  # `apply` reads the same file next and reports the problem
        logger.warning("config.toml can't be read (%s), so the data folder was not moved", type(e).__name__)
        return
    platform.adopt_legacy_home([settings, *(environ.get(name, "") for name in _PATH_SETTINGS)])


def apply(environ: MutableMapping[str, str] | None = None, platform=None,
          local_zone: Callable[[], str | None] = local_timezone) -> None:
    """Prepares the environment for desktop mode. Called by app.core.config before it reads any setting."""
    environ = os.environ if environ is None else environ
    platform = platform or _platform()
    data_dir = platform.ensure_dirs()

    values, ignored = toml_defaults(platform.config_file())
    for name in ignored:
        logger.warning(f"config.toml: ignoring {name} (secrets go in the keychain: `{brand.NAME} keys set`; "
                       f"nested tables are not supported)")
    for name, value in values.items():
        environ.setdefault(name, value)
    environ.setdefault("DATABASE_URL", f"sqlite:///{database_file(data_dir).as_posix()}")
    environ.setdefault("UPLOAD_DIR", str(data_dir / "uploads"))
    environ.setdefault("EMBEDDING_CACHE_DIR", str(data_dir / "models"))
    if not environ.get("DEFAULT_TIMEZONE"):  # a desktop app lives where its computer is; Settings still wins
        zone = local_zone()
        if zone:
            environ["DEFAULT_TIMEZONE"] = zone

    for env_name, secret_name in KEYCHAIN_SECRETS.items():
        if not environ.get(env_name):
            value = platform.get_secret(secret_name)
            if isinstance(value, str) and value:
                environ[env_name] = value
    for env_name, secret_name in GENERATED_SECRETS.items():
        if environ.get(env_name):
            continue
        value = platform.get_secret(secret_name)
        if not isinstance(value, str) or not value:
            if value is not None:  # Unsupported: no keychain
                raise DesktopSetupError(f"Desktop mode needs the OS keychain: {value}")
            value = _generate(env_name)
            failed = platform.set_secret(secret_name, value)
            if failed is not None:
                raise DesktopSetupError(f"Desktop mode needs the OS keychain: {failed}")
        environ[env_name] = value


def local_token(platform=None) -> str:
    """The token every desktop request must carry. Created on first use and kept in the keychain."""
    global _local_token
    if _local_token:
        return _local_token
    platform = platform or _platform()
    token = platform.get_secret(LOCAL_TOKEN_SECRET)
    if not isinstance(token, str) or not token:
        if token is not None:
            raise DesktopSetupError(f"Desktop mode needs the OS keychain: {token}")
        token = secrets.token_urlsafe(32)
        failed = platform.set_secret(LOCAL_TOKEN_SECRET, token)
        if failed is not None:
            raise DesktopSetupError(f"Desktop mode needs the OS keychain: {failed}")
    _local_token = token
    return token


def token_matches(presented: str) -> bool:
    return secrets.compare_digest(presented.encode(), local_token().encode())


def host_allowed(host_header: str) -> bool:
    """True only for requests addressed to this machine (`localhost:10000`, `127.0.0.1`, `[::1]:10000`)."""
    host = (host_header or "").strip().lower()
    if host.startswith("["):  # [::1]:port
        host = host[1:].split("]", 1)[0]
    elif host.count(":") == 1:
        host = host.split(":", 1)[0]
    return host in ALLOWED_HOSTS
