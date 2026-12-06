"""Content index, local embeddings and hybrid ranking (SPEC-P4.3)."""
from __future__ import annotations

import asyncio
import json
import math
import time
from dataclasses import dataclass
from pathlib import Path

import pytest

from app.search.denylist import DEFAULT_DENYLIST
from app.search.extract.files import FileNotAllowed
from app.search.extract.worker import ExtractionBusy
from app.search.rank import (
    ContentIndex,
    ContentIndexer,
    HybridSearch,
    IndexerOptions,
    OllamaConfig,
    OllamaEmbedder,
    reciprocal_rank_fusion,
)
from app.search.rank.content_index import ChunkIn, ContentSchemaTooNew
from app.search.rank.embedder import BATCH, DOCUMENT_PREFIX, QUERY_PREFIX
from app.search.rank.fts import quote_fts
from app.search.rank.vectors import pack, top_k_cosine, unpack

# --- fusion, quoting, vectors -----------------------------------------------------------------------------------

def test_rrf_scores_and_reports_which_lists_found_each_key():
    fused = reciprocal_rank_fusion([["a", "b", "c"], ["b", "d"]])
    assert [f.key for f in fused] == ["b", "a", "d", "c"]
    assert fused[0].score == pytest.approx(1 / 62 + 1 / 61) and fused[0].found_by == (0, 1)
    weighted = reciprocal_rank_fusion([["a"], ["b"]], weights=[1.0, 2.0])
    assert [f.key for f in weighted] == ["b", "a"]
    with pytest.raises(ValueError):
        reciprocal_rank_fusion([["a"]], weights=[1.0, 1.0])
    assert reciprocal_rank_fusion([]) == []


def test_fts_quoting_neutralises_operators():
    assert quote_fts('tax -2024 "draft" NEAR:x') == '"tax" OR "-2024" OR "draft" OR "NEAR:x"'
    assert quote_fts("   ") == "" and quote_fts('""') == ""
    assert quote_fts(" ".join(f"w{i}" for i in range(40))).count(" OR ") == 15


def test_vectors_round_trip_and_cosine_top_k():
    assert unpack(pack([1.0, -2.5, 0.0])) == [1.0, -2.5, 0.0]
    blobs = [pack([1, 0]), pack([0, 1]), pack([1, 1]), pack([0, 0])]
    best = top_k_cosine([1, 0], blobs, 2)
    assert [i for i, _ in best] == [0, 2] and best[0][1] == pytest.approx(1.0)
    assert best[1][1] == pytest.approx(1 / math.sqrt(2), rel=1e-5)
    assert top_k_cosine([1, 0], [], 5) == [] and len(top_k_cosine([1, 0], blobs, 10)) == 4
    with pytest.raises(ValueError):
        top_k_cosine([1, 0, 0], blobs, 1)


# --- Ollama embedder ----------------------------------------------------------------------------------------------

class FakeResponse:
    def __init__(self, data, status=200):
        self._data, self._status = data, status

    def raise_for_status(self):
        if self._status >= 400:
            raise RuntimeError(f"HTTP {self._status}")

    def json(self):
        if isinstance(self._data, Exception):
            raise self._data
        return self._data


class FakeTransport:
    def __init__(self, reply=None):
        self.calls: list[dict] = []
        self._reply = reply

    def post(self, url, *, json, timeout):
        self.calls.append({"url": url, **json})
        if self._reply is not None:
            return self._reply(json)
        return FakeResponse({"embeddings": [[float(len(t)), 1.0] for t in json["input"]]})


def test_ollama_embedder_batches_and_prefixes():
    transport = FakeTransport()
    embedder = OllamaEmbedder(OllamaConfig("http://127.0.0.1:11434/", "nomic-embed-text"), transport)
    vectors = embedder.embed_documents([f"doc {i}" for i in range(BATCH + 3)])
    assert len(vectors) == BATCH + 3 and len(transport.calls) == 2
    assert transport.calls[0]["url"] == "http://127.0.0.1:11434/api/embed"
    assert transport.calls[0]["input"][0] == DOCUMENT_PREFIX + "doc 0"
    assert embedder.embed_query("q") == [float(len(QUERY_PREFIX + "q")), 1.0]
    assert embedder.model_id == "ollama:nomic-embed-text"


