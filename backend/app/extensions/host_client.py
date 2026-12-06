"""The extension side of the core host API (SPEC-P5.4b, D-48): a small HTTP client built from the env the core sets.

Used by built-ins that declare a core-mediated permission (calendar, mail). Never imports the app's config.
"""
from __future__ import annotations

import logging
import os
from collections.abc import Mapping
from typing import Any

import httpx

from .host_api import HOST_TOKEN_ENV, HOST_URL_ENV, TOKEN_HEADER

TIMEOUT_S = 15.0
NOT_CONFIGURED = "not available: the app did not give this extension host access"
UNREACHABLE = "not reachable right now"

logger = logging.getLogger(__name__)


class HostUnavailable(RuntimeError):
    """No host access, or the core could not answer."""


class HostClient:
    def __init__(self, base_url: str, token: str, transport: httpx.BaseTransport | None = None) -> None:
        self._http = httpx.Client(base_url=base_url, headers={TOKEN_HEADER: token}, timeout=TIMEOUT_S,
                                  transport=transport)

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None,
                 transport: httpx.BaseTransport | None = None) -> HostClient:
        env = os.environ if environ is None else environ
        url, token = env.get(HOST_URL_ENV), env.get(HOST_TOKEN_ENV)
        if not url or not token:
            raise HostUnavailable(NOT_CONFIGURED)
        return cls(url, token, transport)

    def get(self, path: str, params: Mapping[str, Any]) -> dict[str, Any]:
        try:
            response = self._http.get(path, params=dict(params))
        except httpx.HTTPError as e:
            logger.warning("host API request failed: %s", type(e).__name__)
            raise HostUnavailable(UNREACHABLE) from e
        if response.status_code != 200:
            logger.warning("host API answered %s", response.status_code)
            raise HostUnavailable(UNREACHABLE)
        return response.json()
