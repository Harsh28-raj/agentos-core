"""Value types for running untrusted code in an OS sandbox (SPEC-P3.4). OS-neutral; implementations live per OS
(`win_sandbox.py`) behind `Platform.run_sandboxed`, which returns `Unsupported` where none exists."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_MEMORY_LIMIT_BYTES = 512 * 1024 * 1024
DEFAULT_MAX_PROCESSES = 4  # the interpreter plus what the OS starts for it; code can't fork a swarm
DEFAULT_DISK_LIMIT_BYTES = 50 * 1024 * 1024  # everything it writes into its folder, output included


class SandboxError(RuntimeError):
    """The sandbox could not be set up or started. The message is safe to show."""


@dataclass(frozen=True, slots=True)
class SandboxRun:
    """One run: `argv[0]` is the program; `workdir` is the only folder it may write (it gets full access to it);
    `stdout` / `stderr` are files the caller created inside or outside `workdir` (the child gets only those handles);
    `readable_dirs` must be readable by the sandboxed program (its interpreter)."""

    argv: tuple[str, ...]
    workdir: Path
    stdout: Path
    stderr: Path
    timeout_s: float
    readable_dirs: tuple[Path, ...] = ()
    memory_limit_bytes: int = DEFAULT_MEMORY_LIMIT_BYTES
    max_processes: int = DEFAULT_MAX_PROCESSES
    disk_limit_bytes: int = DEFAULT_DISK_LIMIT_BYTES  # checked while it runs (no OS file-size cap on Windows)
    env: dict[str, str] = field(default_factory=dict)  # extra variables; the sandbox builds the rest from scratch


@dataclass(frozen=True, slots=True)
class SandboxResult:
    returncode: int
    timed_out: bool
    disk_limit_hit: bool = False