@pytest.mark.parametrize("reply", [
    lambda body: (_ for _ in ()).throw(ConnectionError("refused")),
    lambda body: FakeResponse({"error": "model not found"}, status=404),
    lambda body: FakeResponse(ValueError("not json")),
    lambda body: FakeResponse({"embeddings": [[1.0]] * (len(body["input"]) + 1)}),  # wrong count
    lambda body: FakeResponse({"embeddings": [["x"] for _ in body["input"]]}),
])
def test_ollama_embedder_returns_none_instead_of_raising(reply):
    embedder = OllamaEmbedder(transport=FakeTransport(reply))
    assert embedder.embed_documents(["a", "b"]) is None and embedder.embed_query("q") is None


# --- content index ----------------------------------------------------------------------------------------------

@pytest.fixture
def index(tmp_path):
    return ContentIndex(tmp_path / "content.db")


def chunks(*texts: str) -> list[ChunkIn]:
    out, pos = [], 0
    for text in texts:
        out.append(ChunkIn(pos, pos + len(text), text))
        pos += len(text)
    return out


def test_index_replaces_documents_and_finds_words_with_stemming(index):
    index.replace_document("C:/a.txt", 10, 1, "text", chunks("Invoices for March", "the cat sat"))
    assert index.is_current("C:/a.txt", 10, 1) and not index.is_current("C:/a.txt", 10, 2)
    assert [h.path for h in index.keyword("invoice", 5)] == ["C:/a.txt"]  # porter: invoice ~ invoices
    index.replace_document("C:/a.txt", 11, 2, "text", chunks("only dogs here"))
    assert index.keyword("invoice", 5) == [] and index.keyword("dogs", 5)[0].start == 0
    assert index.stats()["chunks"] == 1


def test_remove_missing_drops_documents_their_chunks_and_orphan_vectors(index):
    index.replace_document("C:/a.txt", 1, 1, "text", chunks("alpha"))
    index.replace_document("C:/b.txt", 1, 1, "text", chunks("beta"))
    pending = index.chunks_without_vectors("m", 10)
    index.put_vectors("m", [(p.text_hash, [1.0, 0.0]) for p in pending])
    assert index.remove_missing(["C:/a.txt"]) == 1
    assert index.keyword("beta", 5) == [] and index.stats() == {"documents": 1, "chunks": 1, "vectors": 1}


def test_vectors_are_cached_by_text_so_identical_chunks_embed_once(index):
    index.replace_document("C:/a.txt", 1, 1, "text", chunks("same paragraph"))
    index.replace_document("C:/b.txt", 1, 1, "text", chunks("same paragraph"))
    pending = index.chunks_without_vectors("m", 10)
    assert len(pending) == 1
    index.put_vectors("m", [(pending[0].text_hash, [0.0, 1.0])])
    assert index.chunks_without_vectors("m", 10) == [] and index.chunks_without_vectors("other", 10)
    assert {h.path for h in index.semantic([0.0, 1.0], "m", 5)} == {"C:/a.txt", "C:/b.txt"}


def test_semantic_orders_by_cosine_and_sees_new_vectors(index):
    index.replace_document("C:/a.txt", 1, 1, "text", chunks("north", "east"))
    pending = {p.text: p.text_hash for p in index.chunks_without_vectors("m", 10)}
    index.put_vectors("m", [(pending["north"], [0.0, 1.0])])
    assert [h.text for h in index.semantic([0.0, 1.0], "m", 5)] == ["north"]
    index.put_vectors("m", [(pending["east"], [1.0, 0.1])])  # invalidates the in-memory matrix
    assert [h.text for h in index.semantic([1.0, 0.0], "m", 5)] == ["east", "north"]


def test_newer_schema_is_refused(tmp_path):
    ContentIndex(tmp_path / "content.db")
    import sqlite3
    with sqlite3.connect(tmp_path / "content.db") as conn:
        conn.execute("PRAGMA user_version=99")
    with pytest.raises(ContentSchemaTooNew):
        ContentIndex(tmp_path / "content.db")


# --- hybrid -----------------------------------------------------------------------------------------------------

class FakeEmbedder:
    """Deterministic 'meaning': a vector per topic word."""
    TOPICS = ("money", "pets", "travel")
    model_id = "fake"

    def __init__(self, available=True):
        self.available = available

    def _vec(self, text: str) -> list[float]:
        words = {"invoice": "money", "receipt": "money", "tax": "money", "cat": "pets", "dog": "pets",
                 "flight": "travel", "hotel": "travel"}
        v = [0.0, 0.0, 0.0]
        for word in text.lower().replace(".", " ").split():
            topic = words.get(word.rstrip("s"))
            if topic:
                v[self.TOPICS.index(topic)] += 1.0
        return v

    def embed_documents(self, texts):
        return [self._vec(t) for t in texts] if self.available else None

    def embed_query(self, text):
        return self._vec(text) if self.available else None


