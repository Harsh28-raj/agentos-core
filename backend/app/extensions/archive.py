"""Safe unpacking of an extension release zip (SPEC-P3.3).

The zip comes from the network. Even signed, it is unpacked defensively: names must be plain relative paths (no
traversal, drive letters, `:` or `\\`), no symlinks, no duplicates (case-insensitive, Windows folders are), nothing
under `.venv/` (environments are built here, never shipped), and bounded entry count, size and compression ratio, so
a zip bomb fails before it fills the disk. Pure: no app knowledge.
"""
from __future__ import annotations

import os
import shutil
import stat
import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path

from .envs import VENV_DIRNAME

_COPY_CHUNK = 1 << 16


class ArchiveError(ValueError):
    """The archive is unsafe or malformed. Messages are user-safe."""


@dataclass(frozen=True, slots=True)
class ArchiveLimits:
    max_entries: int = 2_000
    max_total_bytes: int = 200 * 1024 * 1024  # unpacked
    max_ratio: int = 200  # per entry: uncompressed / compressed


def safe_extract(archive: Path, dest: Path, limits: ArchiveLimits | None = None) -> None:
    """Unpacks `archive` into the existing, empty folder `dest`. Raises `ArchiveError`; on error `dest` may hold a
    partial copy (the caller removes its staging folder)."""
    limits = limits or ArchiveLimits()
    try:
        with zipfile.ZipFile(archive) as zf:
            members = _checked_members(zf, limits)
            for info in members:
                _extract_one(zf, info, dest, limits)
    except zipfile.BadZipFile:
        raise ArchiveError("the download is not a valid zip file") from None


def _checked_members(zf: zipfile.ZipFile, limits: ArchiveLimits) -> list[zipfile.ZipInfo]:
    infos = zf.infolist()
    if len(infos) > limits.max_entries:
        raise ArchiveError(f"the archive has more than {limits.max_entries} entries")
    seen: set[str] = set()
    total = 0
    for info in infos:
        parts = _parts(info.filename)
        key = "/".join(parts).casefold()
        if key in seen:
            raise ArchiveError(f"duplicate entry {info.filename!r}")
        seen.add(key)
        if parts[0].casefold() == VENV_DIRNAME:
            raise ArchiveError("the archive must not contain a .venv folder")
        if stat.S_ISLNK(info.external_attr >> 16):
            raise ArchiveError(f"symbolic links are not allowed ({info.filename!r})")
        total += info.file_size
        if total > limits.max_total_bytes:
            raise ArchiveError(f"the archive unpacks to more than {limits.max_total_bytes // (1024 * 1024)} MiB")
        if info.file_size > limits.max_ratio * max(info.compress_size, 1):
            raise ArchiveError(f"entry {info.filename!r} is compressed suspiciously well")
    return infos


def _parts(name: str) -> tuple[str, ...]:
    if "\\" in name or ":" in name or name.startswith("/"):
        raise ArchiveError(f"unsafe entry name {name!r}")
    segments = (name[:-1] if name.endswith("/") else name).split("/")
    if any(s in ("", ".", "..") for s in segments):
        raise ArchiveError(f"unsafe entry name {name!r}")
    return tuple(segments)


def _extract_one(zf: zipfile.ZipFile, info: zipfile.ZipInfo, dest: Path, limits: ArchiveLimits) -> None:
    target = dest.joinpath(*_parts(info.filename))
    if not target.resolve().is_relative_to(dest.resolve()):  # defence in depth after the name checks
        raise ArchiveError(f"unsafe entry name {info.filename!r}")
    if info.is_dir():
        target.mkdir(parents=True, exist_ok=True)
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    written = 0
    with zf.open(info) as src, open(target, "xb") as out:
        # The header's size can lie: count what is actually written.
        while chunk := src.read(_COPY_CHUNK):
            written += len(chunk)
            if written > info.file_size or written > limits.max_total_bytes:
                raise ArchiveError(f"entry {info.filename!r} is larger than its header says")
            out.write(chunk)


def remove_tree(path: Path) -> None:
    """Deletes a folder tree, clearing the read-only flag Windows sets on some files (e.g. inside `.venv`)."""
    def _retry_writable(func, failed_path, _exc):  # noqa: ANN001 - shutil's callback signature
        os.chmod(failed_path, stat.S_IWRITE)
        func(failed_path)

    if not path.exists():
        return
    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=_retry_writable)
    else:  # 3.11 only has the deprecated `onerror`
        shutil.rmtree(path, onerror=_retry_writable)
