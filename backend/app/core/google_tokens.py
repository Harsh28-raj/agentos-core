"""Where a user's Google OAuth tokens live (SPEC-P5.1): the OS keychain in desktop mode, `user_tokens` on a server.

Both stores are blocking (call them from threads). Token values never go into logs or error messages.
"""
from __future__ import annotations

import json
import logging
from collections.abc import Callable, Mapping
from typing import Any, Protocol

from app.platform import Platform, Unsupported

logger = logging.getLogger(__name__)

SERVICE = "google"
KEYCHAIN_PREFIX = "google_token."
KEPT_FIELDS = ("refresh_token", "scopes", "token", "expiry")  # user secrets; client id/secret come from config
REFRESHABLE = ("token", "expiry")  # dropped first when the entry would be too long (a refresh gets new ones)
MAX_KEYCHAIN_CHARS = 1200  # Windows Credential Manager: 2,560-byte blob, UTF-16 → 1,280 characters


class TokenStoreUnavailable(RuntimeError):
    """The storage can't be used (no database configured, keychain unavailable)."""


class GoogleTokenStore(Protocol):
    def load(self, user_id: str) -> dict[str, Any] | None: ...
    def save(self, user_id: str, info: Mapping[str, Any]) -> None: ...
    def delete(self, user_id: str) -> None: ...
    def exists(self, user_id: str) -> bool: ...


def keychain_key(user_id: str) -> str:
    return f"{KEYCHAIN_PREFIX}{user_id}"


class DatabaseTokenStore:
    """Server mode (and the source of the desktop migration): one Fernet-encrypted `user_tokens` row per user."""

    def __init__(self, session_factory: Callable[[], Any] | None, *,
                 encrypt: Callable[[dict], str] | None = None, decrypt: Callable[[str], dict] | None = None) -> None:
        from app.core.security import decrypt_token, encrypt_token

        self._sessions = session_factory
        self._encrypt, self._decrypt = encrypt or encrypt_token, decrypt or decrypt_token

    def _session(self):
        if not self._sessions:
            raise TokenStoreUnavailable("Database connection not configured.")
        return self._sessions()

    def _row(self, session, user_id: str):
        from app.db.models import UserToken

        return session.query(UserToken).filter_by(user_id=str(user_id), service_name=SERVICE).first()

    def load(self, user_id: str) -> dict[str, Any] | None:
        with self._session() as session:
            row = self._row(session, user_id)
            return self._decrypt(row.encrypted_data) if row else None

    def save(self, user_id: str, info: Mapping[str, Any]) -> None:
        from app.db.models import UserToken

        encrypted = self._encrypt(dict(info))
        with self._session() as session:
            row = self._row(session, user_id)
            if row:
                row.encrypted_data = encrypted
            else:
                session.add(UserToken(user_id=str(user_id), service_name=SERVICE, encrypted_data=encrypted))
            session.commit()

    def delete(self, user_id: str) -> None:
        with self._session() as session:
            row = self._row(session, user_id)
            if row:
                session.delete(row)
                session.commit()

    def exists(self, user_id: str) -> bool:
        with self._session() as session:
            return self._row(session, user_id) is not None


class KeychainTokenStore:
    """Desktop mode: entry `google_token.<user id>` with the user's tokens only; `legacy` rows migrate on first load."""

    def __init__(self, platform: Platform, client: Mapping[str, str], legacy: GoogleTokenStore | None = None) -> None:
        self._platform, self._client, self._legacy = platform, dict(client), legacy

    def load(self, user_id: str) -> dict[str, Any] | None:
        raw = self._platform.get_secret(keychain_key(user_id))
        if isinstance(raw, Unsupported):
            raise TokenStoreUnavailable(f"The OS keychain is not available: {raw.reason}")
        if raw:
            try:
                return {**json.loads(raw), **self._client}
            except json.JSONDecodeError:
                logger.warning("Google token entry in the keychain is damaged; reconnect Google")
                return None
        return self._migrate(user_id)

    def save(self, user_id: str, info: Mapping[str, Any]) -> None:
        failed = self._platform.set_secret(keychain_key(user_id), compact(info))
        if failed is not None:
            raise TokenStoreUnavailable(f"The OS keychain is not available: {failed.reason}")

    def delete(self, user_id: str) -> None:
        failed = self._platform.delete_secret(keychain_key(user_id))
        if failed is not None:
            raise TokenStoreUnavailable(f"The OS keychain is not available: {failed.reason}")
        if self._legacy:
            self._legacy.delete(user_id)

    def exists(self, user_id: str) -> bool:
        raw = self._platform.get_secret(keychain_key(user_id))
        if isinstance(raw, str) and raw:
            return True
        return bool(self._legacy and self._legacy.exists(user_id))

    def _migrate(self, user_id: str) -> dict[str, Any] | None:
        info = self._legacy.load(user_id) if self._legacy else None
        if info is None:
            return None
        self.save(user_id, info)          # raises if the keychain refuses: the row then stays
        self._legacy.delete(user_id)      # type: ignore[union-attr]
        logger.info("Moved the Google tokens from the database to the OS keychain")
        return {**json.loads(compact(info)), **self._client}


def compact(info: Mapping[str, Any]) -> str:
    """The kept fields as short JSON; without the refreshable ones if it would not fit the keychain."""
    kept = {k: info[k] for k in KEPT_FIELDS if info.get(k) is not None}
    text = json.dumps(kept, separators=(",", ":"))
    if len(text) > MAX_KEYCHAIN_CHARS:
        text = json.dumps({k: v for k, v in kept.items() if k not in REFRESHABLE}, separators=(",", ":"))
    if len(text) > MAX_KEYCHAIN_CHARS:
        raise TokenStoreUnavailable("The Google token is too long for the OS keychain")
    return text


def token_store() -> GoogleTokenStore:
    """The store for this mode. Desktop reads old database rows once to move them (SPEC-P5.1)."""
    from app.core import config
    from app.db.postgres import SyncSessionLocal

    database = DatabaseTokenStore(SyncSessionLocal)
    if not config.DESKTOP:
        return database
    from app.platform import current

    client = {"client_id": config.GOOGLE_CLIENT_ID or "", "client_secret": config.GOOGLE_CLIENT_SECRET or "",
              "token_uri": "https://oauth2.googleapis.com/token"}
    return KeychainTokenStore(current(), client, legacy=database if SyncSessionLocal else None)
