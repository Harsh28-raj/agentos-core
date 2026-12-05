"""Bounded, source-preserving document chunks for local content search (SPEC-P4.2)."""
from __future__ import annotations

import random

import pytest

from app.search.extract.chunking import ChunkOptions, chunk_text


def test_empty_and_whitespace_inputs_are_preserved():
    assert chunk_text("") == []
    assert [chunk.text for chunk in chunk_text("   \n ")] == ["   \n "]


def test_chunks_preserve_source_offsets_cover_text_and_overlap():
    text = "First paragraph here. Second sentence follows.\n\nAnother paragraph with words."
    chunks = chunk_text(text, ChunkOptions(max_chars=32, max_tokens=5, overlap_tokens=1))
    assert len(chunks) > 1
    assert chunks[0].start == 0 and chunks[-1].end == len(text)
    assert all(chunk.text == text[chunk.start:chunk.end] for chunk in chunks)
    assert all(0 < len(chunk.text) <= 32 and len(chunk.text.split()) <= 5 for chunk in chunks)
    assert all(left.start < right.start <= left.end for left, right in zip(chunks, chunks[1:], strict=False))
    assert any(right.start < left.end for left, right in zip(chunks, chunks[1:], strict=False))


def test_long_unbroken_unicode_text_always_progresses():
    text = "🐈" * 49 + "é" * 20
    chunks = chunk_text(text, ChunkOptions(max_chars=7, max_tokens=2, overlap_tokens=1))
    assert len(chunks) < len(text)
    assert all(chunk.text == text[chunk.start:chunk.end] and len(chunk.text) <= 7 for chunk in chunks)
    assert chunks[-1].end == len(text)
    assert all(left.start < right.start <= left.end for left, right in zip(chunks, chunks[1:], strict=False))


@pytest.mark.parametrize("options", [
    {"max_chars": 0}, {"max_tokens": 0}, {"overlap_tokens": -1},
    {"max_tokens": 3, "overlap_tokens": 3},
])
def test_invalid_limits_are_rejected(options):
    with pytest.raises(ValueError):
        ChunkOptions(**options)


def test_prefers_paragraph_boundary_without_losing_whitespace():
    text = "First paragraph.\n\nSecond paragraph has more text."
    chunks = chunk_text(text, ChunkOptions(max_chars=24, max_tokens=10, overlap_tokens=0))
    assert chunks[0].text.endswith("\n\n")
    assert "".join(chunk.text for chunk in chunks) == text


def test_varied_text_preserves_coverage_and_limits():
    rng = random.Random(42)
    for _ in range(100):
        text = "".join(rng.choices("abé🐈 .\n\t", k=rng.randint(0, 300)))
        max_chars = rng.randint(1, 40)
        max_tokens = rng.randint(1, 8)
        options = ChunkOptions(max_chars, max_tokens, rng.randrange(max_tokens))
        chunks = chunk_text(text, options)
        if not text:
            assert not chunks
            continue
        assert chunks[0].start == 0 and chunks[-1].end == len(text)
        assert all(chunk.text == text[chunk.start:chunk.end] for chunk in chunks)
        assert all(len(chunk.text) <= max_chars and len(chunk.text.split()) <= max_tokens for chunk in chunks)
        assert all(left.start < right.start <= left.end for left, right in zip(chunks, chunks[1:], strict=False))
