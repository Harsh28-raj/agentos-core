"""Hybrid content search (SPEC-P4.3): BM25 + embeddings fused with RRF, one result per document.

Blocking (SQLite, numpy, the embedder's HTTP call): run it in a thread.
"""
from __future__ import annotations

from dataclasses import dataclass

from .content_index import ChunkHit, ContentIndex
from .embedder import Embedder
from .fusion import reciprocal_rank_fusion

RECALL = 200          # candidates per list before fusion (OpenJarvis uses the same recall)
SNIPPET_CHARS = 240
KEYWORD, MEANING = "keyword", "meaning"


@dataclass(frozen=True, slots=True)
class ContentHit:
    path: str
    score: float                 # fused RRF score, higher is better
    snippet: str
    start: int                   # source offsets of the best chunk (P4.5 opens the file there)
    end: int
    matched_by: tuple[str, ...]  # "keyword", "meaning" or both


@dataclass(frozen=True, slots=True)
class ContentResults:
    hits: list[ContentHit]
    keyword_only: bool  # the query could not be embedded (Ollama down or no embedder): words only


class HybridSearch:
    def __init__(self, index: ContentIndex, embedder: Embedder | None = None) -> None:
        self._index = index
        self._embedder = embedder

    def search(self, query: str, limit: int = 20) -> list[ContentHit]:
        return self.run(query, limit).hits

    def run(self, query: str, limit: int = 20) -> ContentResults:
        query = query.strip()
        if not query or limit <= 0:
            return ContentResults([], keyword_only=self._embedder is None)
        lists: list[list[ChunkHit]] = [self._index.keyword(query, RECALL)]
        names = [KEYWORD]
        vector = self._embedder.embed_query(query) if self._embedder else None
        if vector is not None and self._embedder is not None:
            lists.append(self._index.semantic(vector, self._embedder.model_id, RECALL))
            names.append(MEANING)
        by_id = {hit.chunk_id: hit for hits in lists for hit in hits}
        fused = reciprocal_rank_fusion([[h.chunk_id for h in hits] for hits in lists])
        results: list[ContentHit] = []
        seen: set[str] = set()
        for item in fused:  # best chunk first, so the first chunk of each document is its best
            hit = by_id[item.key]
            if hit.path in seen:
                continue
            seen.add(hit.path)
            results.append(ContentHit(hit.path, item.score, _snippet(hit.text), hit.start, hit.end,
                                      tuple(names[i] for i in item.found_by)))
            if len(results) == limit:
                break
        return ContentResults(results, keyword_only=len(lists) == 1)


def _snippet(text: str) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= SNIPPET_CHARS else flat[:SNIPPET_CHARS - 1].rstrip() + "…"
