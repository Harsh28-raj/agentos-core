"""Installed apps for "open <app>" (SPEC-P6.3): Start Menu shortcuts and Store (packaged) apps, chosen by an id that
never is a path."""
from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

SHORTCUT_SUFFIXES = {".lnk", ".url"}
# Shortcuts that are not apps a person means to "open".
_NOT_APPS = re.compile(r"\b(uninstall|uninstaller|readme|read me|help|documentation|license|release notes|"
                       r"website|web site|manuals?|changelog|support center|docs)\b", re.IGNORECASE)
ID_CHARS = 16
# A packaged app's AppUserModelID: <package name>_<13-char publisher id>!<app id>, e.g. Microsoft.WindowsNotepad_8wekyb3d8bbwe!App
_AUMID = re.compile(r"^[A-Za-z0-9.\-]{1,100}_[a-z0-9]{13}![A-Za-z0-9.\-_]{1,100}$")


@dataclass(frozen=True, slots=True)
class AppEntry:
    id: str
    name: str
    path: Path | None = None  # a Start Menu shortcut,
    aumid: str | None = None  # or a Store app (Notepad, Calculator, Settings…), which has no shortcut file


def app_id(target: Path | str) -> str:
    return hashlib.sha256(str(target).lower().encode("utf-8", "surrogatepass")).hexdigest()[:ID_CHARS]


def is_aumid(value: str) -> bool:
    return bool(_AUMID.match(value))


class AppCatalog:
    def __init__(self, entries: Iterable[AppEntry]) -> None:
        self._entries = tuple(entries)
        self._by_id = {entry.id: entry for entry in self._entries}

    @classmethod
    def from_paths(cls, paths: Iterable[Path], packaged: Iterable[tuple[str, str]] = ()) -> AppCatalog:
        """One entry per app name: the first shortcut wins (the user's over the machine-wide copy), and a shortcut wins
        over a packaged app (name, AppUserModelID) of the same name."""
        seen: dict[str, AppEntry] = {}
        for path in paths:
            if path.suffix.lower() in SHORTCUT_SUFFIXES and _is_app_name(name := path.stem.strip()):
                seen.setdefault(name.lower(), AppEntry(app_id(path), name, path=path))
        for raw_name, aumid in packaged:
            if _is_app_name(name := raw_name.strip()) and is_aumid(aumid):
                seen.setdefault(name.lower(), AppEntry(app_id(aumid), name, aumid=aumid))
        return cls(sorted(seen.values(), key=lambda e: e.name.lower()))

    def __len__(self) -> int:
        return len(self._entries)

    def get(self, entry_id: str) -> AppEntry | None:
        return self._by_id.get(entry_id)

    def match(self, query: str, limit: int = 5) -> list[AppEntry]:
        """Exact name, then prefix, then a word starting with the query, then substring; shorter names first."""
        q = " ".join(query.lower().split())
        if len(q) < 2:
            return []
        ranked = []
        for entry in self._entries:
            name = entry.name.lower()
            if name == q:
                tier = 0
            elif name.startswith(q):
                tier = 1
            elif any(word.startswith(q) for word in re.split(r"[\s\-_.()]+", name)):
                tier = 2
            elif q in name:
                tier = 3
            else:
                continue
            ranked.append((tier, len(name), name, entry))
        return [entry for *_, entry in sorted(ranked, key=lambda r: r[:3])[:limit]]


def _is_app_name(name: str) -> bool:
    return bool(name) and not _NOT_APPS.search(name)
