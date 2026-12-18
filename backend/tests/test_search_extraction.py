"""Content extraction from caller-provided text and PDF bytes (SPEC-P4.2)."""
from __future__ import annotations

from io import BytesIO

import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.search.extract.text import ExtractionError, ExtractionLimits, extract_text


def _pdf(*pages: str, password: str | None = None) -> bytes:
    writer = PdfWriter()
    for text in pages:
        page = writer.add_blank_page(width=200, height=200)
        font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                                 NameObject("/Subtype"): NameObject("/Type1"),
                                 NameObject("/BaseFont"): NameObject("/Helvetica")})
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({
            NameObject("/F1"): writer._add_object(font),
        })})
        stream = DecodedStreamObject()
        stream.set_data(f"BT /F1 12 Tf 10 100 Td ({text}) Tj ET".encode("ascii"))
        page[NameObject("/Contents")] = writer._add_object(stream)
    if password:
        writer.encrypt(password)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def test_extracts_utf8_text_without_changing_content():
    assert extract_text("Hello café\n".encode(), "text") == "Hello café\n"


def test_extracts_text_from_multiple_pdf_pages():
    assert extract_text(_pdf("First page", "Second page"), "pdf") == "First page\nSecond page"


@pytest.mark.parametrize("data,kind,message", [
    (b"\xff", "text", "UTF-8"),
    (b"not a PDF", "pdf", "PDF"),
    (b"x", "other", "Unsupported"),
])
def test_invalid_input_has_a_safe_error(data, kind, message):
    with pytest.raises(ExtractionError, match=message):
        extract_text(data, kind)


def test_encrypted_pdf_is_rejected():
    with pytest.raises(ExtractionError, match="encrypted"):
        extract_text(_pdf("Secret", password="password"), "pdf")


def test_input_output_and_page_limits_are_enforced():
    with pytest.raises(ExtractionError, match="too large"):
        extract_text(b"1234", "text", ExtractionLimits(max_input_bytes=3))
    with pytest.raises(ExtractionError, match="too much text"):
        extract_text(b"1234", "text", ExtractionLimits(max_output_chars=3))
    with pytest.raises(ExtractionError, match="too much text"):
        extract_text(_pdf("four"), "pdf", ExtractionLimits(max_output_chars=3))
    with pytest.raises(ExtractionError, match="too many pages"):
        extract_text(_pdf("one", "two"), "pdf", ExtractionLimits(max_pdf_pages=1))


@pytest.mark.parametrize("field", ["max_input_bytes", "max_output_chars", "max_pdf_pages", "max_archive_entries",
                                  "max_uncompressed_bytes", "max_document_items"])
def test_invalid_limits_are_rejected(field):
    with pytest.raises(ValueError):
        ExtractionLimits(**{field: 0})


@pytest.mark.parametrize("kind,parser", [("pdf", "pypdf.PdfReader"), ("docx", "app.search.extract.office.ZipFile")])
def test_running_out_of_memory_reaches_the_worker(monkeypatch, kind, parser):
    """The worker replaces itself after a MemoryError, so the extractors must not turn it into an ordinary error."""
    def out_of_memory(*_args, **_kwargs):
        raise MemoryError

    monkeypatch.setattr(parser, out_of_memory)
    with pytest.raises(MemoryError):
        extract_text(b"data", kind)
