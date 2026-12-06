"""AgentOS wiring for content search (SPEC-P4.3): `content.db`, the isolated extractor, the Ollama embedder and the
`content-index` scheduler job over the folders chosen in Settings (`search_folders` in config.toml).

Desktop + scheduler only. The search API, extension and UI come with P4.5 (`ContentSearch.search`).
"""
from __future__ import annotations

import contextlib
import logging
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from pathlib import Path

import anyio

from app.collectors import ScheduledJob
from app.core import config, settings_store
from app.platform import Platform, current
from app.search.denylist import DEFAULT_DENYLIST
from app.search.extract.cache import ContentCache
from app.search.extract.files import FileAccess
from app.search.extract.pipeline import ContentExtractor
from app.search.extract.worker import ExtractionPool, PoolOptions
from app.search.rank import (
    ContentHit,
    ContentIndex,
    ContentIndexer,
    ContentIndexReport,
    HybridSearch,
    OllamaConfig,
    OllamaEmbedder,
)

logger = logging.getLogger(__name__)

INDEX_INTERVAL_S = 30 * 60.0  # new and changed documents appear within half an hour; the watcher-driven path is P4.5
INDEX_JITTER_S = 60.0
CONTENT_DB = "content.db"
TEXT_CACHE = Path("cache") / "extracted-text.db"


@dataclass(slots=True)
class ContentSearch:
    index: ContentIndex
    indexer: ContentIndexer
    embedder: OllamaEmbedder
    platform: Platform
    last_report: ContentIndexReport | None = None

    def chosen_folders(self) -> list[str]:
        folders = settings_store.values(self.platform.config_file()).get("search_folders", [])
        return [str(f) for f in folders if isinstance(f, str)]

    async def index_now(self) -> ContentIndexReport:
        report = await self.indexer.run(await anyio.to_thread.run_sync(self.chosen_folders))
        self.last_report = report
        logger.info("content index: %d seen, %d indexed, %d unchanged, %d failed, %d removed, %d embedded%s",
                    report.seen, report.indexed, report.unchanged, report.failed, report.removed, report.embedded,
                    "" if report.embeddings_available else " (no embeddings: Ollama unavailable)")
        return report

    async def search(self, query: str, limit: int = 20) -> list[ContentHit]:
        return await anyio.to_thread.run_sync(HybridSearch(self.index, self.embedder).search, query, limit)

    def job(self) -> ScheduledJob:
        return ScheduledJob("content-index", _IndexJob(self), INDEX_INTERVAL_S, INDEX_JITTER_S)


class _IndexJob:
    def __init__(self, content: ContentSearch) -> None:
        self._content = content

    async def run(self) -> None:
        await self._content.index_now()


@contextlib.asynccontextmanager
async def open_content_search(platform: Platform | None = None) -> AsyncIterator[ContentSearch]:
    """Opens the index and a one-worker extraction pool (started on first use); stops the worker on exit."""
    platform = platform or current()
    data_dir = await anyio.to_thread.run_sync(platform.ensure_dirs)
    (data_dir / TEXT_CACHE).parent.mkdir(parents=True, exist_ok=True)
    index = await anyio.to_thread.run_sync(ContentIndex, data_dir / CONTENT_DB)
    cache = ContentCache(data_dir / TEXT_CACHE)
    pool = ExtractionPool(PoolOptions(max_workers=1, max_pending=1))  # background work: one core at most

    def source_for(folders: Sequence[str]) -> ContentExtractor:
        return ContentExtractor(FileAccess(folders, DEFAULT_DENYLIST), cache, pool)

    embedder = OllamaEmbedder(OllamaConfig(config.OLLAMA_BASE_URL, config.EMBEDDING_MODEL))
    try:
        yield ContentSearch(index, ContentIndexer(index, source_for, embedder, DEFAULT_DENYLIST), embedder, platform)
    finally:
        await pool.close()
