"""Safe unpacking of extension release zips (SPEC-P3.3)."""
from __future__ import annotations

import stat
import zipfile
from pathlib import Path

import pytest

from app.extensions.archive import ArchiveError, ArchiveLimits, remove_tree, safe_extract


def make_zip(path: Path, entries: dict[str, bytes], *, symlink: str | None = None) -> Path:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            info = zipfile.ZipInfo(name)
            info.filename = name  # keep the raw name a hostile zip would have
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, data)
        if symlink:
            info = zipfile.ZipInfo(symlink)
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            zf.writestr(info, "/etc/passwd")
    return path


def extract(tmp_path: Path, entries: dict[str, bytes], limits: ArchiveLimits | None = None, **kw) -> Path:
    dest = tmp_path / "out"
    dest.mkdir()
    safe_extract(make_zip(tmp_path / "x.zip", entries, **kw), dest, limits)
    return dest


def test_a_normal_archive_unpacks_with_folders(tmp_path):
    dest = extract(tmp_path, {"manifest.json": b"{}", "server/": b"", "server/a/b.py": b"print(1)"})
    assert (dest / "manifest.json").read_bytes() == b"{}"
    assert (dest / "server" / "a" / "b.py").read_text() == "print(1)"


@pytest.mark.parametrize("name", ["../evil.py", "a/../../evil.py", "/abs.py", "C:/evil.py", "..\\evil.py", "a//b.py",
                                  "./a.py", "a/./b.py"])
def test_unsafe_names_are_refused_before_anything_is_written(tmp_path, name):
    with pytest.raises(ArchiveError, match="unsafe entry name"):
        extract(tmp_path, {"manifest.json": b"{}", name: b"x"})
    assert not (tmp_path / "evil.py").exists()
    assert list((tmp_path / "out").iterdir()) == []


def test_symlinks_are_refused(tmp_path):
    with pytest.raises(ArchiveError, match="symbolic links"):
        extract(tmp_path, {"manifest.json": b"{}"}, symlink="link")


def test_case_insensitive_duplicates_are_refused(tmp_path):
    with pytest.raises(ArchiveError, match="duplicate"):
        extract(tmp_path, {"Server/a.py": b"1", "server/A.py": b"2"})


def test_a_shipped_venv_is_refused(tmp_path):
    with pytest.raises(ArchiveError, match=".venv"):
        extract(tmp_path, {"manifest.json": b"{}", ".venv/Scripts/python.exe": b"MZ"})


def test_entry_count_total_size_and_ratio_are_bounded(tmp_path):
    with pytest.raises(ArchiveError, match="more than 2 entries"):
        extract(tmp_path, {"a": b"1", "b": b"2", "c": b"3"}, ArchiveLimits(max_entries=2))
    (tmp_path / "out").rmdir()
    with pytest.raises(ArchiveError, match="MiB"):
        extract(tmp_path, {"a": b"x" * 2048}, ArchiveLimits(max_total_bytes=1024, max_ratio=10_000))
    (tmp_path / "out").rmdir()
    with pytest.raises(ArchiveError, match="compressed suspiciously"):
        extract(tmp_path, {"bomb": b"\0" * 1_000_000})


def test_a_file_that_is_not_a_zip_is_refused(tmp_path):
    bad = tmp_path / "x.zip"
    bad.write_bytes(b"not a zip")
    (tmp_path / "out").mkdir()
    with pytest.raises(ArchiveError, match="not a valid zip"):
        safe_extract(bad, tmp_path / "out")


def test_remove_tree_deletes_read_only_files(tmp_path):
    folder = tmp_path / "ext"
    (folder / "sub").mkdir(parents=True)
    locked = folder / "sub" / "ro.txt"
    locked.write_text("x")
    locked.chmod(stat.S_IREAD)
    remove_tree(folder)
    assert not folder.exists()
    remove_tree(folder)  # a missing folder is fine
