"""Extensions: manifest schema and discovery (P2.1). The MCP runner (P2.2) and tool gateway (P2.3) build on these.

See docs/EXTENSIONS.md and docs/specs/SPEC-P2.1-extension-manifest.md.
"""
from __future__ import annotations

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

__all__ = [
    "MANIFEST_FILENAME",
    "DiscoveryResult",
    "ExtensionManifest",
    "ExtensionRoot",
    "LoadedExtension",
    "ManifestCache",
    "Permission",
    "Problem",
    "SemVer",
    "current_core_version",
    "default_roots",
    "discover",
    "user_extensions_dir",
]
