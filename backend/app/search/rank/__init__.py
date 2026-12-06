"""File search, part 3 (SPEC-P4.3): the content index, local embeddings and hybrid BM25 + vector ranking (RRF).

Self-contained like the rest of `app.search` (D-33): stdlib, numpy (lazy) and httpx (lazy). The host injects the
`content.db` path, the embedder settings, the folders and the extractor.

    index = ContentIndex(data_dir / "content.db")
    await ContentIndexer(index, source_for, OllamaEmbedder(), deny).run(["C:/Users/me/Documents"])
    HybridSearch(index, embedder).search("tax receipt from march")
"""
from __future__ import annotations

from .content_index import ContentIndex, ContentSchemaTooNew
from .embedder import Embedder, OllamaConfig, OllamaEmbedder
from .fusion import reciprocal_rank_fusion
from .hybrid import ContentHit, ContentResults, HybridSearch
from .indexer import ContentIndexer, ContentIndexReport, IndexerOptions

__all__ = [
    "ContentHit", "ContentResults", "ContentIndex", "ContentIndexReport", "ContentIndexer", "ContentSchemaTooNew", "Embedder",
    "HybridSearch", "IndexerOptions", "OllamaConfig", "OllamaEmbedder", "reciprocal_rank_fusion",
]
