"""Per-extension tokens for the core host API (SPEC-P5.4b, D-48).

An extension that declares a core-mediated permission gets its own random token and the local base URL in its
environment. It calls `/api/v1/ext-host/...` with `X-Extension-Token`; the core maps the token back to the
extension and checks `require(ext, permission)` before acting for the local user. Tokens live only in memory, are
replaced on every start and revoked on stop. Extensions without a mediated permission get nothing.

Writes (SPEC-P5.3) are allowed only while the extension runs a tool call the user approved: the gateway opens
`approved_call(ext_id)` around it, and host write endpoints check `in_approved_call(ext_id)`.
"""
from __future__ import annotations

import hashlib
import secrets
import threading
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from app.core.brand import ENV_PREFIX

from .loader import LoadedExtension

HOST_URL_ENV = f"{ENV_PREFIX}_EXTENSION_HOST_URL"
HOST_TOKEN_ENV = f"{ENV_PREFIX}_EXTENSION_HOST_TOKEN"
TOKEN_HEADER = "X-Extension-Token"
MEDIATED = frozenset({"gmail", "calendar", "notifications"})


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class HostTokens:
    """token → extension. Thread-safe: issued from the supervisor, resolved from request handlers."""

    def __init__(self) -> None:
        self._by_digest: dict[str, LoadedExtension] = {}
        self._digest_of: dict[str, str] = {}
        self._approved: Counter[str] = Counter()
        self._lock = threading.Lock()

    @contextmanager
    def approved_call(self, extension_id: str) -> Iterator[None]:
        """Marks a user-approved tool call of `extension_id` as running (SPEC-P5.3)."""
        with self._lock:
            self._approved[extension_id] += 1
        try:
            yield
        finally:
            with self._lock:
                self._approved[extension_id] -= 1
                if self._approved[extension_id] <= 0:
                    del self._approved[extension_id]

    def in_approved_call(self, extension_id: str) -> bool:
        with self._lock:
            return self._approved[extension_id] > 0

    def issue(self, ext: LoadedExtension) -> str:
        token = secrets.token_urlsafe(32)
        with self._lock:
            self._revoke_locked(ext.id)
            digest = _digest(token)
            self._by_digest[digest] = ext
            self._digest_of[ext.id] = digest
        return token

    def resolve(self, token: str | None) -> LoadedExtension | None:
        if not token:
            return None
        with self._lock:
            return self._by_digest.get(_digest(token))

    def revoke(self, extension_id: str) -> None:
        with self._lock:
            self._revoke_locked(extension_id)

    def _revoke_locked(self, extension_id: str) -> None:
        digest = self._digest_of.pop(extension_id, None)
        if digest:
            self._by_digest.pop(digest, None)


@dataclass(frozen=True, slots=True)
class HostAccess:
    """What the supervisor needs to hand out host access: the token registry and the core's local base URL."""

    tokens: HostTokens
    base_url: Callable[[], str]


def host_env(access: HostAccess | None, ext: LoadedExtension) -> dict[str, str]:
    """The host URL + a fresh token, only for extensions that declare a core-mediated permission."""
    if access is None or not MEDIATED.intersection(ext.manifest.permissions):
        return {}
    return {HOST_URL_ENV: access.base_url(), HOST_TOKEN_ENV: access.tokens.issue(ext)}
