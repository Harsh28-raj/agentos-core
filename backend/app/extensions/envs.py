"""One isolated Python environment per extension, built with `uv` (SPEC-P2.2, FINAL_PLAN §5).

`ensure(ext)` returns the interpreter that runs the extension's MCP server, creating `<venv>` with `uv venv` and
installing its `requirements.txt` with `uv pip install`. A sha256 of `requirements.txt` is written into the venv as the
last step, so an unchanged extension never reinstalls and a half-finished install is redone. Executable extensions
need no environment. The `uv` binary, the venv location and the command runner are injected (bundled `uv.exe`: P1.9).
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import shutil
import sys
import sysconfig
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from .loader import LoadedExtension
from .manifest import PythonServer

logger = logging.getLogger(__name__)

VENV_DIRNAME = ".venv"
MARKER_FILENAME = ".requirements.sha256"
_HASH_FORMAT = b"agentos-env-v1\0"  # bump to force every environment to be rebuilt once
INSTALL_TIMEOUT_S = 600.0  # a first install downloads packages; generous, but never unbounded
OUTPUT_TAIL_CHARS = 4_000  # enough to show why uv failed, small enough to log
# uv runs package build backends (third-party code), so it gets the minimal env plus what downloads need.
_UV_EXTRA_ENV = ("HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "ALL_PROXY", "SSL_CERT_FILE", "SSL_CERT_DIR", "UV_CACHE_DIR",
                 "UV_INDEX_URL", "UV_EXTRA_INDEX_URL", "UV_PYTHON_INSTALL_DIR")


class EnvError(Exception):
    """The extension's environment could not be created. The message is safe to show and log."""


@dataclass(frozen=True, slots=True)
class CommandResult:
    returncode: int
    output_tail: str


class CommandRunner(Protocol):
    async def __call__(self, argv: Sequence[str], *, cwd: Path, timeout_s: float) -> CommandResult: ...


def minimal_env() -> dict[str, str]:
    """The MCP SDK's allow-list of harmless variables (PATH, SYSTEMROOT, TEMP, profile dirs). One list for both the
    MCP servers and `uv`, so the core's AI key and other secrets never reach either."""
    from mcp.client.stdio import get_default_environment  # lazy: importing mcp costs ~1.5 s

    return get_default_environment()


async def run_command(argv: Sequence[str], *, cwd: Path, timeout_s: float) -> CommandResult:
    """Runs a command with the minimal env, keeps only the tail of its combined output, kills it on timeout."""
    env = minimal_env() | _env_subset(_UV_EXTRA_ENV, os.environ)
    try:
        process = await asyncio.create_subprocess_exec(
            *argv, cwd=cwd, env=env, stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        )
    except OSError as e:
        raise EnvError(f"cannot run {Path(argv[0]).name}: {e.strerror or type(e).__name__}") from e
    tail = bytearray()
    try:
        async with asyncio.timeout(timeout_s):
            assert process.stdout is not None  # spawned with a pipe
            while chunk := await process.stdout.read(4096):
                tail += chunk
                del tail[:-OUTPUT_TAIL_CHARS]
            await process.wait()
    except TimeoutError:
        process.kill()
        await process.wait()
        raise EnvError(f"{Path(argv[0]).name} did not finish within {timeout_s:.0f} s") from None
    return CommandResult(process.returncode or 0, tail.decode("utf-8", errors="replace"))


def default_uv() -> str:
    """`uv` next to the frozen `orbaveld` (an installer that bundles it), else the one on PATH, else plain "uv" (the
    env build then fails with a clear "cannot run uv" error)."""
    exe = f"uv{sysconfig.get_config_var('EXE') or ''}"
    if getattr(sys, "frozen", False):
        bundled = Path(sys.executable).with_name(exe)
        if bundled.is_file():
            return str(bundled)
    return shutil.which("uv") or "uv"


def requirements_hash(path: Path) -> str:
    return hashlib.sha256(_HASH_FORMAT + path.read_bytes()).hexdigest()


def venv_python(venv: Path) -> Path:
    """`<venv>/Scripts/python.exe` on Windows, `<venv>/bin/python` elsewhere, from Python's own venv scheme."""
    scripts = sysconfig.get_path("scripts", "venv", vars={"base": str(venv), "platbase": str(venv)})
    return Path(scripts) / f"python{sysconfig.get_config_var('EXE') or ''}"


class EnvManager:
    """Creates and caches extension environments. Safe to call concurrently: one lock per venv folder."""

    def __init__(
        self,
        uv: str = "uv",
        *,
        venvs_root: Path | None = None,
        run: CommandRunner = run_command,
        install_timeout_s: float = INSTALL_TIMEOUT_S,
    ) -> None:
        self._uv = uv
        self._venvs_root = venvs_root  # set for read-only built-in folders (bundle); None = inside the extension
        self._run = run
        self._timeout_s = install_timeout_s
        self._locks: dict[Path, asyncio.Lock] = {}

    def venv_dir(self, ext: LoadedExtension) -> Path:
        return self._venvs_root / ext.id if self._venvs_root else ext.folder / VENV_DIRNAME

    async def ensure(self, ext: LoadedExtension) -> Path | None:
        """The python that runs `ext`, built or rebuilt only if `requirements.txt` changed; None for executables
        and core-runtime built-ins."""
        server = ext.manifest.server
        if not isinstance(server, PythonServer) or server.uses_core_runtime:  # core runtime: no env (D-46)
            return None
        venv = self.venv_dir(ext)
        async with self._locks.setdefault(venv, asyncio.Lock()):
            requirements = ext.folder / server.requirements
            try:
                wanted = requirements_hash(requirements)
            except OSError as e:
                raise EnvError(f"cannot read {server.requirements} ({e.strerror or type(e).__name__})") from e
            python = venv_python(venv)
            if python.is_file() and _read_marker(venv) == wanted:
                return python
            logger.info("Extension %s: building its environment in %s", ext.id, venv)
            await self._uv_step(ext, ["venv", str(venv), "--clear", "--quiet"])
            await self._uv_step(ext, ["pip", "install", "--python", str(python), "-r", str(requirements), "--quiet"])
            (venv / MARKER_FILENAME).write_text(wanted, encoding="utf-8")
            return python

    async def _uv_step(self, ext: LoadedExtension, args: list[str]) -> None:
        result = await self._run([self._uv, *args], cwd=ext.folder, timeout_s=self._timeout_s)
        if result.returncode != 0:
            raise EnvError(f"uv {args[0]} failed (exit {result.returncode}): {result.output_tail.strip()[-500:]}")


def _read_marker(venv: Path) -> str | None:
    try:
        return (venv / MARKER_FILENAME).read_text(encoding="utf-8").strip()
    except OSError:
        return None


def _env_subset(names: Sequence[str], source: Mapping[str, str]) -> dict[str, str]:
    return {name: source[name] for name in names if name in source}
