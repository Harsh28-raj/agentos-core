"""Connect Google from the desktop app (SPEC-P5.1b): installed-app OAuth with PKCE and a loopback redirect.

`start` remembers a single-use state (with its PKCE verifier and redirect URI) for 10 minutes; `finish` redeems it
once. The flow object comes from an injected factory, so tests never talk to Google.
"""
from __future__ import annotations

import json
import secrets
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

STATE_TTL_S = 600.0
MAX_PENDING = 5
GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"


class SignInExpired(Exception):
    """Unknown, used or expired state."""


class OAuthFlow(Protocol):
    code_verifier: str | None
    credentials: Any

    def authorization_url(self, **kwargs: Any) -> tuple[str, str]: ...
    def fetch_token(self, **kwargs: Any) -> Any: ...


FlowFactory = Callable[[str, str | None], OAuthFlow]  # (redirect_uri, code_verifier or None to generate one)


@dataclass(frozen=True, slots=True)
class _Pending:
    user_id: str
    verifier: str
    redirect_uri: str
    created: float


class DesktopSignIn:
    def __init__(self, make_flow: FlowFactory, *, clock: Callable[[], float] = time.monotonic) -> None:
        self._make_flow, self._clock = make_flow, clock
        self._pending: OrderedDict[str, _Pending] = OrderedDict()
        self._lock = threading.Lock()

    def start(self, user_id: str, redirect_uri: str) -> str:
        """The consent URL for this user; the state inside it is single use and expires in 10 minutes."""
        state = secrets.token_urlsafe(32)
        flow = self._make_flow(redirect_uri, None)
        url, _ = flow.authorization_url(state=state, prompt="consent", include_granted_scopes="true",
                                        access_type="offline")
        if not flow.code_verifier:
            raise RuntimeError("PKCE verifier missing")
        with self._lock:
            self._drop_expired()
            while len(self._pending) >= MAX_PENDING:
                self._pending.popitem(last=False)
            self._pending[state] = _Pending(str(user_id), flow.code_verifier, redirect_uri, self._clock())
        return url

    def finish(self, state: str, code: str) -> tuple[str, dict[str, Any]]:
        """(user id, token info) for a pending state; the state is consumed even if the exchange fails."""
        with self._lock:
            self._drop_expired()
            pending = self._pending.pop(state, None)
        if pending is None:
            raise SignInExpired(state[:8])
        flow = self._make_flow(pending.redirect_uri, pending.verifier)
        flow.fetch_token(code=code)
        return pending.user_id, json.loads(flow.credentials.to_json())

    def _drop_expired(self) -> None:
        now = self._clock()
        for state in [s for s, p in self._pending.items() if now - p.created > STATE_TTL_S]:
            del self._pending[state]


def google_flow_factory(client_id: str, client_secret: str, scopes: list[str]) -> FlowFactory:
    """Real flows for an installed-app ("Desktop app") Google OAuth client."""
    def make(redirect_uri: str, verifier: str | None) -> OAuthFlow:
        from google_auth_oauthlib.flow import Flow

        client = {"installed": {"client_id": client_id, "client_secret": client_secret, "auth_uri": GOOGLE_AUTH_URL,
                                "token_uri": GOOGLE_TOKEN_URL, "redirect_uris": ["http://127.0.0.1"]}}
        return Flow.from_client_config(client, scopes=scopes, redirect_uri=redirect_uri, code_verifier=verifier,
                                       autogenerate_code_verifier=verifier is None)

    return make
