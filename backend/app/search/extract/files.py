"""Authorized, bounded reads of files the user chose for content search (SPEC-P4.2).

A path is read only when its real location (links resolved) is inside one of the chosen folders, no folder on the
way and not the file itself is deny-listed (secrets, system and noise paths: `denylist.py`), it is a regular file of
a supported type, and it fits the byte limit. The file opened is checked to be the one that was authorized.
"""
from __future__ import annotations

import os
import stat
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import PurePath

from ..denylist import DenyList
from ..drives import is_within, normalize_root
from .text import ExtractionError, ExtractionKind

_DOCUMENT_KINDS: dict[str, ExtractionKind] = {".pdf": "pdf", ".docx": "docx", ".pptx": "pptx", ".xlsx": "xlsx"}
TEXT_SUFFIXES = frozenset((
    ".txt", ".md", ".markdown", ".rst", ".csv", ".tsv", ".log", ".json", ".yaml", ".yml", ".toml", ".ini", ".cfg",
    ".xml", ".html", ".htm", ".css", ".scss", ".sql", ".py", ".ipynb", ".js", ".jsx", ".ts", ".tsx", ".java", ".kt",
    ".c", ".h", ".cpp", ".hpp", ".cs", ".go", ".rs", ".rb", ".php", ".swift", ".sh", ".ps1", ".bat", ".lua", ".r",
))


class FileNotAllowed(PermissionError):
    """The path is outside the chosen folders, deny-listed, or not a supported regular file."""


@dataclass(frozen=True, slots=True)
class AuthorizedFile:
    path: str  # real path
    kind: ExtractionKind
    data: bytes


def _same(a: str, b: str) -> bool:
    return os.path.normcase(a) == os.path.normcase(b)


def kind_for(name: str) -> ExtractionKind | None:
    """The extraction kind for a file name, or None when content search does not read this type."""
    suffix = PurePath(name).suffix.lower()
    if suffix in TEXT_SUFFIXES:
        return "text"
    return _DOCUMENT_KINDS.get(suffix)


class FileAccess:
    """Reads files under the chosen folders only. Blocking: call it from a worker thread."""

    def __init__(self, roots: Iterable[str], deny: DenyList) -> None:
        self._roots = tuple(os.path.realpath(normalize_root(r)) for r in roots)
        self._deny = deny

    def read(self, path: str | os.PathLike[str], max_bytes: int) -> AuthorizedFile:
        real = os.path.realpath(path)
        self._authorize(real)
        kind = kind_for(real)
        if kind is None:
            raise FileNotAllowed("Content search does not read this file type.")
        try:
            expected = os.stat(real)
            if not stat.S_ISREG(expected.st_mode):
                raise FileNotAllowed("Only regular files can be read.")
            with open(real, "rb") as handle:
                opened = os.fstat(handle.fileno())
                if (opened.st_dev, opened.st_ino) != (expected.st_dev, expected.st_ino):
                    raise FileNotAllowed("The file changed while it was being opened.")
                data = handle.read(max_bytes + 1)
        except FileNotFoundError:
            raise FileNotAllowed("The file no longer exists.") from None
        except FileNotAllowed:
            raise
        except OSError:
            raise ExtractionError("Could not open the file.") from None
        if len(data) > max_bytes:
            raise ExtractionError("Document is too large.")
        return AuthorizedFile(real, kind, data)

    def _authorize(self, real: str) -> None:
        root = next((r for r in self._roots if is_within(r, real) and not _same(r, real)), None)
        if root is None:
            raise FileNotAllowed("The file is not in a folder chosen for content search.")
        parent = os.path.dirname(real)
        while not _same(parent, root):  # every folder strictly below the chosen root
            if self._deny.skip_dir(os.path.basename(parent), parent):
                raise FileNotAllowed("The file is in an excluded folder.")
            parent = os.path.dirname(parent)
        if self._deny.skip_file(os.path.basename(real)):
            raise FileNotAllowed("The file is excluded from search.")
