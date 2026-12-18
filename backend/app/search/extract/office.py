"""Extract basic OOXML text from bounded bytes without following external relationships (SPEC-P4.2).

This is a deliberately limited reader, not a general Office renderer. It must run in a resource-limited worker.
"""
from __future__ import annotations

import posixpath
import xml.etree.ElementTree as ET
from io import BytesIO
from typing import Literal
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

from .text import ExtractionError, ExtractionLimits

_WORD = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_DRAW = "http://schemas.openxmlformats.org/drawingml/2006/main"
_PRES = "http://schemas.openxmlformats.org/presentationml/2006/main"
_SHEET = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PKG = "http://schemas.openxmlformats.org/package/2006/relationships"
# The only methods Office files use. zipfile unpacks the others (bzip2, LZMA) without an output limit.
_COMPRESSION = frozenset((ZIP_STORED, ZIP_DEFLATED))


def _tag(namespace: str, name: str) -> str:
    return f"{{{namespace}}}{name}"


class _Output:
    def __init__(self, limits: ExtractionLimits) -> None:
        self._limits = limits
        self._items = 0
        self._size = 0
        self._parts: list[str] = []

    def count(self) -> None:
        self._items += 1
        if self._items > self._limits.max_document_items:
            raise ExtractionError("Document has too many items.")

    def add(self, text: str) -> None:
        self.count()
        if not text:
            return
        self._size += len(text) + bool(self._parts)
        if self._size > self._limits.max_output_chars:
            raise ExtractionError("Document contains too much text.")
        self._parts.append(text)

    def result(self) -> str:
        return "\n".join(self._parts)


def _preflight(archive: ZipFile, limits: ExtractionLimits) -> None:
    entries = archive.infolist()
    if len(entries) > limits.max_archive_entries or sum(entry.file_size for entry in entries) > limits.max_uncompressed_bytes:
        raise ExtractionError("Document archive is too large.")
    names = [entry.filename for entry in entries]
    if (len(names) != len(set(names)) or any(entry.flag_bits & 1 for entry in entries)
            or any(entry.compress_type not in _COMPRESSION for entry in entries)):
        raise ExtractionError("Cannot read the document archive.")


def _read(archive: ZipFile, name: str) -> bytes:
    """At most the declared size is unpacked: `ZipFile.read()` unpacks everything first and then cuts it to that size,
    so a false size in the header would get past `max_uncompressed_bytes`."""
    info = archive.getinfo(name)
    with archive.open(info) as part:
        return part.read(info.file_size + 1)


def _xml(archive: ZipFile, name: str) -> ET.Element:
    data = _read(archive, name).decode("utf-8-sig")
    upper = data.upper()
    # NUL is never valid in UTF-8 XML. It means UTF-16 without a BOM: the checks below would miss its declarations,
    # but expat detects the encoding by itself and would expand them.
    if "\0" in data or "<!DOCTYPE" in upper or "<!ENTITY" in upper:
        raise ExtractionError("Cannot read the document XML.")
    return ET.fromstring(data)


def _text(element: ET.Element, namespace: str) -> str:
    parts: list[str] = []
    stack = [element]
    while stack:
        node = stack.pop()
        if node is not element and node.tag == _tag(namespace, "p"):
            continue  # Nested paragraphs are visited separately by the caller.
        if node.tag == _tag(namespace, "t"):
            parts.append(node.text or "")
        elif node.tag == _tag(namespace, "tab"):
            parts.append("\t")
        elif node.tag in (_tag(namespace, "br"), _tag(namespace, "cr")):
            parts.append("\n")
        stack.extend(reversed(list(node)))
    return "".join(parts)


def _word(archive: ZipFile, output: _Output) -> None:
    root = _xml(archive, "word/document.xml")
    if root.tag != _tag(_WORD, "document"):
        raise ExtractionError("Cannot read the document.")
    body = root.find(_tag(_WORD, "body"))
    if body is None:
        raise ExtractionError("Cannot read the document.")
    for paragraph in body.iter(_tag(_WORD, "p")):
        output.add(_text(paragraph, _WORD))


def _relationships(archive: ZipFile, path: str) -> dict[str, tuple[str, str, str]]:
    root = _xml(archive, path)
    if root.tag != _tag(_PKG, "Relationships"):
        raise ExtractionError("Cannot read the document relationships.")
    result: dict[str, tuple[str, str, str]] = {}
    for relation in root.findall(_tag(_PKG, "Relationship")):
        key = relation.attrib["Id"]
        if key in result:
            raise ExtractionError("Cannot read the document relationships.")
        result[key] = (relation.attrib.get("Target", ""), relation.attrib.get("TargetMode", "Internal"),
                       relation.attrib.get("Type", ""))
    return result


