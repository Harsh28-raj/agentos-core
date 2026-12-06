"""The extension registry: `index.json` and release downloads (SPEC-P3.3, FINAL_PLAN §5 "Registry").

The registry is a GitHub repo whose `index.json` lists one entry per extension (id, version, url, sha256, signature,
publisher, and the permissions to show before install). Nothing here is trusted: entries are validated, a malformed
one is skipped (not the whole index), and the installer verifies every download against the shipped keys (D-47).
The fetcher is injected; `HttpxFetcher` allows https only and caps every response.
"""
from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from .manifest import Permission, SemVer, validate_extension_id

logger = logging.getLogger(__name__)

INDEX_FORMAT = 1
MAX_INDEX_BYTES = 1024 * 1024
MAX_RELEASE_BYTES = 50 * 1024 * 1024
INDEX_TTL_S = 600.0  # the page re-reads the index often; the registry changes rarely
TIMEOUT_S = 30.0


class RegistryError(Exception):
    """The registry or a download failed. Messages are user-safe (no query strings, no bodies)."""


class RegistryEntry(BaseModel):
    """One extension release offered by the registry. Unknown fields are ignored: newer registries may add some."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    id: str
    name: str = Field(min_length=1, max_length=64)
    version: str
    publisher: str = Field(min_length=1, max_length=64)
    description: str = Field(default="", max_length=500)
    url: str = Field(max_length=2048)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    signature: str = Field(min_length=1, max_length=200)
    permissions: tuple[Permission, ...] = ()
    full_trust: bool = False
    size: int = Field(default=0, ge=0, le=MAX_RELEASE_BYTES)

    @field_validator("id")
    @classmethod
    def _id(cls, value: str) -> str:
        return validate_extension_id(value)

    @field_validator("version")
    @classmethod
    def _version(cls, value: str) -> str:
        SemVer.parse(value)
        return value

    @field_validator("url")
    @classmethod
    def _url(cls, value: str) -> str:
        require_https(value)
        return value

    def semver(self) -> SemVer:
        return SemVer.parse(self.version)


@dataclass(frozen=True, slots=True)
class RegistryIndex:
    entries: tuple[RegistryEntry, ...]

    def get(self, extension_id: str) -> RegistryEntry | None:
        return next((e for e in self.entries if e.id == extension_id), None)

    @classmethod
    def parse(cls, raw: bytes) -> RegistryIndex:
        """Raises `RegistryError` for a bad document; skips (and logs) bad or duplicate entries."""
        try:
            data = json.loads(raw.decode("utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise RegistryError("the registry index is not valid JSON") from None
        if not isinstance(data, dict) or data.get("format") != INDEX_FORMAT or not isinstance(data.get("extensions"), list):
            raise RegistryError(f"the registry index is not format {INDEX_FORMAT}")
        return cls(tuple(_valid_entries(data["extensions"])))


def _valid_entries(items: Sequence[Any]) -> list[RegistryEntry]:
    entries: dict[str, RegistryEntry] = {}
    for item in items:
        label = item.get("id") if isinstance(item, dict) and isinstance(item.get("id"), str) else "?"
        try:
            entry = RegistryEntry.model_validate(item)
        except ValidationError as e:
            fields = ", ".join(".".join(str(p) for p in err["loc"]) for err in e.errors(include_input=False))
            logger.warning("Registry entry %.64s skipped: invalid %s", label, fields)
            continue
        if entry.id in entries:
            logger.warning("Registry entry %s skipped: duplicate id", entry.id)
            continue
        entries[entry.id] = entry
    return list(entries.values())


def require_https(url: str) -> None:
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname:
        raise ValueError("must be an https:// URL")


def safe_url(url: str) -> str:
    """Scheme, host and path only: query strings may carry tokens."""
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.hostname}{parts.path}"


class Fetcher(Protocol):
    async def get(self, url: str, *, max_bytes: int) -> bytes: ...
    async def download(self, url: str, dest: Path, *, max_bytes: int) -> None: ...


class HttpxFetcher:
    """https only, also after redirects (GitHub Releases redirect to its CDN); every body capped while streaming."""

    def __init__(self, timeout_s: float = TIMEOUT_S) -> None:
        self._timeout_s = timeout_s

    async def get(self, url: str, *, max_bytes: int) -> bytes:
        body = bytearray()
        async for chunk in self._stream(url, max_bytes):
            body += chunk
        return bytes(body)

    async def download(self, url: str, dest: Path, *, max_bytes: int) -> None:
        with open(dest, "wb") as out:
            async for chunk in self._stream(url, max_bytes):
                out.write(chunk)

    async def _stream(self, url: str, max_bytes: int):  # noqa: ANN202 - async generator of bytes
        import httpx  # lazy: only the registry needs it at runtime

        async def _https_only(request: httpx.Request) -> None:
            if request.url.scheme != "https":
                raise RegistryError(f"refused a non-https address ({safe_url(str(request.url))})")

        try:
            async with httpx.AsyncClient(timeout=self._timeout_s, follow_redirects=True,
                                         event_hooks={"request": [_https_only]}) as client:
                async with client.stream("GET", url) as response:
                    if response.status_code != 200:
                        raise RegistryError(f"{safe_url(url)} answered HTTP {response.status_code}")
                    received = 0
                    async for chunk in response.aiter_bytes():
                        received += len(chunk)
                        if received > max_bytes:
                            raise RegistryError(f"{safe_url(url)} is larger than {max_bytes // (1024 * 1024) or 1} MiB")
                        yield chunk
        except httpx.HTTPError as e:
            raise RegistryError(f"could not reach {safe_url(url)} ({type(e).__name__})") from None


class RegistryClient:
    """Reads the index (cached for `ttl_s`) and downloads releases. Safe to share; one fetch at a time is fine."""

    def __init__(self, url: str, fetcher: Fetcher, *, ttl_s: float = INDEX_TTL_S,
                 clock: Callable[[], float] = time.monotonic) -> None:
        require_https(url)
        self._url, self._fetcher, self._ttl_s, self._clock = url, fetcher, ttl_s, clock
        self._cached: tuple[float, RegistryIndex] | None = None

    async def index(self, *, refresh: bool = False) -> RegistryIndex:
        now = self._clock()
        if not refresh and self._cached and now - self._cached[0] < self._ttl_s:
            return self._cached[1]
        index = RegistryIndex.parse(await self._fetcher.get(self._url, max_bytes=MAX_INDEX_BYTES))
        self._cached = (now, index)
        return index

    async def download(self, entry: RegistryEntry, dest: Path) -> None:
        await self._fetcher.download(entry.url, dest, max_bytes=entry.size or MAX_RELEASE_BYTES)
