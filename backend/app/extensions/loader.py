"""Find and validate installed extensions (SPEC-P2.1, FINAL_PLAN §5).

Pure: reads folders and `manifest.json` files only. Starting MCP servers is P2.2, the tool gateway P2.3, enforcing
permissions P3.1. Roots, the core version and the cache are injected; only `default_roots` / `user_extensions_dir`
resolve the user's folder through `app.platform`. One broken extension never hides the others: every failure becomes
a `Problem` in the result.
"""
from __future__ import annotations

import json
import logging
import re
import threading
from collections.abc import Sequence
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path

from pydantic import ValidationError

from app.core import brand
from app.platform import Platform, current

from .manifest import MANIFEST_FILENAME, ExtensionManifest, PythonServer, SemVer

logger = logging.getLogger(__name__)

EXTENSIONS_DIRNAME = "extensions"
MAX_MANIFEST_BYTES = 64 * 1024
_MAX_REPORTED_ERRORS = 5
_RELEASE = re.compile(r"^(\d+)(?:\.(\d+))?(?:\.(\d+))?")


@dataclass(frozen=True)
class ExtensionRoot:
    """A folder holding one sub-folder per extension. Earlier roots win duplicate ids (built-ins come first)."""

    path: Path
    builtin: bool = False


@dataclass(frozen=True)
class LoadedExtension:
    manifest: ExtensionManifest
    folder: Path
    builtin: bool

    @property
    def id(self) -> str:
        return self.manifest.id


@dataclass(frozen=True)
class Problem:
    """Why one extension folder (or root) was skipped. `id` is the folder name; texts never echo manifest values."""

    id: str
    folder: Path
    reason: str


@dataclass(frozen=True)
class DiscoveryResult:
    extensions: tuple[LoadedExtension, ...]
    problems: tuple[Problem, ...]

    def get(self, extension_id: str) -> LoadedExtension | None:
        return next((ext for ext in self.extensions if ext.id == extension_id), None)


class ManifestCache:
    """Parse results keyed by manifest path, reused while the file's mtime and size are unchanged.

    Failures are cached too (as their reason text), so a broken manifest is not re-parsed on every discovery.
    """

    def __init__(self) -> None:
        self._entries: dict[Path, tuple[int, int, ExtensionManifest | str]] = {}
        self._lock = threading.Lock()

    def load(self, path: Path) -> ExtensionManifest | str:
        """The manifest, or the reason it can't be used."""
        try:
            stat = path.stat()
        except OSError as e:
            return f"cannot read {MANIFEST_FILENAME} ({e.strerror or type(e).__name__})"
        key = path.resolve()
        with self._lock:
            hit = self._entries.get(key)
        if hit and hit[:2] == (stat.st_mtime_ns, stat.st_size):
            return hit[2]
        outcome = _parse(path, stat.st_size)
        with self._lock:
            self._entries[key] = (stat.st_mtime_ns, stat.st_size, outcome)
        return outcome

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()


_DEFAULT_CACHE = ManifestCache()


def user_extensions_dir(platform: Platform | None = None) -> Path:
    """`~/.<name>/extensions/`, resolved through the platform layer (never hard-coded)."""
    return (platform or current()).home_dir() / EXTENSIONS_DIRNAME


def default_roots(builtin_dir: Path, platform: Platform | None = None) -> list[ExtensionRoot]:
    """Built-ins first, so they win duplicate ids; then the user's folder."""
    return [ExtensionRoot(builtin_dir, builtin=True), ExtensionRoot(user_extensions_dir(platform))]


def parse_core_version(text: str) -> SemVer | None:
    """The release part of a PEP 440 package version (`0.1.0.dev0` → 0.1.0); None if it has none."""
    match = _RELEASE.match(text)
    if not match:
        return None
    return SemVer(*(int(part or 0) for part in match.groups()))


def current_core_version() -> SemVer | None:
    """This core's version from the installed package metadata (pyproject.toml is the single source).

    None when running from a checkout that was never `pip install`ed: the range check is then skipped rather than
    rejecting every extension.
    """
    try:
        return parse_core_version(metadata.version(brand.NAME))
    except metadata.PackageNotFoundError:
        return None


