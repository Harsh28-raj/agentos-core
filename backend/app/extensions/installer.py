"""Install, update and uninstall user extensions from the registry (SPEC-P3.3, FINAL_PLAN §5 "Install").

install: registry entry → download into a staging dot-folder → verify the signature against the shipped keys, then
the sha256 (D-47) → unpack safely → the unpacked manifest must be the signed id / version / publisher, pass the
loader's checks and ask for nothing the user did not approve (D-49) → move into `~/.<name>/extensions/<id>/` → build
its `uv` env → rediscover → start. update: the same, staged while the old version still runs, then swapped; any
failure puts the old folder back. uninstall: stop, delete the folder, delete its keychain secrets.

One operation at a time. Dot-folders (`.staging-*`, `.trash-*`) are invisible to discovery, so a half-done step is
never loaded. Blocking work (hashing, unzip, renames, deletes) runs in a thread.
"""
from __future__ import annotations

import asyncio
import functools
import logging
import os
import secrets
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Protocol, TypeVar

from .archive import ArchiveError, remove_tree, safe_extract
from .envs import EnvError
from .loader import ExtensionRoot, LoadedExtension, discover
from .manifest import Permission, SemVer
from .permissions import KeychainUnavailable
from .registry import RegistryClient, RegistryEntry, RegistryError
from .signing import ReleaseStatement, SignatureError, TrustedKeys, verify_release
from .supervisor import EnvProvider

logger = logging.getLogger(__name__)

STAGING_PREFIX = ".staging-"
TRASH_PREFIX = ".trash-"
ARCHIVE_NAME = "release.zip"
T = TypeVar("T")


class InstallErrorKind(StrEnum):
    NOT_FOUND = "not_found"        # not in the registry / not installed
    CONFLICT = "conflict"          # built-in, already installed, not newer, registry changed since the prompt
    UNAPPROVED = "unapproved"      # the release asks for more than the user approved
    VERIFICATION = "verification"  # signature, checksum, archive or manifest
    DOWNLOAD = "download"          # registry or download failed
    ENVIRONMENT = "environment"    # uv missing or the env build failed
    FILESYSTEM = "filesystem"      # a rename or delete failed (a file in use, no rights)


class InstallError(Exception):
    """A user-safe reason why an operation did not happen. Nothing is left half-installed when it is raised."""

    def __init__(self, kind: InstallErrorKind, message: str) -> None:
        super().__init__(message)
        self.kind = kind


@dataclass(frozen=True, slots=True)
class Approval:
    """Exactly what the permission prompt showed and the user accepted (SPEC-P3.5)."""

    version: str
    permissions: frozenset[Permission]
    full_trust: bool = False


class HostControl(Protocol):
    """What the installer needs from the running extension host (`ExtensionHost`)."""

    def installed(self, extension_id: str) -> LoadedExtension | None: ...
    async def unload(self, extension_id: str) -> None: ...
    async def reload(self) -> None: ...
    async def load(self, extension_id: str) -> None: ...


class SecretRemover(Protocol):
    def delete(self, ext: LoadedExtension, name: str) -> None: ...


@dataclass(frozen=True, slots=True)
class InstallerDeps:
    registry: RegistryClient
    keys: TrustedKeys
    root: Path                      # the user's extensions folder
    envs: EnvProvider
    secrets: SecretRemover | None = None
    core_version: SemVer | None = None


