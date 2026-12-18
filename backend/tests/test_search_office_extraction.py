"""Bounded OOXML text extraction from in-memory packages (SPEC-P4.2)."""
from __future__ import annotations

import asyncio
import struct
import tracemalloc
from io import BytesIO
from zipfile import ZIP_BZIP2, ZIP_DEFLATED, ZIP_LZMA, ZipFile

import pytest

from app.search.extract.text import ExtractionError, ExtractionLimits, extract_text
from app.search.extract.worker import ExtractionPool, PoolOptions

WORD = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
DRAW = "http://schemas.openxmlformats.org/drawingml/2006/main"
PRES = "http://schemas.openxmlformats.org/presentationml/2006/main"
SHEET = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG = "http://schemas.openxmlformats.org/package/2006/relationships"


def _zip(parts: dict[str, str]) -> bytes:
    output = BytesIO()
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
        for name, content in parts.items():
            archive.writestr(name, content)
    return output.getvalue()


def _rels(entries: str) -> str:
    return f'<Relationships xmlns="{PKG}">{entries}</Relationships>'


def _word() -> bytes:
    return _zip({"word/document.xml": f'<w:document xmlns:w="{WORD}"><w:body>'
                 '<w:p><w:r><w:t>Before</w:t></w:r></w:p><w:tbl><w:tr><w:tc>'
                 '<w:p><w:r><w:t>Cell</w:t></w:r></w:p></w:tc></w:tr></w:tbl>'
                 '<w:p><w:r><w:t>After</w:t></w:r></w:p></w:body></w:document>'})


def _presentation(target: str = "slides/slide2.xml", mode: str = "Internal") -> bytes:
    return _zip({
        "ppt/presentation.xml": f'<p:presentation xmlns:p="{PRES}" xmlns:r="{REL}"><p:sldIdLst>'
                                '<p:sldId r:id="r2"/><p:sldId r:id="r1"/></p:sldIdLst></p:presentation>',
        "ppt/_rels/presentation.xml.rels": _rels(
            f'<Relationship Id="r2" Type="{REL}/slide" Target="{target}" TargetMode="{mode}"/>'
            f'<Relationship Id="r1" Type="{REL}/slide" Target="slides/slide1.xml"/>'),
        "ppt/slides/slide1.xml": f'<p:sld xmlns:p="{PRES}" xmlns:a="{DRAW}"><a:p><a:r><a:t>Last</a:t>'
                                 '</a:r></a:p></p:sld>',
        "ppt/slides/slide2.xml": f'<p:sld xmlns:p="{PRES}" xmlns:a="{DRAW}"><a:p><a:r><a:t>First</a:t>'
                                 '</a:r></a:p></p:sld>',
    })


def _spreadsheet() -> bytes:
    return _zip({
        "xl/workbook.xml": f'<workbook xmlns="{SHEET}" xmlns:r="{REL}"><sheets>'
                           '<sheet name="Data" sheetId="1" r:id="r1"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": _rels(f'<Relationship Id="r1" Type="{REL}/worksheet" Target="worksheets/sheet1.xml"/>'
                                            f'<Relationship Id="strings" Type="{REL}/sharedStrings" Target="sharedStrings.xml"/>'),
        "xl/sharedStrings.xml": f'<sst xmlns="{SHEET}"><si><t>Shared</t></si></sst>',
        "xl/worksheets/sheet1.xml": f'<worksheet xmlns="{SHEET}"><sheetData><row>'
                                    '<c t="s"><v>0</v></c><c t="inlineStr"><is><t>Inline</t></is></c>'
                                    '<c><f>1+2</f><v>3</v></c></row></sheetData></worksheet>',
    })


def test_extracts_word_body_and_table_in_document_order():
    assert extract_text(_word(), "docx") == "Before\nCell\nAfter"


def test_nested_word_paragraph_is_not_duplicated():
    data = _zip({"word/document.xml": f'<w:document xmlns:w="{WORD}"><w:body><w:p><w:r><w:t>Outer</w:t>'
                 '<w:txbxContent><w:p><w:r><w:t>Inner</w:t></w:r></w:p></w:txbxContent>'
                 '</w:r></w:p></w:body></w:document>'})
    assert extract_text(data, "docx") == "Outer\nInner"


def test_extracts_presentation_in_relationship_order():
    assert extract_text(_presentation(), "pptx") == "First\nLast"


def test_extracts_spreadsheet_strings_and_cached_values():
    assert extract_text(_spreadsheet(), "xlsx") == "Shared\nInline\n3"


def test_shared_strings_follow_internal_relationship_not_a_fixed_path():
    data = _zip({
        "xl/workbook.xml": f'<workbook xmlns="{SHEET}" xmlns:r="{REL}"><sheets>'
                           '<sheet name="Data" sheetId="1" r:id="r1"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": _rels(
            f'<Relationship Id="r1" Type="{REL}/worksheet" Target="worksheets/sheet1.xml"/>'
            f'<Relationship Id="strings" Type="{REL}/sharedStrings" Target="strings/custom.xml"/>'),
        "xl/strings/custom.xml": f'<sst xmlns="{SHEET}"><si><t>Custom</t></si></sst>',
        "xl/worksheets/sheet1.xml": f'<worksheet xmlns="{SHEET}"><sheetData><row>'
                                    '<c t="s"><v>0</v></c></row></sheetData></worksheet>',
    })
    assert extract_text(data, "xlsx") == "Custom"


