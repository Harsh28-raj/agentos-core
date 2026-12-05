"""File → cached text → chunks (SPEC-P4.2). Parsing is faked here; real workers are tested in the pool tests."""
from __future__ import annotations

import asyncio

import pytest

from app.search import DEFAULT_DENYLIST
from app.search.extract import pipeline
from app.search.extract.cache import ContentCache, cache_key
from app.search.extract.chunking import ChunkOptions
from app.search.extract.files import FileAccess, FileNotAllowed
from app.search.extract.text import ExtractionError, ExtractionLimits, extract_text


class FakeExtractor:
    def __init__(self, fail: bool = False) -> None:
        self.calls = 0
        self.fail = fail

    async def extract(self, data, kind, limits=None):
        self.calls += 1
        if self.fail:
            raise ExtractionError("Could not read the PDF.")
        return extract_text(data, "text", limits) if kind == "text" else f"{kind} text"


def _setup(tmp_path, extractor=None, options=None):
    docs = tmp_path / "docs"
    docs.mkdir(exist_ok=True)
    extractor = extractor or FakeExtractor()
    access = FileAccess([str(docs)], DEFAULT_DENYLIST)
    service = pipeline.ContentExtractor(access, ContentCache(tmp_path / "cache" / "content.db"), extractor, options)
    return docs, extractor, service


def test_extracts_chunks_and_reuses_the_cache(tmp_path):
    docs, extractor, service = _setup(tmp_path, options=pipeline.ContentOptions(
        chunks=ChunkOptions(max_chars=20, max_tokens=5, overlap_tokens=0)))
    (docs / "notes.md").write_text("one two three. four five six. seven eight nine.", encoding="utf-8")
    first = asyncio.run(service.extract_file(docs / "notes.md"))
    assert (first.kind, first.cached) == ("text", False)
    assert len(first.chunks) > 1
    assert "".join(c.text for c in first.chunks).replace(" ", "") == "onetwothree.fourfivesix.seveneightnine."
    second = asyncio.run(service.extract_file(docs / "notes.md"))
    assert second.cached and second.chunks == first.chunks
    assert extractor.calls == 1


def test_changed_content_is_extracted_again(tmp_path):
    docs, extractor, service = _setup(tmp_path)
    (docs / "a.txt").write_text("first", encoding="utf-8")
    asyncio.run(service.extract_file(docs / "a.txt"))
    (docs / "a.txt").write_text("second", encoding="utf-8")
    result = asyncio.run(service.extract_file(docs / "a.txt"))
    assert [c.text for c in result.chunks] == ["second"]
    assert extractor.calls == 2


def test_oversized_cached_text_is_not_trusted(tmp_path):
    limits = ExtractionLimits(max_output_chars=5)
    docs, extractor, service = _setup(tmp_path, options=pipeline.ContentOptions(limits=limits))
    (docs / "a.txt").write_bytes(b"ok")
    cache = ContentCache(tmp_path / "cache" / "content.db")
    cache.put(cache_key(b"ok", "text", pipeline.extraction_revision("text"), limits), "far too long")
    result = asyncio.run(service.extract_file(docs / "a.txt"))
    assert [c.text for c in result.chunks] == ["ok"] and not result.cached


def test_failures_are_not_cached_and_refused_files_are_never_parsed(tmp_path):
    docs, extractor, service = _setup(tmp_path, FakeExtractor(fail=True))
    (docs / "bad.pdf").write_bytes(b"%PDF broken")
    for _ in range(2):
        with pytest.raises(ExtractionError):
            asyncio.run(service.extract_file(docs / "bad.pdf"))
    assert extractor.calls == 2
    (docs / ".env").write_text("SECRET=1", encoding="utf-8")
    with pytest.raises(FileNotAllowed):
        asyncio.run(service.extract_file(docs / ".env"))
    assert extractor.calls == 2


def test_pdf_cache_key_follows_the_parser_version(monkeypatch):
    monkeypatch.setattr(pipeline, "version", lambda _name: "9.9")
    assert pipeline.extraction_revision("pdf").endswith("pypdf-9.9")

    def unexpected(_name):
        raise AssertionError("Office and text extraction must not look up the PDF parser")

    monkeypatch.setattr(pipeline, "version", unexpected)
    assert pipeline.extraction_revision("docx") == pipeline.EXTRACTOR_REVISION
