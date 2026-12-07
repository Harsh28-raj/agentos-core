"""What the Extensions page shows about one extension (SPEC-P2.6): manifest facts + live status + call accounting."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass
from typing import Any

from .loader import LoadedExtension, Problem
from .manifest import SemVer
from .permissions import describe, describe_permissions
from .registry import RegistryEntry
from .supervisor import ExtensionState, ExtensionStatus
from .usage import ExtensionUsage


@dataclass(frozen=True, slots=True)
class ExtensionView:
    id: str
    name: str
    version: str
    publisher: str
    description: str
    builtin: bool
    enabled: bool
    state: ExtensionState
    tools: tuple[str, ...]
    last_error: str | None
    recent_crashes: int
    missing_secrets: tuple[str, ...]
    usage: ExtensionUsage
    full_trust: bool = False
    permissions: tuple[dict[str, str], ...] = ()          # described (SPEC-P3.1)
    secrets: tuple[dict[str, Any], ...] = ()              # {name, description, set}: never a value
    ui_slot: str | None = None                            # "panel" | "radial" (the radial menu, SPEC-P6.1)

    def as_dict(self) -> dict[str, Any]:
        out = asdict(self)
        out["state"] = str(self.state)
        out["tools"], out["missing_secrets"] = list(self.tools), list(self.missing_secrets)
        out["permissions"], out["secrets"] = list(self.permissions), list(self.secrets)
        return out


def build_view(ext: LoadedExtension, status: ExtensionStatus | None, usage: ExtensionUsage | None,
               *, enabled: bool, secrets_set: Mapping[str, bool] | None = None) -> ExtensionView:
    """`status` is None for an extension that never started (extensions start on first use, SPEC-P2.4)."""
    m = ext.manifest
    return ExtensionView(
        id=ext.id, name=m.name, version=m.version, publisher=m.publisher, description=m.description,
        builtin=ext.builtin, enabled=enabled,
        state=status.state if status else ExtensionState.STOPPED,
        tools=status.tool_names if status else (),
        last_error=status.last_error if status else None,
        recent_crashes=status.recent_crashes if status else 0,
        missing_secrets=status.missing_secrets if status else (),
        usage=usage or ExtensionUsage(),
        full_trust=m.full_trust,
        ui_slot=m.ui.slot if m.ui else None,
        permissions=tuple(describe(m)),
        secrets=tuple({"name": s.name, "description": s.description, "set": bool((secrets_set or {}).get(s.name))}
                      for s in m.secrets),
    )


def problem_dict(problem: Problem) -> dict[str, str]:
    """Folder name only, not the full path: the page needs to say which folder, not where the user's home is."""
    return {"id": problem.id, "folder": problem.folder.name, "reason": problem.reason}


def registry_entry_dict(entry: RegistryEntry, installed: LoadedExtension | None) -> dict[str, Any]:
    """One registry entry for the install prompt (SPEC-P3.3): what it asks for and how it relates to what is here."""
    installed_version = installed.manifest.version if installed else None
    return {
        "id": entry.id, "name": entry.name, "version": entry.version, "publisher": entry.publisher,
        "description": entry.description, "size": entry.size,
        "permissions": describe_permissions(entry.permissions, full_trust=entry.full_trust),
        "full_trust": entry.full_trust,
        "installed_version": installed_version,
        "builtin": bool(installed and installed.builtin),
        "update_available": bool(installed and not installed.builtin
                                 and entry.semver() > SemVer.parse(installed.manifest.version)),
    }
