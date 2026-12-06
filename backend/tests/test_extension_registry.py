"""Registry index parsing, caching and the https-only fetcher (SPEC-P3.3)."""
from __future__ import annotations

import asyncio
import json

import pytest

from app.extensions.registry import (
    MAX_INDEX_BYTES,
    HttpxFetcher,
    RegistryClient,
    RegistryEntry,
    RegistryError,
    RegistryIndex,
    safe_url,
)

URL = "https://example.test/index.json"


def entry(**over) -> dict:
    base = {"id": "notes", "name": "Notes", "version": "1.0.0", "publisher": "agentos", "description": "Notes",
            "url": "https://example.test/notes-1.0.0.zip", "sha256": "a" * 64, "signature": "c2ln",
            "permissions": ["files.read"], "size": 1234}
    return base | over


def index_bytes(*entries: dict, fmt: int = 1) -> bytes:
    return json.dumps({"format": fmt, "extensions": list(entries)}).encode()


def test_a_valid_index_parses_and_unknown_fields_are_ignored():
    index = RegistryIndex.parse(index_bytes(entry(homepage="https://x.test"), entry(id="mail-plus", full_trust=True)))
    notes = index.get("notes")
    assert notes is not None and notes.permissions == ("files.read",) and notes.full_trust is False
    assert index.get("mail-plus").full_trust is True and index.get("missing") is None


@pytest.mark.parametrize("bad", [
    {"id": "Bad Id"}, {"version": "1.0"}, {"url": "http://example.test/x.zip"}, {"url": "file:///c:/x.zip"},
    {"sha256": "A" * 64}, {"permissions": ["root"]}, {"size": 10**12}, {"signature": ""},
])
def test_a_bad_entry_is_skipped_not_the_whole_index(bad):
    index = RegistryIndex.parse(index_bytes(entry(**bad), entry(id="other")))
    assert [e.id for e in index.entries] == ["other"]


def test_a_duplicate_id_keeps_the_first_entry():
    index = RegistryIndex.parse(index_bytes(entry(version="1.0.0"), entry(version="2.0.0")))
    assert [e.version for e in index.entries] == ["1.0.0"]


@pytest.mark.parametrize("raw", [b"not json", b"[]", index_bytes(fmt=2), b'{"format": 1, "extensions": {}}'])
def test_a_bad_document_is_a_registry_error(raw):
    with pytest.raises(RegistryError):
        RegistryIndex.parse(raw)


class FakeFetcher:
    def __init__(self, body: bytes) -> None:
        self.body, self.calls = body, []

    async def get(self, url, *, max_bytes):
        self.calls.append((url, max_bytes))
        return self.body

    async def download(self, url, dest, *, max_bytes):
        raise AssertionError("not used")


def test_the_index_is_cached_until_the_ttl_or_a_refresh():
    now = [0.0]
    fetcher = FakeFetcher(index_bytes(entry()))
    client = RegistryClient(URL, fetcher, ttl_s=600, clock=lambda: now[0])

    async def run():
        await client.index()
        now[0] = 599
        await client.index()
        assert len(fetcher.calls) == 1 and fetcher.calls[0] == (URL, MAX_INDEX_BYTES)
        await client.index(refresh=True)
        now[0] = 2000
        await client.index()
        assert len(fetcher.calls) == 3

    asyncio.run(run())


def test_the_registry_url_must_be_https():
    with pytest.raises(ValueError):
        RegistryClient("http://example.test/index.json", FakeFetcher(b""))


def test_safe_url_drops_query_strings_that_may_carry_tokens():
    assert safe_url("https://x.test/a/b.zip?token=secret#frag") == "https://x.test/a/b.zip"


def test_entry_semver_orders_versions():
    old, new = RegistryEntry.model_validate(entry()), RegistryEntry.model_validate(entry(version="1.1.0-beta.1"))
    assert new.semver() > old.semver()


# --- the real fetcher against a fake transport --------------------------------------------------------------------

def test_httpx_fetcher_caps_the_body_and_refuses_http_redirects(monkeypatch, tmp_path):
    import httpx

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/big":
            return httpx.Response(200, content=b"x" * 2048)
        if request.url.path == "/redirect":
            return httpx.Response(302, headers={"location": "http://plain.test/x"})
        if request.url.path == "/missing":
            return httpx.Response(404)
        return httpx.Response(200, content=b"ok")

    real_client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient",
                        lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw))
    fetcher = HttpxFetcher()

    async def run():
        assert await fetcher.get("https://reg.test/ok", max_bytes=10) == b"ok"
        with pytest.raises(RegistryError, match="larger than"):
            await fetcher.get("https://reg.test/big", max_bytes=1024)
        with pytest.raises(RegistryError, match="non-https"):
            await fetcher.get("https://reg.test/redirect", max_bytes=1024)
        with pytest.raises(RegistryError, match="HTTP 404"):
            await fetcher.get("https://reg.test/missing?token=s3cret", max_bytes=1024)
        dest = tmp_path / "file.zip"
        await fetcher.download("https://reg.test/ok", dest, max_bytes=10)
        assert dest.read_bytes() == b"ok"

    asyncio.run(run())


def test_httpx_fetcher_errors_never_echo_query_strings(monkeypatch):
    import httpx

    def handler(request):
        raise httpx.ConnectError("boom", request=request)

    real_client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient",
                        lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw))
    with pytest.raises(RegistryError) as info:
        asyncio.run(HttpxFetcher().get("https://reg.test/i.json?sig=s3cret", max_bytes=10))
    assert "s3cret" not in str(info.value) and "ConnectError" in str(info.value)
