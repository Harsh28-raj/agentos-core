"""Authorized, bounded file reads for content search (SPEC-P4.2)."""
from __future__ import annotations

import os

import pytest

from app.search import DEFAULT_DENYLIST
from app.search.extract.files import FileAccess, FileNotAllowed, kind_for
from app.search.extract.text import ExtractionError


@pytest.fixture()
def tree(tmp_path):
    docs = tmp_path / "docs"
    (docs / "notes").mkdir(parents=True)
    (docs / "notes" / "plan.md").write_text("# Plan", encoding="utf-8")
    (docs / "report.pdf").write_bytes(b"%PDF-1.7")
    (docs / "node_modules").mkdir()
    (docs / "node_modules" / "readme.md").write_text("vendored", encoding="utf-8")
    (docs / ".env").write_text("SECRET=1", encoding="utf-8")
    (docs / "photo.jpg").write_bytes(b"\xff\xd8")
    (docs / "folder.txt").mkdir()
    (tmp_path / "outside.txt").write_text("not chosen", encoding="utf-8")
    return tmp_path


def _access(tree) -> FileAccess:
    return FileAccess([str(tree / "docs")], DEFAULT_DENYLIST)


def test_reads_a_supported_file_under_a_chosen_folder(tree):
    file = _access(tree).read(tree / "docs" / "notes" / "plan.md", max_bytes=1000)
    assert (file.kind, file.data) == ("text", b"# Plan")
    assert os.path.normcase(file.path) == os.path.normcase(os.path.realpath(tree / "docs" / "notes" / "plan.md"))
    assert _access(tree).read(tree / "docs" / "report.pdf", max_bytes=1000).kind == "pdf"


@pytest.mark.parametrize("path", [
    "outside.txt",                       # not in a chosen folder
    "docs/notes/../../outside.txt",      # traversal out of it
    "docs",                              # the chosen folder itself
    "docs/node_modules/readme.md",       # deny-listed folder on the way
    "docs/.env",                         # secret file name
    "docs/photo.jpg",                    # unsupported type
    "docs/folder.txt",                   # a directory, not a regular file
    "docs/missing.txt",                  # gone
])
def test_refuses_paths_that_are_not_authorized(tree, path):
    with pytest.raises(FileNotAllowed):
        _access(tree).read(tree / path, max_bytes=1000)


def test_link_that_leaves_the_chosen_folder_is_refused(tree):
    link = tree / "docs" / "escape.txt"
    try:
        link.symlink_to(tree / "outside.txt")
    except OSError:
        pytest.skip("creating symlinks needs Developer Mode or admin on Windows")
    with pytest.raises(FileNotAllowed):
        _access(tree).read(link, max_bytes=1000)


def test_reads_are_bounded(tree):
    with pytest.raises(ExtractionError, match="too large"):
        _access(tree).read(tree / "docs" / "notes" / "plan.md", max_bytes=3)


@pytest.mark.parametrize(("name", "kind"), [
    ("a.TXT", "text"), ("b.py", "text"), ("c.Md", "text"), ("d.pdf", "pdf"), ("e.docx", "docx"),
    ("f.pptx", "pptx"), ("g.xlsx", "xlsx"), ("h.doc", None), ("i.exe", None), ("noext", None),
])
def test_kind_for_maps_supported_suffixes(name, kind):
    assert kind_for(name) == kind
