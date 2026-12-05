"""Runs the extensions inside the core: discovery, background start, the gateway, shutdown (SPEC-P2.3).

`open_extension_host(roots)` is used once by the app lifespan. Starting happens in the background (creating an
extension's environment can take minutes), so the app is ready at once and each extension's tools appear as soon
as it runs. Desktop only: in server mode extensions are off (one user's local tools must never run for another).
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from .envs import EnvManager
from .gateway import Gateway
from .loader import DiscoveryResult, ExtensionRoot, LoadedExtension, current_core_version, discover
from .runner import ToolInfo
from .supervisor import ExtensionStatus, Supervisor

logger = logging.getLogger(__name__)


def default_builtin_dir() -> Path:
    """`extensions/` at the repository root (source checkout). The installer bundles it in P2.4 / P1.9."""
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
        if self._starting is None and self._discovery.extensions:
            self._starting = asyncio.create_task(self._supervisor.start_all(self._discovery.extensions),
                                                 name="extensions-start")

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
async def open_extension_host(roots: Sequence[ExtensionRoot], *,
                              supervisor: Supervisor | None = None) -> AsyncIterator[ExtensionHost]:
    discovery = await asyncio.to_thread(discover, roots, core_version=current_core_version())
    host = ExtensionHost(discovery, supervisor or Supervisor(EnvManager(), _no_secrets))
    logger.info("Extensions: %d found, %d skipped", len(discovery.extensions), len(discovery.problems))
    host.start()
    try:
        yield host
    finally:
        await host.close()
