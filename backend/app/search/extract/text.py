"""Extract text from bounded caller-provided bytes (SPEC-P4.2).

The caller must authorize paths, bound file reads and isolate PDF parsing in a worker process.
"""
from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from typing import Literal

ExtractionKind = Literal["text", "pdf", "docx", "pptx", "xlsx"]
EXTRACTION_KINDS = frozenset(("text", "pdf", "docx", "pptx", "xlsx"))


class ExtractionError(ValueError):
    """An input cannot be safely extracted within the requested limits."""


@dataclass(frozen=True, slots=True)
class ExtractionLimits:
    """Upper bounds for supplied bytes, returned characters and PDF pages."""

    max_input_bytes: int = 10 * 1024 * 1024
    max_output_chars: int = 2_000_000
    max_pdf_pages: int = 200
    max_archive_entries: int = 2_000
    max_uncompressed_bytes: int = 50 * 1024 * 1024
    max_document_items: int = 10_000

    def __post_init__(self) -> None:
        if min(self.max_input_bytes, self.max_output_chars, self.max_pdf_pages, self.max_archive_entries,
               self.max_uncompressed_bytes, self.max_document_items) < 1:
            raise ValueError("Extraction limits must be positive")


def _pdf_text(data: bytes, limits: ExtractionLimits) -> str:
    # Import lazily so filename search does not load the PDF parser.
    from pypdf import PdfReader

    try:
        reader = PdfReader(BytesIO(data), strict=True)
        if reader.is_encrypted:
            raise ExtractionError("Cannot extract an encrypted PDF.")
        if len(reader.pages) > limits.max_pdf_pages:
            raise ExtractionError("PDF has too many pages.")
        parts: list[str] = []
        length = 0
        for page in reader.pages:
            part = page.extract_text().strip()
            length += len(part) + bool(parts)
            if length > limits.max_output_chars:
                raise ExtractionError("Document contains too much text.")
            parts.append(part)
        return "\n".join(parts)
    except (ExtractionError, MemoryError):  # the worker replaces itself after a MemoryError
        raise
    except Exception:
        # Third-party parsers raise varied errors on malformed inputs; don't expose document data or parser details.
        raise ExtractionError("Could not read the PDF.") from None


def extract_text(data: bytes, kind: ExtractionKind, limits: ExtractionLimits | None = None) -> str:
    """Extract text or raise a user-safe error without reading paths or directly logging contents."""
    limits = limits or ExtractionLimits()
    if kind not in EXTRACTION_KINDS:
        raise ExtractionError("Unsupported document type.")
    if len(data) > limits.max_input_bytes:
        raise ExtractionError("Document is too large.")
    if kind == "pdf":
        return _pdf_text(data, limits)
    if kind in ("docx", "pptx", "xlsx"):
        from .office import extract_office

        return extract_office(data, kind, limits)
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise ExtractionError("Text must be encoded as UTF-8.") from None
    if len(text) > limits.max_output_chars:
        raise ExtractionError("Document contains too much text.")
    return text
