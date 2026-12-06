"""Runs the extensions inside the core: discovery, background start, the gateway, shutdown (SPEC-P2.3).

`open_extension_host(roots)` is used once by the app lifespan. Starting happens in the background (creating an
extension's environment can take minutes), so the app is ready at once and each extension's tools appear as soon
as it runs. Desktop only: in server mode extensions are off (one user's local tools must never run for another).
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import sys
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from .core_runtime import CoreRuntime
from .envs import EnvManager
from .gateway import Gateway
from .loader import DiscoveryResult, ExtensionRoot, LoadedExtension, current_core_version, discover
from .manifest import PythonServer
from .runner import CoreLaunch, ToolInfo
from .supervisor import ExtensionStatus, Supervisor, SupervisorOptions

logger = logging.getLogger(__name__)


def default_builtin_dir() -> Path:
    """`extensions/` at the repository root in a checkout; inside the bundle when frozen (agentosd.spec ships it)."""
    bundle = getattr(sys, "_MEIPASS", None)
    if getattr(sys, "frozen", False) and bundle:
        return Path(bundle) / "extensions"
    return Path(__file__).resolve().parents[3] / "extensions"


def _no_secrets(_ext: LoadedExtension) -> Mapping[str, str]:
    return {}  # P3.1 supplies declared secrets from the keychain


@dataclass(frozen=True, slots=True)
class ExtensionTools:
    """One running extension and its tools, as offered to the agent."""

    id: str
    name: str
    description: str
    tools: tuple[ToolInfo, ...]


class ExtensionHost:
    def __init__(self, discovery: DiscoveryResult, supervisor: Supervisor) -> None:
        self._discovery = discovery
        self._supervisor = supervisor
        self.gateway = Gateway(supervisor, discovery.get)
        self._starting: asyncio.Task[object] | None = None

    def start(self) -> None:
        """Starts every discovered extension in the background (idempotent)."""
        if self._starting is None and self._discovery.extensions:
            self._starting = asyncio.create_task(self._supervisor.start_all(self._discovery.extensions),
                                                 name="extensions-start")

    async def ensure_started(self) -> None:
        """Starts the extensions on first use and waits until each is running or has failed (SPEC-P2.4: an idle
        app must stay within its RAM budget, and every extension is a process of its own)."""
        self.start()
        if self._starting is not None:
            await asyncio.shield(self._starting)

    async def close(self) -> None:
        if self._starting is not None and not self._starting.done():
            self._starting.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._starting
        await self._supervisor.stop_all()

    def running(self) -> list[ExtensionTools]:
        """Running extensions that offer at least one tool, in discovery order."""
        tools = self._supervisor.tools()
        return [ExtensionTools(ext.id, ext.manifest.name, ext.manifest.description, tools[ext.id])
                for ext in self._discovery.extensions if tools.get(ext.id)]

    def statuses(self) -> dict[str, ExtensionStatus]:
        return self._supervisor.statuses()


@contextlib.asynccontextmanager
async def open_extension_host(roots: Sequence[ExtensionRoot], *, supervisor: Supervisor | None = None,
                              core_context: Callable[[], str] | None = None) -> AsyncIterator[ExtensionHost]:
    """`core_context` builds the JSON that core-runtime built-ins receive (D-46); blocking, so run in a thread."""
    discovery = await asyncio.to_thread(discover, roots, core_version=current_core_version())
    if supervisor is None:
        core = await _core_launch(core_context, discovery)
        supervisor = Supervisor(EnvManager(), _no_secrets, options=SupervisorOptions(core=core))
    host = ExtensionHost(discovery, supervisor)
    logger.info("Extensions: %d found, %d skipped; they start on first use", len(discovery.extensions),
                len(discovery.problems))
    try:
        yield host
    finally:
        await host.close()


async def _core_launch(core_context: Callable[[], str] | None, discovery: DiscoveryResult) -> CoreLaunch | None:
    needs_core = any(ext.builtin and isinstance(ext.manifest.server, PythonServer) and ext.manifest.server.uses_core_runtime
                     for ext in discovery.extensions)
    if core_context is None or not needs_core:
        return None
    try:
        context = await asyncio.to_thread(core_context)
    except Exception:  # noqa: BLE001 - without a context the core-runtime built-ins fail; the app must still start
        logger.exception("Extensions: could not build the core context; core-runtime built-ins will not start")
        return None
    return CoreLaunch(CoreRuntime.current(), context)