def embed_all(index: ContentIndex, embedder: FakeEmbedder) -> None:
    pending = index.chunks_without_vectors(embedder.model_id, 100)
    index.put_vectors(embedder.model_id, list(zip([p.text_hash for p in pending],
                                                  embedder.embed_documents([p.text for p in pending]), strict=True)))


def test_hybrid_finds_by_meaning_what_keywords_miss_and_fuses_both(index):
    index.replace_document("C:/bills.txt", 1, 1, "text", chunks("Tax receipt from the plumber.", "Paid in cash."))
    index.replace_document("C:/pets.txt", 1, 1, "text", chunks("The dog needs a vet visit."))
    index.replace_document("C:/trip.txt", 1, 1, "text", chunks("Hotel booking and flight invoice."))
    embedder = FakeEmbedder()
    embed_all(index, embedder)
    hits = HybridSearch(index, embedder).search("invoice", limit=5)
    assert hits[0].path == "C:/trip.txt" and set(hits[0].matched_by) == {"keyword", "meaning"}
    assert "C:/bills.txt" in [h.path for h in hits]                       # meaning only: receipt/tax ~ invoice
    assert next(h for h in hits if h.path == "C:/bills.txt").matched_by == ("meaning",)
    assert len({h.path for h in hits}) == len(hits)                      # one hit per document


def test_hybrid_is_keyword_only_without_embeddings(index):
    index.replace_document("C:/a.txt", 1, 1, "text", chunks("Hotel booking", "x" * 10))
    for search in (HybridSearch(index), HybridSearch(index, FakeEmbedder(available=False))):
        hits = search.search("hotel")
        assert [h.path for h in hits] == ["C:/a.txt"] and hits[0].matched_by == ("keyword",)
        assert hits[0].snippet == "Hotel booking" and (hits[0].start, hits[0].end) == (0, 13)
    assert HybridSearch(index).search("   ") == []


def test_ranking_latency_on_a_realistic_corpus(index):
    """20k chunks × 768-d (≈ 2,000 documents): measured for SPEC-P4.3; generous bound for loaded CI machines."""
    import random
    rng = random.Random(7)
    words = ["report", "invoice", "meeting", "project", "budget", "design", "travel", "notes", "draft", "review"]
    dim, docs, per_doc = 768, 2000, 10
    for d in range(docs):
        texts = [" ".join(rng.choice(words) for _ in range(60)) + f" doc{d} part{c}" for c in range(per_doc)]
        index.replace_document(f"C:/docs/{d}.txt", 1, 1, "text", chunks(*texts))
    pending = index.chunks_without_vectors("m", docs * per_doc)
    index.put_vectors("m", [(p.text_hash, [rng.random() for _ in range(dim)]) for p in pending])

    class Fixed:
        model_id = "m"

        def embed_query(self, _text):
            return [0.5] * dim

    search = HybridSearch(index, Fixed())
    search.search("budget review")  # warms the in-memory matrix
    started = time.perf_counter()
    hits = search.search("invoice meeting")
    elapsed = time.perf_counter() - started
    print(f"hybrid search over {docs * per_doc} chunks: {elapsed * 1000:.0f} ms")
    assert hits and elapsed < 2.0


# --- indexer ----------------------------------------------------------------------------------------------------

@dataclass
class FakeDoc:
    kind: str
    chunks: list


class FakeSource:
    def __init__(self, fail=(), busy_after=None):
        self.calls: list[str] = []
        self._fail, self._busy_after = set(fail), busy_after

    async def extract_file(self, path):
        if self._busy_after is not None and len(self.calls) >= self._busy_after:
            raise ExtractionBusy("busy")
        self.calls.append(path)
        if Path(path).name in self._fail:
            raise FileNotAllowed("no")
        text = Path(path).read_text(encoding="utf-8")
        return FakeDoc("text", [ChunkIn(0, len(text), text)])


def make_tree(root: Path) -> None:
    (root / "notes").mkdir(parents=True)
    (root / "notes" / "a.txt").write_text("hotel booking for the trip", encoding="utf-8")
    (root / "notes" / "b.md").write_text("dog grooming invoice", encoding="utf-8")
    (root / "notes" / "photo.jpg").write_bytes(b"\xff\xd8")                       # unsupported kind
    (root / "node_modules").mkdir()
    (root / "node_modules" / "x.txt").write_text("hotel", encoding="utf-8")       # deny-listed folder


