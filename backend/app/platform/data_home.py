"""Which data folder this app uses, and the one-time move after a product rename (SPEC-P7.4 "Existing data").

The folder is `~/.<name>/`. An install from before a rename has its data in `~/.<old name>/`. The choice depends only
on what is on disk, so the daemon, the CLI and `doctor` always agree: the new folder once it holds data, else an old
folder that holds data, else the new one. A failed move therefore leaves the app on the old folder, never on an empty
new one. The folder moves as a whole or not at all (a same-volume rename); nothing is copied, merged or deleted.

The database file keeps the name it was created with: SQLite finds its `-wal` and `-shm` files (and the checkpoint
database) by that name, and renaming the three one by one could be cut off half-way and lose the newest writes.
"""
from __future__ import annotations

import logging
import os
import re
from collections.abc import Iterable
from pathlib import Path

from app.core import brand

logger = logging.getLogger(__name__)


def holds_data(folder: Path) -> bool:
    """True for a folder the app has used: every start creates `data/`; `config.toml` may be written before it."""
    return (folder / "data").is_dir() or (folder / "config.toml").is_file()


def legacy_homes(user_home: Path) -> list[Path]:
    """Data folders under old product names that hold data."""
    return [path for path in (user_home / name for name in brand.LEGACY_HOME_DIRNAMES) if holds_data(path)]


def current_home(user_home: Path) -> Path:
    """The data folder to use now. Reads the disk only; it never creates or moves anything."""
    home = user_home / brand.HOME_DIRNAME
    if holds_data(home):
        return home
    return next(iter(legacy_homes(user_home)), home)


def database_file(data_dir: Path) -> Path:
    """The main database in `data_dir`: the current name, or the old-named file an earlier version created there."""
    current = data_dir / f"{brand.NAME}.db"
    if current.exists():
        return current
    return next((old for old in legacy_database_files(data_dir) if old.exists()), current)


def legacy_database_files(data_dir: Path) -> list[Path]:
    return [data_dir / f"{name}.db" for name in brand.LEGACY_NAMES]


def adopt_legacy_home(user_home: Path, settings: Iterable[str] = ()) -> Path:
    """Moves an old data folder to the new name if that is safe; returns the folder to use. Every case where the old
    data is not moved is logged. `settings`: values that may hold a path (see `_names_folder`)."""
    home = user_home / brand.HOME_DIRNAME
    old = next(iter(legacy_homes(user_home)), None)
    if old is None:
        return home
    if holds_data(home):
        logger.warning("Both %s and %s hold data: using %s. Nothing was merged and %s was not changed.",
                       home, old, home, old)
        return home
    if os.path.lexists(home):
        logger.warning("%s already exists, so the data in %s was not moved; still using %s.", home, old, old)
        return old
    if any(_names_folder(value, old.name) for value in settings):
        logger.warning("A setting points into %s, so it was not moved; still using it.", old)
        return old
    try:
        old.rename(home)  # one directory entry on the same volume: it happens completely or not at all
    except OSError as e:
        logger.warning("Could not move %s to %s (%s); still using %s. The next start tries again.",
                       old, home, e.strerror or type(e).__name__, old)
        return current_home(user_home)  # another process may have moved it a moment ago
    logger.info("Moved the data folder %s to %s.", old, home)
    return home


def _names_folder(text: str, folder_name: str) -> bool:
    """True if `text` has `folder_name` as a path part (either slash, a config file's escaped ones included)."""
    return re.search(rf"[\\/]{re.escape(folder_name)}(?![\w.-])", text, re.IGNORECASE) is not None
