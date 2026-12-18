"""How a core-runtime built-in is launched (D-46, SPEC-P2.4).

A built-in that declares `"runtime": "core"` runs on the core's own interpreter and packages instead of a uv
environment: `python -m <module>` from a checkout, `orbaveld ext-run <module>` from the frozen sidecar (a frozen
executable has no `-m`). It still gets its own process, MCP over stdio and the gateway. The only extra input is a
non-secret JSON context (`<ENV_PREFIX>_EXTENSION_CONTEXT`); isolated extensions never receive it.
"""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

from app.core import brand

CONTEXT_ENV = f"{brand.ENV_PREFIX}_EXTENSION_CONTEXT"  # core → built-in only, so no legacy names
EXT_RUN_COMMAND = "ext-run"


@dataclass(frozen=True, slots=True)
class CoreRuntime:
    """The running core: its interpreter, whether it is frozen, and the folder its `app` package imports from."""

    executable: Path
    frozen: bool
    import_root: Path | None  # None when frozen: the code lives inside the bundle

    @classmethod
    def current(cls) -> CoreRuntime:
        frozen = bool(getattr(sys, "frozen", False))
        import_root = None if frozen else Path(__file__).resolve().parents[2]
        return cls(Path(sys.executable), frozen, import_root)

    def module_args(self, module: str) -> tuple[str, ...]:
        return (EXT_RUN_COMMAND, module) if self.frozen else ("-m", module)

    def python_path(self, server_root: Path) -> str:
        """The server root first (the extension's own modules), then the core's packages in a checkout."""
        parts = [str(server_root)] + ([str(self.import_root)] if self.import_root else [])
        return os.pathsep.join(parts)