def run(indexer: ContentIndexer, folders) -> object:
    return asyncio.run(indexer.run([str(f) for f in folders]))


def test_indexer_indexes_new_skips_unchanged_reindexes_changed_and_drops_removed(tmp_path, index):
    make_tree(tmp_path / "root")
    source = FakeSource()
    indexer = ContentIndexer(index, lambda folders: source, FakeEmbedder(), DEFAULT_DENYLIST)
    first = run(indexer, [tmp_path / "root"])
    assert (first.seen, first.indexed, first.embedded, first.complete) == (2, 2, 2, True)
    assert not any("node_modules" in c for c in source.calls)
    assert [h.path.endswith("a.txt") for h in HybridSearch(index).search("hotel")] == [True]

    second = run(indexer, [tmp_path / "root"])
    assert (second.indexed, second.unchanged, second.embedded) == (0, 2, 0)

    b = tmp_path / "root" / "notes" / "b.md"
    b.write_text("cat food receipt, updated", encoding="utf-8")
    import os
    os.utime(b, ns=(time.time_ns(), time.time_ns() + 10_000_000))
    (tmp_path / "root" / "notes" / "a.txt").unlink()
    third = run(indexer, [tmp_path / "root"])
    assert (third.indexed, third.removed) == (1, 1)
    assert HybridSearch(index).search("hotel") == [] and HybridSearch(index).search("cat")


def test_indexer_counts_failures_and_respects_limits(tmp_path, index):
    make_tree(tmp_path / "root")
    failing = ContentIndexer(index, lambda f: FakeSource(fail={"a.txt"}), None, DEFAULT_DENYLIST)
    report = run(failing, [tmp_path / "root"])
    assert (report.indexed, report.failed, report.errors) == (1, 1, {"FileNotAllowed": 1})
    assert report.embeddings_available is False

    fresh = ContentIndex(tmp_path / "other.db")
    limited = ContentIndexer(fresh, lambda f: FakeSource(), None, DEFAULT_DENYLIST, IndexerOptions(max_files=1))
    report = run(limited, [tmp_path / "root"])
    assert (report.indexed, report.complete) == (1, False)

    busy = ContentIndexer(ContentIndex(tmp_path / "busy.db"), lambda f: FakeSource(busy_after=0), None,
                          DEFAULT_DENYLIST)
    assert run(busy, [tmp_path / "root"]).complete is False


def test_indexer_keeps_keyword_index_when_ollama_is_down(tmp_path, index):
    make_tree(tmp_path / "root")
    report = run(ContentIndexer(index, lambda f: FakeSource(), FakeEmbedder(available=False), DEFAULT_DENYLIST),
                 [tmp_path / "root"])
    assert report.indexed == 2 and report.embedded == 0 and report.embeddings_available is False
    assert HybridSearch(index).search("invoice")


# --- app wiring ---------------------------------------------------------------------------------------------------

def test_content_search_job_indexes_the_folders_chosen_in_settings(tmp_path, monkeypatch):
    from app.core import config
    from app.core.content_search import open_content_search
    from app.platform import Platform

    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "plan.txt").write_text("Quarterly budget review with the design team.", encoding="utf-8")
    (tmp_path / "config.toml").write_text(f"[app]\nsearch_folders = [{json.dumps(str(docs))}]\n", encoding="utf-8")

    class TmpPlatform(Platform):
        name = "tmp"

        def ensure_dirs(self):
            (tmp_path / "data").mkdir(exist_ok=True)
            return tmp_path / "data"

        def config_file(self):
            return tmp_path / "config.toml"

    monkeypatch.setattr(config, "OLLAMA_BASE_URL", "http://127.0.0.1:9")  # nothing listens: keyword-only

    async def scenario():
        async with open_content_search(TmpPlatform()) as content:
            assert content.chosen_folders() == [str(docs)]
            job = content.job()
            assert job.name == "content-index" and job.interval_s == 1800.0
            await job.job.run()
            assert content.last_report.indexed == 1 and content.last_report.embeddings_available is False
            hits = await content.search("budget")
            assert [Path(h.path).name for h in hits] == ["plan.txt"]

    asyncio.run(scenario())
    assert (tmp_path / "data" / "content.db").exists()
