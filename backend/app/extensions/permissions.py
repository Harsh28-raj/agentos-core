"""Extension permissions and secrets (SPEC-P3.1).

Permissions are shown in plain language and checked by every core-mediated API (`require`). What an extension process
does directly as the user cannot be contained without a sandbox (FINAL_PLAN §5); that is why only first-party
extensions install. Secrets come from the OS keychain, one namespace per extension, and only the declared names.
"""
from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from app.platform import Unsupported

from .loader import LoadedExtension
from .manifest import ExtensionManifest, Permission

logger = logging.getLogger(__name__)

Risk = Literal["low", "medium", "high"]
MAX_SECRET_LENGTH = 4096


@dataclass(frozen=True, slots=True)
class PermissionInfo:
    label: str
    description: str
    risk: Risk


PERMISSION_INFO: Mapping[Permission, PermissionInfo] = {
    Permission.FILES_READ: PermissionInfo("Read files", "Can read files on this computer.", "medium"),
    Permission.FILES_WRITE: PermissionInfo("Change files", "Can create, change or delete files on this computer.",
                                           "high"),
    Permission.GMAIL: PermissionInfo("Gmail", "Can read your email and, with your approval, send it.", "high"),
    Permission.CALENDAR: PermissionInfo("Calendar", "Can read your calendar and, with your approval, change it.",
                                        "medium"),
    Permission.NETWORK: PermissionInfo("Internet", "Can connect to the internet.", "medium"),
    Permission.SHELL: PermissionInfo("Run programs", "Can run any program as you.", "high"),
    Permission.NOTIFICATIONS: PermissionInfo("Notifications", "Can show notifications.", "low"),
}
FULL_TRUST = PermissionInfo(
    "Full trust", "Runs programs or native code the app cannot inspect: it can do anything you can.", "high")


def describe(manifest: ExtensionManifest) -> list[dict[str, Any]]:
    """What the Extensions page shows, most important first."""
    return describe_permissions(manifest.permissions, full_trust=manifest.full_trust)


def describe_permissions(permissions: Iterable[Permission], *, full_trust: bool) -> list[dict[str, Any]]:
    """The same list for a registry entry before it is downloaded (the install prompt, SPEC-P3.3 / P3.5)."""
    items = [{"id": "full_trust", **_info(FULL_TRUST)}] if full_trust else []
    items += [{"id": str(p), **_info(PERMISSION_INFO[p])} for p in permissions]
    return items


def _info(info: PermissionInfo) -> dict[str, str]:
    return {"label": info.label, "description": info.description, "risk": info.risk}


class PermissionDenied(PermissionError):
    """An extension used a core-mediated API it did not declare."""


def require(ext: LoadedExtension, permission: Permission) -> None:
    """The check every core-mediated API runs before acting for an extension. Declared means declared: `shell` (full
    trust) does not imply other permissions here, so the manifest stays an honest list."""
    if permission not in ext.manifest.permissions:
        raise PermissionDenied(f"extension {ext.id} did not declare the {permission} permission")


# --- secrets ----------------------------------------------------------------------------------------------------------

class UndeclaredSecret(KeyError):
    """The manifest does not list this secret name."""


class KeychainUnavailable(RuntimeError):
    pass


class Keychain(Protocol):
    def get_secret(self, name: str) -> str | None | Unsupported: ...
    def set_secret(self, name: str, value: str) -> None | Unsupported: ...
    def delete_secret(self, name: str) -> None | Unsupported: ...


def secret_key(extension_id: str, name: str) -> str:
    """Keychain entry of one extension's secret; the prefix keeps extensions apart from each other and the core."""
    return f"ext.{extension_id}.{name}"


class KeychainSecrets:
    """The supervisor's `SecretSource`, plus set/delete for the Extensions page. Values are never logged."""

    def __init__(self, keychain: Keychain) -> None:
        self._keychain = keychain

    def __call__(self, ext: LoadedExtension) -> Mapping[str, str]:
        found: dict[str, str] = {}
        for secret in ext.manifest.secrets:
            value = self._keychain.get_secret(secret_key(ext.id, secret.name))
            if isinstance(value, Unsupported):
                logger.warning("Extension %s: keychain unavailable, secret %s is missing", ext.id, secret.name)
            elif value:
                found[secret.name] = value
        return found

    def is_set(self, ext: LoadedExtension, name: str) -> bool:
        value = self._keychain.get_secret(secret_key(ext.id, _declared(ext, name)))
        return isinstance(value, str) and bool(value)

    def set(self, ext: LoadedExtension, name: str, value: str) -> None:
        if not 1 <= len(value) <= MAX_SECRET_LENGTH:
            raise ValueError(f"a secret is 1-{MAX_SECRET_LENGTH} characters")
        _check(self._keychain.set_secret(secret_key(ext.id, _declared(ext, name)), value))

    def delete(self, ext: LoadedExtension, name: str) -> None:
        _check(self._keychain.delete_secret(secret_key(ext.id, _declared(ext, name))))


def _declared(ext: LoadedExtension, name: str) -> str:
    if name not in {s.name for s in ext.manifest.secrets}:
        raise UndeclaredSecret(name)
    return name


def _check(result: None | Unsupported) -> None:
    if isinstance(result, Unsupported):
        raise KeychainUnavailable(str(result))
