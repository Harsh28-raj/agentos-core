# SPEC-P4.3: Content index, local embeddings and hybrid ranking

**Step:** P4.3 · **Status:** done · **FINAL_PLAN:** §6.3 (2), §11 · **Architecture:** SPEC-000, SPEC-P4.2

## Goal
Make the text of the user's chosen folders searchable by words *and* meaning: P4.2's chunks go into a content index
(`content.db`), keyword ranking is SQLite FTS5 BM25, meaning ranking is cosine similarity over **local** embeddings
from Ollama (`nomic-embed-text`), and both lists are fused with reciprocal rank fusion (RRF). A desktop job keeps the
index current.

## Non-goals
- Search API, extension and UI (P4.5); plain-language filters (P4.4); the eval set (P4.6).
- A bundled embedding model (fastembed + onnxruntime ≈ 60 MB, sentence-transformers pulls torch): FINAL_PLAN keeps
  the installer small and excludes Ollama from the RAM budget. Without Ollama the search is keyword-only.
- A cross-encoder reranker: it needs a second model; revisit with the P4.6 eval numbers (the plan's "(+ reranker)").
- `sqlite-vec` (pre-1.0): brute-force numpy cosine is enough below ~100k chunks (measured below).

## Design (`app/search/rank/`, self-contained: stdlib + numpy + httpx)
- `fusion.py`: `reciprocal_rank_fusion(lists, k=60, weights=None)`; `fts.py`: `quote_fts(query)`. Ported from
  OpenJarvis `tools/storage/hybrid.py` and `connectors/hybrid_search.py` (commit `2e3203b`, Apache-2.0, NOTICE).
- `vectors.py`: float32 BLOB pack/unpack, `top_k_cosine(query, matrix, k)` (normalized dot products).
- `embedder.py`: `Embedder` protocol (`model_id`, `embed(texts) -> list[list[float]] | None`); `OllamaEmbedder`
  (`POST /api/embed`, batches of 32, 60 s timeout; returns `None` when Ollama is down or the model is missing, never
  raises); `prefix` for nomic task prefixes (`search_document: ` / `search_query: `).
- `content_index.py`: `ContentIndex(path)` over its own `content.db` (WAL pragmas; one writer): `documents(path,
  size, mtime_ns, kind)`, `chunks(doc_id, ord, start, end, text, text_hash)`, `chunks_fts` (FTS5, unicode61 +
  porter, external content), `vectors(text_hash, model, blob)` (embedding cache keyed by text hash + model, so
  unchanged chunks are never embedded twice). `is_current(path, size, mtime_ns)`, `replace_document(...)`,
  `remove_missing(paths)`, `chunks_without_vectors(model, limit)`, `put_vectors(...)`, `keyword(query, limit)`,
  `semantic(vector, model, limit)`.
- `hybrid.py`: `HybridSearch(index, embedder).search(query, limit=20)`: BM25 top 200 + vector top 200 → RRF (equal
  weights) → best chunk per document → `ContentHit(path, score, snippet, start, end, matched_by)`. A query that the
  embedder cannot embed (Ollama down) is keyword-only; `matched_by` says which lists found it.
- `indexer.py`: `ContentIndexer(index, extractor, embedder).run(folders)`: walk the chosen folders (supported kinds,
  deny-list via `FileAccess`), skip unchanged files, extract through P4.2's `ContentExtractor` (isolated workers,
  cache), replace chunks, drop vanished files, then embed missing chunks in batches. Bounded per run
  (`max_files`, `max_seconds`) so one run never hogs the machine. Returns a `ContentIndexReport`.

## Wiring (desktop)
- `app/core/content_search.py`: builds the `content.db`, extractor (`ExtractionPool` 1 worker), Ollama embedder
  (`OLLAMA_BASE_URL`, `EMBEDDING_MODEL`) and the scheduler job `content-index` (every 30 min, jitter 60 s) that
  indexes `search_folders` from `config.toml`. Desktop + scheduler only.
- New env vars: `OLLAMA_BASE_URL` (default `http://127.0.0.1:11434`), `EMBEDDING_MODEL` (default
  `nomic-embed-text`).

## Security and privacy
Only chosen folders (P4.2 `FileAccess`), deny-list applied; text stays local (`content.db` under the data dir);
Ollama is called on `127.0.0.1` by default; nothing is logged but counts and error types.

## Tests
RRF math and weights; FTS quoting with operators/quotes; vector pack/unpack and top-k; Ollama embedder against a
fake transport (success, batching, prefixes, down → None, bad payload → None); content index (replace, current
check, remove, FTS hits, vector cache reuse, semantic order); hybrid (keyword-only without vectors, fusion favours
both-list hits, one hit per document, snippet offsets); indexer end to end over a temp folder with a fake extractor
and fake embedder (new, unchanged, changed, removed, limits); job wiring reads `search_folders`.

## Acceptance criteria
- [x] Chunks of chosen folders are stored and searchable by keyword (BM25) without Ollama.
- [x] With an embedder, results fuse keyword + meaning via RRF; embeddings are cached by text hash.
- [x] A desktop job keeps the index current, bounded per run.
- [x] Ranking latency measured on a realistic corpus.

## Results
- 21 tests in `tests/test_search_rank.py` (RRF, FTS quoting, vectors, Ollama embedder on a fake transport, content
  index, hybrid, indexer limits, and the app wiring with a real extraction worker and Ollama unreachable).
- Latency: hybrid search over 20,000 chunks × 768-d vectors = **152 ms** (brute-force numpy, Windows 11 laptop).
- Without Ollama the job still indexes and search is keyword-only (`embeddings_available: false` in the report).
