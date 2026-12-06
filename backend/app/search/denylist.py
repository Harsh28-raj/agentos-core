"""What the filename index never stores (FINAL_PLAN §6.3 item 4) and which folders it never walks (system/noise).

Names are matched case-insensitively. `dir_paths` patterns are `fnmatch` globs on the whole directory path, lower-cased
with `/` separators (`*` also matches `/`), so `*/windows/winsxs` matches `C:\\Windows\\WinSxS` on any drive.
"""
from __future__ import annotations

import fnmatch
import os
import re
from dataclasses import dataclass, field, replace
from functools import cached_property

_SECRET_FILE_NAMES = (
    ".env", "credentials.json", "token.json", ".netrc", ".pgpass", ".git-credentials",
    "id_rsa", "id_dsa", "id_ecdsa", "id_ed25519", "logins.csv",
)
_SECRET_FILE_PATTERNS = (
    ".env.*", "*.pem", "*.key", "*.p12", "*.pfx",
    # password-manager databases and exports
    "*.kdbx", "*.kdb", "*.1pux", "*.1pif", "bitwarden_export*", "lastpass_export*", "*password*.csv",
)
_SYSTEM_FILE_NAMES = ("pagefile.sys", "hiberfil.sys", "swapfile.sys", "dumpstack.log.tmp")

_NOISE_DIR_NAMES = (
    "node_modules", ".git", ".hg", ".svn", "__pycache__", ".mypy_cache", ".pytest_cache", ".ruff_cache", ".tox",
    "$recycle.bin", "system volume information", "$winreagent", "config.msi", "lost+found",
    ".trash", ".trashes", ".spotlight-v100", ".fseventsd", ".ssh", ".gnupg",
)
_NOISE_DIR_PATHS = (
    "*/windows/winsxs", "*/windows/installer", "*/windows/softwaredistribution", "*/windows/temp",
    "*/windows/servicing", "*/windows/assembly",
    "*/appdata/local/temp", "*/appdata/local/microsoft/windows/inetcache",
    "*/appdata/local/microsoft/windows/explorer", "*/appdata/local/packages/*/ac",
    "*/appdata/local/*/user data/*/cache", "*/appdata/local/*/user data/*/code cache",
    "*/appdata/local/mozilla/firefox/profiles/*/cache2", "*/appdata/local/pip/cache", "*/appdata/local/npm-cache",
    "*/library/caches", "*/.cache",
    "/proc", "/sys", "/dev", "/run", "/snap", "/system/volumes", "/private/var/vm", "/var/cache", "/var/tmp", "/tmp",
)


def _compile(patterns: tuple[str, ...]) -> re.Pattern[str] | None:
    if not patterns:
        return None
    return re.compile("|".join(fnmatch.translate(p.lower()) for p in patterns))


@dataclass(frozen=True)
class DenyList:
    dir_names: frozenset[str] = field(default_factory=frozenset)
    dir_paths: tuple[str, ...] = ()
    file_names: frozenset[str] = field(default_factory=frozenset)
    file_patterns: tuple[str, ...] = ()

    @cached_property
    def _dir_names(self) -> frozenset[str]:
        return frozenset(n.lower() for n in self.dir_names)

    @cached_property
    def _file_names(self) -> frozenset[str]:
        return frozenset(n.lower() for n in self.file_names)

    @cached_property
    def _dir_re(self) -> re.Pattern[str] | None:
        return _compile(self.dir_paths)

    @cached_property
    def _file_re(self) -> re.Pattern[str] | None:
        return _compile(self.file_patterns)

    def skip_dir(self, name: str, path: str) -> bool:
        if name.lower() in self._dir_names:
            return True
        pattern = self._dir_re
        return pattern is not None and pattern.match(path.replace("\\", "/").lower()) is not None

    def skip_file(self, name: str) -> bool:
        lowered = name.lower()
        if lowered in self._file_names:
            return True
        pattern = self._file_re
        return pattern is not None and pattern.match(lowered) is not None

    def denies_path(self, path: str) -> bool:
        """Whether a whole path is excluded: its file name, or any folder on the way up to the drive (used before
        opening a search result, SPEC-P4.5)."""
        if self.skip_file(os.path.basename(path)):
            return True
        parent = os.path.dirname(path)
        while parent and os.path.dirname(parent) != parent:
            if self.skip_dir(os.path.basename(parent), parent):
                return True
            parent = os.path.dirname(parent)
        return False

    def extended(self, *, dir_names: tuple[str, ...] = (), dir_paths: tuple[str, ...] = (),
                 file_names: tuple[str, ...] = (), file_patterns: tuple[str, ...] = ()) -> DenyList:
        """A copy with more entries (the host adds the user's own exclusions)."""
        return replace(self, dir_names=self.dir_names | frozenset(dir_names), dir_paths=self.dir_paths + dir_paths,
                       file_names=self.file_names | frozenset(file_names),
                       file_patterns=self.file_patterns + file_patterns)


DEFAULT_DENYLIST = DenyList(
    dir_names=frozenset(_NOISE_DIR_NAMES),
    dir_paths=_NOISE_DIR_PATHS,
    file_names=frozenset(_SECRET_FILE_NAMES + _SYSTEM_FILE_NAMES),
    file_patterns=_SECRET_FILE_PATTERNS,
)
