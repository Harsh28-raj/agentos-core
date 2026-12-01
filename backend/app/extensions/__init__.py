"""Extensions: manifest schema and discovery (P2.1), environments, MCP runner and supervisor (P2.2). The tool gateway
(P2.3) builds on these. Importing this package does not import the MCP SDK (it loads when an extension starts).

See docs/EXTENSIONS.md, docs/specs/SPEC-P2.1-extension-manifest.md and docs/specs/SPEC-P2.2-mcp-runner.md.
"""
from __future__ import annotations

from .envs import EnvError, EnvManager
from .loader import (
    DiscoveryResult,
    ExtensionRoot,
    LoadedExtension,
    ManifestCache,
    Problem,
    current_core_version,
    default_roots,
    discover,
    user_extensions_dir,
)
from .manifest import MANIFEST_FILENAME, ExtensionManifest, Permission, SemVer
from .runner import RunnerError, StartError, ToolCallError, ToolInfo, ToolResult, ToolTimeout
from .supervisor import (
    BackoffPolicy,
    ExtensionNotRunning,
    ExtensionState,
    ExtensionStatus,
    Supervisor,
    SupervisorOptions,
    UnknownExtension,
)

__all__ = [
    "MANIFEST_FILENAME",
    "BackoffPolicy",
    "DiscoveryResult",
    "EnvError",
    "EnvManager",
    "ExtensionManifest",
    "ExtensionNotRunning",
    "ExtensionRoot",
    "ExtensionState",
    "ExtensionStatus",
    "LoadedExtension",
    "ManifestCache",
    "Permission",
    "Problem",
    "RunnerError",
    "SemVer",
    "StartError",
    "Supervisor",
    "SupervisorOptions",
    "ToolCallError",
    "ToolInfo",
    "ToolResult",
    "ToolTimeout",
    "UnknownExtension",
    "current_core_version",
    "default_roots",
    "discover",
    "user_extensions_dir",
]
