"""What the Extensions page shows about one extension (SPEC-P2.6): manifest facts + live status + call accounting."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from .loader import LoadedExtension, Problem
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

    def as_dict(self) -> dict[str, Any]:
        out = asdict(self)
        out["state"] = str(self.state)
        out["tools"], out["missing_secrets"] = list(self.tools), list(self.missing_secrets)
        return out


def build_view(ext: LoadedExtension, status: ExtensionStatus | None, usage: ExtensionUsage | None,
               *, enabled: bool) -> ExtensionView:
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
    )


def problem_dict(problem: Problem) -> dict[str, str]:
    """Folder name only, not the full path: the page needs to say which folder, not where the user's home is."""
    return {"id": problem.id, "folder": problem.folder.name, "reason": problem.reason}