class ExtensionInstaller:
    def __init__(self, deps: InstallerDeps, host: HostControl) -> None:
        self._deps, self._host = deps, host
        self._lock = asyncio.Lock()

    @property
    def registry(self) -> RegistryClient:
        return self._deps.registry

    async def install(self, extension_id: str, approval: Approval) -> None:
        async with self._lock:
            entry = await self._entry(extension_id, approval)
            if (existing := self._host.installed(extension_id)) is not None:
                what = "a built-in extension" if existing.builtin else "already installed"
                raise InstallError(InstallErrorKind.CONFLICT, f"{extension_id} is {what}")
            target = self._deps.root / extension_id
            if target.exists():
                raise InstallError(InstallErrorKind.CONFLICT,
                                   f"a folder named {extension_id} already exists in the extensions folder")
            staged = await self._stage(entry, approval)
            try:
                await _fs(os.replace, staged.folder, target)
            finally:
                await _cleanup(staged.folder.parent)
            try:
                await self._ensure_env(LoadedExtension(staged.manifest, target, builtin=False))
            except InstallError:
                await _cleanup(target)
                raise
            await self._activate(extension_id)
            logger.info("Extension %s %s installed", extension_id, entry.version)

    async def update(self, extension_id: str, approval: Approval) -> None:
        async with self._lock:
            current = self._installed_user_extension(extension_id)
            entry = await self._entry(extension_id, approval)
            if not entry.semver() > SemVer.parse(current.manifest.version):
                raise InstallError(InstallErrorKind.CONFLICT,
                                   f"{extension_id} {current.manifest.version} is up to date")
            staged = await self._stage(entry, approval)  # the old version keeps running meanwhile
            await self._host.unload(extension_id)
            trash = self._deps.root / f"{TRASH_PREFIX}{secrets.token_hex(4)}"
            try:
                await _fs(_swap, current.folder, staged.folder, trash)
                await self._ensure_env(LoadedExtension(staged.manifest, current.folder, builtin=False))
            except BaseException:
                await asyncio.to_thread(_restore, current.folder, trash)
                await self._activate(extension_id)
                raise
            finally:
                await _cleanup(staged.folder.parent)
            await _cleanup(trash)
            await self._activate(extension_id)
            logger.info("Extension %s updated %s → %s", extension_id, current.manifest.version, entry.version)

    async def uninstall(self, extension_id: str) -> None:
        async with self._lock:
            ext = self._installed_user_extension(extension_id)
            await self._host.unload(extension_id)
            trash = self._deps.root / f"{TRASH_PREFIX}{secrets.token_hex(4)}"
            try:
                await _fs(_move_into, ext.folder, trash)  # gone from discovery at once
            except InstallError:
                await self._activate(extension_id)  # still there: keep it running
                raise
            await self._host.reload()
            await _cleanup(trash)
            await asyncio.to_thread(self._delete_secrets, ext)
            logger.info("Extension %s uninstalled", extension_id)

    # --- steps --------------------------------------------------------------------------------------------------

    async def _entry(self, extension_id: str, approval: Approval) -> RegistryEntry:
        """The registry's current entry (read fresh: installs are rare), which must be the version the user approved."""
        index = await _registry_call(self._deps.registry.index(refresh=True))
        entry = index.get(extension_id)
        if entry is None:
            raise InstallError(InstallErrorKind.NOT_FOUND, f"{extension_id} is not in the registry")
        if entry.version != approval.version:
            raise InstallError(InstallErrorKind.CONFLICT,
                               f"the registry now offers {extension_id} {entry.version}; review it again")
        return entry

    async def _stage(self, entry: RegistryEntry, approval: Approval) -> LoadedExtension:
        """Downloads, verifies and unpacks into `<root>/.staging-<random>/<id>/`. Removes the staging folder on any
        failure; on success the caller removes it after moving the extension out."""
        staging = self._deps.root / f"{STAGING_PREFIX}{secrets.token_hex(4)}"
        await _fs(functools.partial(staging.mkdir, parents=True))
        try:
            archive = staging / ARCHIVE_NAME
            await _registry_call(self._deps.registry.download(entry, archive))
            await asyncio.to_thread(self._verify_and_unpack, entry, archive, staging)
            ext = await asyncio.to_thread(self._load_staged, entry, staging)
            _check_approved(ext, approval)
            return ext
        except BaseException:
            await _cleanup(staging)
            raise

    def _verify_and_unpack(self, entry: RegistryEntry, archive: Path, staging: Path) -> None:
        try:
            statement = ReleaseStatement(entry.id, entry.version, entry.publisher, entry.sha256)
            verify_release(statement, entry.signature, archive, self._deps.keys)
            folder = staging / entry.id
            folder.mkdir()
            safe_extract(archive, folder)
        except (SignatureError, ArchiveError) as e:
            raise InstallError(InstallErrorKind.VERIFICATION, f"{entry.id} could not be verified: {e}") from None
        finally:
            archive.unlink(missing_ok=True)

    def _load_staged(self, entry: RegistryEntry, staging: Path) -> LoadedExtension:
        """The loader's own checks (schema, folder = id, core range, files inside), as a user extension."""
        result = discover([ExtensionRoot(staging)], core_version=self._deps.core_version)
        if result.problems:
            raise InstallError(InstallErrorKind.VERIFICATION, f"{entry.id} is not a valid extension: "
                                                              f"{result.problems[0].reason}")
        ext = result.extensions[0]
        m = ext.manifest
        if (m.id, m.version, m.publisher) != (entry.id, entry.version, entry.publisher):
            raise InstallError(InstallErrorKind.VERIFICATION,
                               f"{entry.id}: the manifest does not match the signed release")
        return ext

    async def _ensure_env(self, ext: LoadedExtension) -> None:
        try:
            await self._deps.envs.ensure(ext)
        except EnvError as e:
            raise InstallError(InstallErrorKind.ENVIRONMENT, f"{ext.id}: {e}") from None

    async def _activate(self, extension_id: str) -> None:
        await self._host.reload()
        if self._host.installed(extension_id) is not None:
            await self._host.load(extension_id)

    def _installed_user_extension(self, extension_id: str) -> LoadedExtension:
        ext = self._host.installed(extension_id)
        if ext is None:
            raise InstallError(InstallErrorKind.NOT_FOUND, f"{extension_id} is not installed")
        if ext.builtin:
            raise InstallError(InstallErrorKind.CONFLICT, f"{extension_id} is built in and cannot be changed")
        return ext

    def _delete_secrets(self, ext: LoadedExtension) -> None:
        if self._deps.secrets is None:
            return
        for secret in ext.manifest.secrets:
            try:
                self._deps.secrets.delete(ext, secret.name)
            except KeychainUnavailable:
                logger.warning("Extension %s: keychain unavailable, secret %s was not deleted", ext.id, secret.name)