def discover(
    roots: Sequence[ExtensionRoot], *, core_version: SemVer | None, cache: ManifestCache | None = None
) -> DiscoveryResult:
    """Validates every extension folder under `roots`. The first folder with a given name claims that id, even if it
    turns out broken, so a user-folder copy can never shadow a built-in."""
    cache = cache or _DEFAULT_CACHE
    loaded: list[LoadedExtension] = []
    problems: list[Problem] = []
    claimed: dict[str, Path] = {}
    for root in roots:
        for folder in _extension_folders(root, problems):
            if folder.name in claimed:
                problems.append(Problem(folder.name, folder, f"duplicate id: already provided by {claimed[folder.name]}"))
                continue
            claimed[folder.name] = folder
            outcome = _check(folder, root.builtin, core_version, cache)
            (loaded if isinstance(outcome, LoadedExtension) else problems).append(outcome)
    for problem in problems:
        logger.warning("Extension %s skipped (%s): %s", problem.id, problem.folder, problem.reason)
    return DiscoveryResult(tuple(loaded), tuple(problems))


def _extension_folders(root: ExtensionRoot, problems: list[Problem]) -> list[Path]:
    if not root.path.exists():  # the user folder may not exist yet: nothing installed, not a problem
        return []
    try:
        children = sorted(root.path.iterdir())
    except OSError as e:
        problems.append(Problem(root.path.name, root.path, f"extension folder unreadable ({e.strerror or type(e).__name__})"))
        return []
    # Dot-folders are skipped: installers stage downloads there before an atomic rename (P3).
    return [child for child in children if child.is_dir() and not child.name.startswith(".")]


def _check(folder: Path, builtin: bool, core_version: SemVer | None, cache: ManifestCache) -> LoadedExtension | Problem:
    manifest_path = folder / MANIFEST_FILENAME
    if not manifest_path.is_file():
        return Problem(folder.name, folder, f"no {MANIFEST_FILENAME}")
    manifest = cache.load(manifest_path)
    if isinstance(manifest, str):
        return Problem(folder.name, folder, manifest)
    if manifest.id != folder.name:
        return Problem(folder.name, folder, f"folder name {folder.name!r} does not match manifest id {manifest.id!r}")
    if core_version is not None and not manifest.core.accepts(core_version):
        return Problem(folder.name, folder, f"needs core {manifest.core.describe()}; this core is {core_version}")
    if isinstance(manifest.server, PythonServer) and manifest.server.uses_core_runtime and not builtin:
        return Problem(folder.name, folder, "runtime core is reserved for built-in extensions")
    missing = _missing_file(folder, manifest)
    if missing:
        return Problem(folder.name, folder, missing)
    return LoadedExtension(manifest, folder, builtin)


def _missing_file(folder: Path, manifest: ExtensionManifest) -> str | None:
    """Every path the manifest references must exist and resolve inside the folder (symlinks included)."""
    server = manifest.server
    required: list[tuple[str, ...]] = []  # each entry: alternatives, at least one must exist
    if isinstance(server, PythonServer):
        if not server.uses_core_runtime:  # core runtime: the core's own packages, no environment to build (D-46)
            required.append((server.requirements,))
        required.append(server.module_candidates())
    else:
        required.append((server.path,))
    if manifest.ui:
        required.append((manifest.ui.module,))
    base = folder.resolve()
    for alternatives in required:
        targets = [(folder / rel).resolve() for rel in alternatives]
        if any(not target.is_relative_to(base) for target in targets):
            return f"{alternatives[0]} points outside the extension folder"
        if not any(target.is_file() for target in targets):
            return f"missing file: {' or '.join(alternatives)}"
    return None


def _parse(path: Path, size: int) -> ExtensionManifest | str:
    if size > MAX_MANIFEST_BYTES:
        return f"{MANIFEST_FILENAME} is larger than {MAX_MANIFEST_BYTES // 1024} KiB"
    try:
        data = json.loads(path.read_bytes().decode("utf-8-sig"))  # -sig: Windows editors may add a BOM
    except OSError as e:
        return f"cannot read {MANIFEST_FILENAME} ({e.strerror or type(e).__name__})"
    except UnicodeDecodeError:
        return f"{MANIFEST_FILENAME} is not UTF-8"
    except json.JSONDecodeError as e:
        return f"{MANIFEST_FILENAME} is not valid JSON (line {e.lineno}, column {e.colno}: {e.msg})"
    try:
        return ExtensionManifest.model_validate(data)
    except ValidationError as e:
        return f"invalid {MANIFEST_FILENAME}: {_describe(e)}"


def _describe(error: ValidationError) -> str:
    """Field paths and messages only: pydantic's input values could contain a pasted secret."""
    errors = error.errors(include_url=False, include_input=False)
    parts = [f"{'.'.join(str(p) for p in err['loc']) or 'manifest'}: {err['msg']}" for err in errors[:_MAX_REPORTED_ERRORS]]
    if len(errors) > _MAX_REPORTED_ERRORS:
        parts.append(f"(+{len(errors) - _MAX_REPORTED_ERRORS} more)")
    return "; ".join(parts)