def test_missing_and_invalid_shared_string_references_are_rejected():
    data = _zip({
        "xl/workbook.xml": f'<workbook xmlns="{SHEET}" xmlns:r="{REL}"><sheets>'
                           '<sheet name="Data" sheetId="1" r:id="r1"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": _rels(f'<Relationship Id="r1" Type="{REL}/worksheet" Target="worksheets/s.xml"/>'),
        "xl/worksheets/s.xml": f'<worksheet xmlns="{SHEET}"><sheetData><row>'
                               '<c t="s"><v>0</v></c></row></sheetData></worksheet>',
    })
    with pytest.raises(ExtractionError, match="document"):
        extract_text(data, "xlsx")


@pytest.mark.parametrize("kind", ["docx", "pptx", "xlsx"])
def test_rejects_invalid_office_archives(kind):
    with pytest.raises(ExtractionError, match="document"):
        extract_text(b"bad zip", kind)


@pytest.mark.parametrize("target,mode", [("../../secret.xml", "Internal"), ("https://example.com/x", "External")])
def test_rejects_external_or_escaping_relationships(target, mode):
    with pytest.raises(ExtractionError, match="document"):
        extract_text(_presentation(target, mode), "pptx")


def test_rejects_dtd_and_entity_declarations():
    data = _zip({"word/document.xml": f'<!DOCTYPE x [<!ENTITY a "bad">]><w:document xmlns:w="{WORD}"/>'})
    with pytest.raises(ExtractionError, match="document"):
        extract_text(data, "docx")


def test_rejects_entity_declarations_hidden_in_utf16():
    """UTF-16 without a BOM is valid UTF-8 full of NULs: the text check misses it, but expat still detects it."""
    xml = (f'<!DOCTYPE x [<!ENTITY a "expanded">]><w:document xmlns:w="{WORD}"><w:body><w:p><w:r><w:t>&a;</w:t>'
           '</w:r></w:p></w:body></w:document>')
    output = BytesIO()
    with ZipFile(output, "w") as archive:
        archive.writestr("word/document.xml", xml.encode("utf-16-le"))
    with pytest.raises(ExtractionError, match="document XML"):
        extract_text(output.getvalue(), "docx")


def _bomb_with_a_false_size(unpacked_bytes: int) -> bytes:
    output = BytesIO()
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", b" " * unpacked_bytes)
    data = bytearray(output.getvalue())
    claimed = struct.pack("<I", 100)
    data[22:26] = claimed  # uncompressed size in the local header...
    central = data.index(b"PK\x01\x02")
    data[central + 24:central + 28] = claimed  # ...and in the central directory
    return bytes(data)


def test_a_false_size_in_the_archive_does_not_unpack_a_bomb():
    data = _bomb_with_a_false_size(60_000_000)
    tracemalloc.start()
    try:
        with pytest.raises(ExtractionError, match="document"):
            extract_text(data, "docx")
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert peak < 5_000_000


@pytest.mark.parametrize("method", [ZIP_BZIP2, ZIP_LZMA])
def test_rejects_compression_that_cannot_be_unpacked_in_bounded_steps(method):
    """Office files only use stored / deflate; zipfile unpacks the other methods without an output limit."""
    output = BytesIO()
    with ZipFile(output, "w", compression=method) as archive:
        archive.writestr("word/document.xml", "<x/>")
    with pytest.raises(ExtractionError, match="archive"):
        extract_text(output.getvalue(), "docx")


def test_rejects_duplicate_archive_members():
    output = BytesIO()
    with ZipFile(output, "w") as archive:
        archive.writestr("word/document.xml", "first")
        with pytest.warns(UserWarning, match="Duplicate name"):
            archive.writestr("word/document.xml", "second")
    with pytest.raises(ExtractionError, match="archive"):
        extract_text(output.getvalue(), "docx")


def test_office_extraction_runs_in_a_spawned_worker():
    async def run():
        pool = ExtractionPool(PoolOptions(max_workers=1, max_pending=1))
        try:
            assert await pool.extract(_word(), "docx") == "Before\nCell\nAfter"
        finally:
            await pool.close()

    asyncio.run(run())


def test_office_limits():
    data = _word()
    with pytest.raises(ExtractionError, match="archive"):
        extract_text(data, "docx", ExtractionLimits(max_uncompressed_bytes=30))
    with pytest.raises(ExtractionError, match="too much text"):
        extract_text(data, "docx", ExtractionLimits(max_output_chars=3))
    with pytest.raises(ExtractionError, match="too many items"):
        extract_text(data, "docx", ExtractionLimits(max_document_items=1))
    with pytest.raises(ExtractionError, match="archive"):
        extract_text(_presentation(), "pptx", ExtractionLimits(max_archive_entries=1))