async def _registry_call(awaitable: Awaitable[T]) -> T:
    try:
        return await awaitable
    except RegistryError as e:
        raise InstallError(InstallErrorKind.DOWNLOAD, str(e)) from None


async def _cleanup(path: Path) -> None:
    """Best-effort removal of a staging or trash folder: a leftover dot-folder is never loaded, so it only logs."""
    try:
        await asyncio.to_thread(remove_tree, path)
    except OSError as e:
        logger.warning("Extensions: could not remove %s (%s)", path.name, e.strerror or type(e).__name__)


async def _fs(func: Callable[..., object], *args: object) -> None:
    """A rename/delete in a thread; an OS error (a file in use, no rights) becomes a user-safe `InstallError`."""
    try:
        await asyncio.to_thread(func, *args)
    except OSError as e:
        raise InstallError(InstallErrorKind.FILESYSTEM,
                           f"could not change the extensions folder ({e.strerror or type(e).__name__})") from None


def _check_approved(ext: LoadedExtension, approval: Approval) -> None:
    """The signed manifest is the authority (D-49): it may ask for less than the prompt showed, never more."""
    extra = sorted(set(ext.manifest.permissions) - approval.permissions)
    if extra:
        raise InstallError(InstallErrorKind.UNAPPROVED,
                           f"{ext.id} asks for permissions you did not approve: {', '.join(extra)}")
    if ext.manifest.full_trust and not approval.full_trust:
        raise InstallError(InstallErrorKind.UNAPPROVED, f"{ext.id} needs full trust, which you did not approve")


def _move_into(folder: Path, trash: Path) -> None:
    trash.mkdir()
    os.replace(folder, trash / folder.name)


def _swap(current: Path, new: Path, trash: Path) -> None:
    _move_into(current, trash)
    os.replace(new, current)


def _restore(current: Path, trash: Path) -> None:
    """Undo `_swap` as far as it got: the old folder goes back in place."""
    old = trash / current.name
    if not old.exists():
        return
    if current.exists():
        remove_tree(current)
    os.replace(old, current)
    remove_tree(trash)


def default_installer(host: HostControl, registry_url: str) -> ExtensionInstaller:
    """The app's installer: shipped keys only (D-47), the user's extensions folder, `uv` from the bundle or PATH."""
    from app.platform import current

    from .envs import EnvManager, default_uv
    from .loader import current_core_version, user_extensions_dir
    from .permissions import KeychainSecrets
    from .registry import HttpxFetcher

    platform = current()
    deps = InstallerDeps(registry=RegistryClient(registry_url, HttpxFetcher()), keys=TrustedKeys.shipped(),
                         root=user_extensions_dir(platform), envs=EnvManager(default_uv()),
                         secrets=KeychainSecrets(platform), core_version=current_core_version())
    return ExtensionInstaller(deps, host)
