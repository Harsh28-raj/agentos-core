"""Bounded source-preserving document chunks for local content search (SPEC-P4.2).

Adapts the paragraph/sentence splitting approach from OpenJarvis
``src/openjarvis/connectors/chunker.py``, commit 2e3203b, Apache-2.0.
Copyright 2025 The OpenJarvis Authors; see NOTICE.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

_TOKEN = re.compile(r"\S+")
_SENTENCE_END = re.compile(r"[.!?]\s+")


@dataclass(frozen=True, slots=True)
class ChunkOptions:
    """Hard limits and maximum token overlap for source-text chunks."""

    max_chars: int = 2048
    max_tokens: int = 512
    overlap_tokens: int = 50

    def __post_init__(self) -> None:
        if self.max_chars < 1 or self.max_tokens < 1:
            raise ValueError("Chunk character and token limits must be positive")
        if not 0 <= self.overlap_tokens < self.max_tokens:
            raise ValueError("Chunk overlap must be non-negative and less than the token limit")


@dataclass(frozen=True, slots=True)
class TextChunk:
    """An exact slice of the source using half-open Unicode character offsets."""

    text: str
    start: int
    end: int


def _hard_end(text: str, start: int, options: ChunkOptions) -> int:
    end = min(len(text), start + options.max_chars)
    for count, token in enumerate(_TOKEN.finditer(text, start, end)):
        if count == options.max_tokens:
            return token.start()
    return end


def _preferred_end(text: str, start: int, end: int) -> int:
    if end == len(text):
        return end
    window = text[start:end]
    minimum = max(1, len(window) // 2)
    paragraph = window.rfind("\n\n")
    if paragraph >= 0 and paragraph + 2 >= minimum:
        return start + paragraph + 2
    sentences = list(_SENTENCE_END.finditer(window))
    if sentences and sentences[-1].end() >= minimum:
        return start + sentences[-1].end()
    spaces = list(re.finditer(r"\s+", window))
    if spaces and spaces[-1].end() >= minimum:
        return start + spaces[-1].end()
    return end


def _next_start(text: str, start: int, end: int, overlap_tokens: int) -> int:
    if not overlap_tokens:
        return end
    tokens = list(_TOKEN.finditer(text, start, end))
    if not tokens:
        return end
    candidate = tokens[max(0, len(tokens) - overlap_tokens)].start()
    # Avoid repeatedly emitting the same long token or making negligible progress.
    return candidate if candidate > start and candidate - start >= max(1, (end - start) // 4) else end


def chunk_text(text: str, options: ChunkOptions | None = None) -> list[TextChunk]:
    """Split source text into bounded overlapping slices without losing characters."""
    options = options or ChunkOptions()
    chunks: list[TextChunk] = []
    start = 0
    while start < len(text):
        end = _preferred_end(text, start, _hard_end(text, start, options))
        chunks.append(TextChunk(text[start:end], start, end))
        if end == len(text):
            break
        start = _next_start(text, start, end, options.overlap_tokens)
    return chunks