def _part_path(relation: tuple[str, str, str], prefix: str, expected_type: str) -> str:
    target, mode, kind = relation
    if (mode.lower() != "internal" or not kind.endswith("/" + expected_type) or not target
            or "\\" in target or ":" in target or "?" in target or "#" in target):
        raise ExtractionError("Cannot read the document relationship.")
    path = posixpath.normpath(target.lstrip("/") if target.startswith("/") else posixpath.join(prefix, target))
    if not path.startswith(prefix + "/"):
        raise ExtractionError("Cannot read the document relationship.")
    return path


def _presentation(archive: ZipFile, output: _Output) -> None:
    root = _xml(archive, "ppt/presentation.xml")
    if root.tag != _tag(_PRES, "presentation"):
        raise ExtractionError("Cannot read the document.")
    relations = _relationships(archive, "ppt/_rels/presentation.xml.rels")
    for slide_id in root.iter(_tag(_PRES, "sldId")):
        output.count()
        path = _part_path(relations[slide_id.attrib[_tag(_REL, "id")]], "ppt", "slide")
        slide = _xml(archive, path)
        if slide.tag != _tag(_PRES, "sld"):
            raise ExtractionError("Cannot read the document.")
        for paragraph in slide.iter(_tag(_DRAW, "p")):
            output.add(_text(paragraph, _DRAW))


def _shared_strings(archive: ZipFile, output: _Output, relations: dict[str, tuple[str, str, str]]) -> list[str]:
    matches = [relation for relation in relations.values() if relation[2].endswith("/sharedStrings")]
    if not matches:
        return []
    if len(matches) != 1:
        raise ExtractionError("Cannot read the document relationships.")
    root = _xml(archive, _part_path(matches[0], "xl", "sharedStrings"))
    if root.tag != _tag(_SHEET, "sst"):
        raise ExtractionError("Cannot read the document.")
    values: list[str] = []
    for item in root.findall(_tag(_SHEET, "si")):
        output.count()
        values.append(_text(item, _SHEET))
    return values


def _cell_text(cell: ET.Element, strings: list[str]) -> str:
    kind = cell.get("t", "n")
    if kind == "inlineStr":
        return _text(cell, _SHEET)
    raw = cell.findtext(_tag(_SHEET, "v"), default="")
    if kind == "s":
        index = int(raw)
        if index < 0 or index >= len(strings):
            raise ExtractionError("Cannot read the document.")
        return strings[index]
    if kind == "b":
        return {"0": "FALSE", "1": "TRUE"}[raw]
    return raw


def _spreadsheet(archive: ZipFile, output: _Output) -> None:
    root = _xml(archive, "xl/workbook.xml")
    if root.tag != _tag(_SHEET, "workbook"):
        raise ExtractionError("Cannot read the document.")
    relations = _relationships(archive, "xl/_rels/workbook.xml.rels")
    strings = _shared_strings(archive, output, relations)
    for sheet in root.iter(_tag(_SHEET, "sheet")):
        output.count()
        relation = relations[sheet.attrib[_tag(_REL, "id")]]
        if relation[2].endswith("/chartsheet") and relation[1].lower() == "internal":
            continue  # charts have no cell text
        path = _part_path(relation, "xl", "worksheet")
        worksheet = _xml(archive, path)
        if worksheet.tag != _tag(_SHEET, "worksheet"):
            raise ExtractionError("Cannot read the document.")
        for cell in worksheet.iter(_tag(_SHEET, "c")):
            output.add(_cell_text(cell, strings))


def extract_office(data: bytes, kind: Literal["docx", "pptx", "xlsx"], limits: ExtractionLimits) -> str:
    """Extract basic Office text without paths or network; not a replacement for worker isolation."""
    try:
        with ZipFile(BytesIO(data)) as archive:
            _preflight(archive, limits)
            output = _Output(limits)
            {"docx": _word, "pptx": _presentation, "xlsx": _spreadsheet}[kind](archive, output)
            return output.result()
    except (ExtractionError, MemoryError):  # the worker replaces itself after a MemoryError
        raise
    except Exception:
        # Untrusted parsers can raise varied exceptions; do not leak file content or parser details.
        raise ExtractionError("Could not read the document.") from None
