"""`orbavel wipe` (SPEC-P7.2): delete everything the app stored on this machine, all or nothing for the data folder.

Data left under an old product name (folder, keychain service, WebView folders) is deleted too (SPEC-P7.4).

The plan is computed first (user extensions, whose secret names it needs, live inside the folder being deleted).
Execution renames each data folder aside before deleting anything: on Windows that fails while the app holds a file open,
so a running app stops the wipe before any change. Secret values are never read, only entry names deleted.
"""
from __future__ import annotations

import secrets
import shutil
import sqlite3
import sys
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from app.core import brand
from app.platform import Platform, Unsupported


class AppRunning(RuntimeError):
    """The data folder could not be moved aside: the app (or something else) still has a file open."""


@dataclass(frozen=True, slots=True)
class WipePlan:
    homes: tuple[Path, ...]              # every data folder, old names included; empty when there is none
    shell_dirs: tuple[Path, ...]
    secrets: tuple[str, ...]             # keychain entry names (never values)


@dataclass
class WipeReport:
    removed: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)


def core_secret_names() -> list[str]:
    """Every keychain entry the core writes (provider keys, generated secrets, the local token)."""
    from app.core.desktop import GENERATED_SECRETS, KEYCHAIN_SECRETS, LOCAL_TOKEN_SECRET

    return [*KEYCHAIN_SECRETS.values(), *GENERATED_SECRETS.values(), LOCAL_TOKEN_SECRET]


def plan(platform: Platform, extensions: Iterable[object] = (), user_ids: Iterable[str] = ()) -> WipePlan:
    """`extensions`: discovered `LoadedExtension`s; each declared secret has its own keychain entry (SPEC-P3.1).
    `user_ids`: users of the local database; each may have Google tokens in the keychain (SPEC-P5.1)."""
    from app.core.google_tokens import keychain_key
    from app.extensions.permissions import secret_key

    home = platform.home_dir()
    if home.name not in (brand.HOME_DIRNAME, *brand.LEGACY_HOME_DIRNAMES):
        raise ValueError(f"refusing to wipe {home}: not a {brand.HOME_DIRNAME} folder")
    names = list(core_secret_names())
    for ext in extensions:
        names += [secret_key(ext.id, s.name) for s in ext.manifest.secrets]  # type: ignore[attr-defined]
    names += [keychain_key(uid) for uid in user_ids]
    return WipePlan(homes=tuple(platform.data_homes()),
                    shell_dirs=tuple(d for d in platform.shell_data_dirs() if d.exists()),
                    secrets=tuple(dict.fromkeys(names)))


def stored_user_ids(homes: Iterable[Path]) -> list[str]:
    """User ids of every local database in the data folders, whatever product name it was created under."""
    databases = [home / "data" / f"{name}.db" for home in homes for name in (brand.NAME, *brand.LEGACY_NAMES)]
    return list(dict.fromkeys(uid for database in databases for uid in local_user_ids(database)))


def local_user_ids(database: Path) -> list[str]:
    """User ids in the local SQLite database, read-only; [] when it is missing or unreadable."""
    if not database.exists():
        return []
    try:
        conn = sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True, timeout=2)
        try:
            return [str(row[0]) for row in conn.execute("SELECT id FROM users")]
        finally:
            conn.close()
    except sqlite3.Error:
        return []


def execute(wipe: WipePlan, platform: Platform) -> WipeReport:
    report = WipeReport()
    moved = _move_all_aside(wipe.homes)  # raises AppRunning before anything is deleted
    failures = 0
    for name in wipe.secrets:
        result = platform.delete_secret(name)
        if isinstance(result, Unsupported):
            failures += 1
            report.failed.append(f"keychain entry {name}: {result.reason}")
    if len(wipe.secrets) > failures:
        report.removed.append(f"{len(wipe.secrets) - failures} keychain entries")
    targets = [*moved, *((d, d) for d in wipe.shell_dirs)]
    for target, shown in targets:
        if errors := _rmtree(target):
            report.failed.append(f"{shown}: {len(errors)} item(s) left in {target} ({errors[0]})")
        else:
            report.removed.append(str(shown))
    _remove_code_sandbox(platform, report)
    return report


def _remove_code_sandbox(platform: Platform, report: WipeReport) -> None:
    """The code sandbox's OS profile (Windows AppContainer, SPEC-P7.2b); nothing to do where there is no sandbox."""
    try:
        removed = platform.remove_code_sandbox()
    except OSError as e:
        report.failed.append(f"code sandbox profile: {e}")
        return
    if removed is True:
        report.removed.append("code sandbox profile")


def _move_all_aside(homes: Iterable[Path]) -> list[tuple[Path, Path]]:
    """(new place, original place) of every folder; if one is in use, the ones already moved go back."""
    moved: list[tuple[Path, Path]] = []
    try:
        for home in homes:
            moved.append((_move_aside(home), home))
    except AppRunning:
        for target, home in moved:
            target.rename(home)
        raise
    return moved


def _move_aside(home: Path) -> Path:
    target = home.with_name(f"{home.name}.wipe-{secrets.token_hex(4)}")
    try:
        home.rename(target)
    except OSError as e:
        raise AppRunning(f"{home} is in use ({e.strerror or e})") from e
    return target


def _rmtree(path: Path) -> list[str]:
    """Removes what it can and returns what it couldn't (`onexc` is 3.12+; 3.11 has only `onerror`)."""
    errors: list[str] = []
    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=lambda _f, p, exc: errors.append(f"{p}: {exc}"))
    else:
        shutil.rmtree(path, onerror=lambda _f, p, info: errors.append(f"{p}: {info[1]}"))
    return errors
