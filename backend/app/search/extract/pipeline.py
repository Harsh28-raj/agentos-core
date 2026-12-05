"""File → text → chunks for content search, with a content-hash cache (SPEC-P4.2).

`ContentExtractor.extract_file(path)` reads an authorized file (`files.py`), looks its bytes up in the cache, parses a
miss in an isolated worker (`worker.py`), stores the text, and returns bounded source-offset chunks (`chunking.py`).
Blocking file and SQLite work runs in threads, parsing in worker processes: safe to await on the event loop.
"""
from __future__ import annotations

import asyncio
import os
from dataclasses import dataclass, field
from importlib.metadata import version
from typing import Protocol

from .cache import cache_key
from .chunking import ChunkOptions, TextChunk, chunk_text
from .files import FileAccess
from .text import ExtractionKind, ExtractionLimits

EXTRACTOR_REVISION = "1"  # bump when extraction behavior changes, including text formatting


class TextCache(Protocol):
    """Small cache interface; the caller owns its storage and lifetime."""

    def get(self, key: str) -> str | None: ...
    def put(self, key: str, value: str) -> bool: ...


class Extractor(Protocol):
    """Parses bytes in isolation (`ExtractionPool`)."""

    async def extract(self, data: bytes, kind: ExtractionKind, limits: ExtractionLimits | None = None) -> str: ...


def extraction_revision(kind: ExtractionKind) -> str:
    """Part of the cache key: PDF output also depends on the installed parser version."""
    return f"{EXTRACTOR_REVISION}/pypdf-{version('pypdf')}" if kind == "pdf" else EXTRACTOR_REVISION


@dataclass(frozen=True, slots=True)
class ContentOptions:
    limits: ExtractionLimits = field(default_factory=ExtractionLimits)
    chunks: ChunkOptions = field(default_factory=ChunkOptions)


@dataclass(frozen=True, slots=True)
class ExtractedDocument:
    path: str  # real path of the file that was read
    kind: ExtractionKind
    chunks: tuple[TextChunk, ...]
    cached: bool  # True when the text came from the cache without parsing


class ContentExtractor:
    """Turns chosen files into chunks. Errors are `FileNotAllowed`, `ExtractionError` (user-safe messages) or
    `ExtractionBusy` (try again later)."""

    def __init__(self, access: FileAccess, cache: TextCache, extractor: Extractor,
                 options: ContentOptions | None = None) -> None:
        self._access, self._cache, self._extractor = access, cache, extractor
        self._options = options or ContentOptions()

    async def extract_file(self, path: str | os.PathLike[str]) -> ExtractedDocument:
        limits = self._options.limits
        file = await asyncio.to_thread(self._access.read, path, limits.max_input_bytes)
        key = cache_key(file.data, file.kind, extraction_revision(file.kind), limits)
        text = await asyncio.to_thread(self._cache.get, key)
        cached = text is not None and len(text) <= limits.max_output_chars
        if not cached:
            text = await self._extractor.extract(file.data, file.kind, limits)
            await asyncio.to_thread(self._cache.put, key, text)
        chunks = await asyncio.to_thread(chunk_text, text or "", self._options.chunks)
        return ExtractedDocument(file.path, file.kind, tuple(chunks), cached)
