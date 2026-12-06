"""Keeps the content index current for the chosen folders (SPEC-P4.3).

One run: walk the folders (supported kinds, deny-list), extract changed files through P4.2's isolated extractor,
replace their chunks, drop vanished files, then embed chunks that have no vector yet. Bounded by file count and time
so a run never hogs the machine; the next run continues where this one stopped.
"""
from __future__ import annotations

import asyncio
import logging
import os
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Protocol

from ..denylist import DenyList
from ..extract.files import FileNotAllowed, kind_for
from ..extract.text import ExtractionError
from ..extract.worker import ExtractionBusy
from .content_index import ChunkIn, ContentIndex
from .embedder import BATCH, Embedder

logger = logging.getLogger(__name__)


class Chunk(Protocol):
    text: str
    start: int
    end: int


class Document(Protocol):
    kind: str
    chunks: Sequence[Chunk]


class DocumentSource(Protocol):
    async def extract_file(self, path: str) -> Document: ...


@dataclass(frozen=True, slots=True)
class IndexerOptions:
    max_files: int = 500           # files extracted per run
    max_seconds: float = 600.0     # wall time per run, extraction + embedding
    embed_batches: int = 50        # embedding batches per run (BATCH chunks each)


@dataclass(slots=True)
class ContentIndexReport:
    seen: int = 0
    indexed: int = 0
    unchanged: int = 0
    failed: int = 0
    removed: int = 0
    embedded: int = 0
    complete: bool = True           # False when a limit or a busy extractor stopped the run early
    embeddings_available: bool = True
    errors: dict[str, int] = field(default_factory=dict)


class ContentIndexer:
    def __init__(self, index: ContentIndex, source_for: Callable[[Sequence[str]], DocumentSource],
                 embedder: Embedder | None, deny: DenyList, options: IndexerOptions | None = None,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._index, self._source_for, self._embedder, self._deny = index, source_for, embedder, deny
        self._options = options or IndexerOptions()
        self._clock = clock

    async def run(self, folders: Sequence[str]) -> ContentIndexReport:
        report = ContentIndexReport()
        deadline = self._clock() + self._options.max_seconds
        files = await asyncio.to_thread(self._walk, folders)
        report.seen = len(files)
        await self._extract_changed(files, folders, report, deadline)
        report.removed = await asyncio.to_thread(self._index.remove_missing, [f[0] for f in files])
        await self._embed_missing(report, deadline)
        return report

    async def _extract_changed(self, files: list[tuple[str, int, int]], folders: Sequence[str],
                               report: ContentIndexReport, deadline: float) -> None:
        source = self._source_for(folders) if files else None
        for path, size, mtime_ns in files:
            if await asyncio.to_thread(self._index.is_current, path, size, mtime_ns):
                report.unchanged += 1
                continue
            if report.indexed + report.failed >= self._options.max_files or self._clock() > deadline:
                report.complete = False
                return
            try:
                doc = await source.extract_file(path)  # type: ignore[union-attr]
            except ExtractionBusy:
                report.complete = False
                return
            except (FileNotAllowed, ExtractionError) as e:
                report.failed += 1
                report.errors[type(e).__name__] = report.errors.get(type(e).__name__, 0) + 1
                continue
            chunks = [ChunkIn(c.start, c.end, c.text) for c in doc.chunks]
            await asyncio.to_thread(self._index.replace_document, path, size, mtime_ns, str(doc.kind), chunks)
            report.indexed += 1

    async def _embed_missing(self, report: ContentIndexReport, deadline: float) -> None:
        if self._embedder is None:
            report.embeddings_available = False
            return
        model = self._embedder.model_id
        for _ in range(self._options.embed_batches):
            if self._clock() > deadline:
                report.complete = False
                return
            pending = await asyncio.to_thread(self._index.chunks_without_vectors, model, BATCH)
            if not pending:
                return
            vectors = await asyncio.to_thread(self._embedder.embed_documents, [p.text for p in pending])
            if vectors is None:  # Ollama down or model missing: keyword search still works
                report.embeddings_available = False
                return
            await asyncio.to_thread(self._index.put_vectors, model,
                                    [(p.text_hash, v) for p, v in zip(pending, vectors, strict=True)])
            report.embedded += len(pending)
        report.complete = False  # batch limit reached; more next run

    def _walk(self, folders: Sequence[str]) -> list[tuple[str, int, int]]:
        found: dict[str, tuple[str, int, int]] = {}
        for folder in folders:
            for root, dirs, names in os.walk(folder, onerror=None):
                dirs[:] = [d for d in dirs if not self._deny.skip_dir(d, os.path.join(root, d))]
                for name in names:
                    if self._deny.skip_file(name) or kind_for(name) is None:
                        continue
                    path = os.path.realpath(os.path.join(root, name))
                    try:
                        st = os.stat(path)
                    except OSError:
                        continue
                    found[path] = (path, st.st_size, st.st_mtime_ns)
        return sorted(found.values())
