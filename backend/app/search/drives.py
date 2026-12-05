"""Which roots to index by default: the fixed drives on Windows, `/` elsewhere.

The OS listing is injectable (`list_drives`), so the package stays OS-agnostic and testable; the host can pass its
`app.platform` listing instead.
"""
from __future__ import annotations

import os
import sys
from collections.abc import Callable, Iterable

_DRIVE_FIXED = 3  # GetDriveTypeW: local disk (not removable, network, CD-ROM or RAM disk)


def _windows_drives() -> list[str]:
    import ctypes

    listdrives = getattr(os, "listdrives", None)  # Python 3.12+
    if listdrives is not None:
        drives = list(listdrives())
    else:
        mask = ctypes.windll.kernel32.GetLogicalDrives()
        drives = [f"{chr(65 + i)}:\\" for i in range(26) if mask & (1 << i)]
    return [d for d in drives if ctypes.windll.kernel32.GetDriveTypeW(d) == _DRIVE_FIXED]


def default_drives() -> list[str]:
    if sys.platform == "win32":
        return _windows_drives()
    return ["/"]


def normalize_root(path: str) -> str:
    """Absolute, normalized; a bare drive (`C:`) becomes its root (`C:\\`), not the drive's current directory."""
    if len(path) == 2 and path[1] == ":":
        path += os.sep
    return os.path.abspath(os.path.normpath(path))


def is_within(outer: str, inner: str) -> bool:
    """True when `inner` is `outer` or below it (case-insensitive where the OS is)."""
    outer, inner = os.path.normcase(outer), os.path.normcase(inner)
    return inner == outer or inner.startswith(outer.rstrip(os.sep) + os.sep)


def discover_roots(list_drives: Callable[[], Iterable[str]] | None = None) -> list[str]:
    """Sorted, de-duplicated roots to index."""
    drives = (list_drives or default_drives)()
    return sorted({normalize_root(d) for d in drives if d})
