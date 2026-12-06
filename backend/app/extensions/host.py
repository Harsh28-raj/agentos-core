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
from collections.abc import AsyncIterator, Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from app.platform import current

from .core_runtime import CoreRuntime
from .envs import EnvManager, default_uv
from .gateway import ApprovedCalls, Gateway
from .host_api import HostAccess
from .loader import DiscoveryResult, ExtensionRoot, LoadedExtension, Problem, current_core_version, discover
from .manifest import PythonServer
from .permissions import KeychainSecrets, KeychainUnavailable
from .runner import CoreLaunch, ToolInfo
from .supervisor import ExtensionState, ExtensionStatus, Supervisor, SupervisorOptions, UnknownExtension
from .usage import ExtensionUsage
from .views import ExtensionView, build_view

logger = logging.getLogger(__name__)


def default_builtin_dir() -> Path:
    """`extensions/` at the repository root in a checkout; inside the bundle when frozen (agentosd.spec ships it)."""
    bundle = getattr(sys, "_MEIPASS", None)
    if getattr(sys, "frozen", False) and bundle:
        return Path(bundle) / "extensions"
    return Path(__file__).resolve().parents[3] / "extensions"


@dataclass(frozen=True, slots=True)
class ExtensionTools:
    """One running extension and its tools, as offered to the agent."""

    id: str
    name: str
    description: str
    tools: tuple[ToolInfo, ...]


class ExtensionDisabled(RuntimeError):
    """The user turned this extension off (SPEC-P2.6)."""


class ExtensionHost:
    def __init__(self, discovery: DiscoveryResult, supervisor: Supervisor, *, disabled: Iterable[str] = (),
                 secrets: KeychainSecrets | None = None,
                 rediscover: Callable[[], DiscoveryResult] | None = None,
                 approved_calls: ApprovedCalls | None = None) -> None:
        """`rediscover` (blocking) re-reads the extension folders after an install or uninstall (SPEC-P3.3).
        `approved_calls` lets the host API accept writes only inside an approved call (SPEC-P5.3, D-52)."""
        self._discovery = discovery
        self._supervisor = supervisor
        self._disabled = set(disabled)
        self._secrets = secrets
        self._rediscover = rediscover
        self.gateway = Gateway(supervisor, self.installed, approved_calls=approved_calls)
        self._starting: asyncio.Task[object] | None = None

    def start(self) -> None:
        """Starts every enabled extension in the background (idempotent)."""
        enabled = [ext for ext in self._discovery.extensions if ext.id not in self._disabled]
        if self._starting is None and enabled:
            self._starting = asyncio.create_task(self._supervisor.start_all(enabled), name="extensions-start")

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
        """Running, enabled extensions that offer at least one tool, in discovery order."""
        tools = self._supervisor.tools()
        return [ExtensionTools(ext.id, ext.manifest.name, ext.manifest.description, tools[ext.id])
                for ext in self._discovery.extensions if tools.get(ext.id) and ext.id not in self._disabled]

    def statuses(self) -> dict[str, ExtensionStatus]:
        return self._supervisor.statuses()

    # --- install / uninstall (SPEC-P3.3): the installer's `HostControl` -----------------------------------------------

    def installed(self, extension_id: str) -> LoadedExtension | None:
        return self._discovery.get(extension_id)

    async def reload(self) -> None:
        """Re-reads the extension folders; running extensions keep running."""
        if self._rediscover is not None:
            self._discovery = await asyncio.to_thread(self._rediscover)

    async def unload(self, extension_id: str) -> None:
        """Stops the extension if it ever started (before its folder is replaced or deleted)."""
        if self._supervisor.status(extension_id) is not None:
            await self._supervisor.stop(extension_id)

    async def load(self, extension_id: str) -> None:
        """Starts a newly installed or updated extension now, unless the user turned it off."""
        ext = self._known(extension_id)
        if extension_id not in self._disabled:
            await self._supervisor.start(ext)

    # --- the Extensions page (SPEC-P2.6) ----------------------------------------------------------------------------

    def overview(self) -> list[ExtensionView]:
        """Every discovered extension, in discovery order: manifest facts, live status and call accounting."""
        statuses, usage = self._supervisor.statuses(), self.gateway.ledger.snapshot()
        return [self._view(ext, statuses, usage) for ext in self._discovery.extensions]

    def view(self, extension_id: str) -> ExtensionView:
        return self._view(self._known(extension_id), self._supervisor.statuses(), self.gateway.ledger.snapshot())

    def is_known(self, extension_id: str) -> bool:
        return self._discovery.get(extension_id) is not None

    def problems(self) -> tuple[Problem, ...]:
        return self._discovery.problems

    def disabled(self) -> list[str]:
        """Disabled ids in discovery order, then any unknown ones (an extension removed while off stays off)."""
        known = [ext.id for ext in self._discovery.extensions if ext.id in self._disabled]
        return known + sorted(self._disabled.difference(known))

    async def set_enabled(self, extension_id: str, enabled: bool) -> ExtensionView:
        """Off: stopped now. On: started now if extensions already started, else on first use. Raises
        `UnknownExtension`."""
        ext = self._known(extension_id)
        if enabled:
            self._disabled.discard(extension_id)
            if self._starting is not None:  # else it starts with the others on first use
                await self._supervisor.start(ext)
        else:
            self._disabled.add(extension_id)
            if self._supervisor.status(extension_id) is not None:
                await self._supervisor.stop(extension_id)
        return await asyncio.to_thread(self.view, extension_id)

    async def restart(self, extension_id: str) -> ExtensionView:
        """Stop + start with a clean crash history (the way out of `failed`). Raises `UnknownExtension`,
        `ExtensionDisabled`."""
        ext = self._known(extension_id)
        if extension_id in self._disabled:
            raise ExtensionDisabled(extension_id)
        if self._supervisor.status(extension_id) is None:
            await self._supervisor.start(ext)
        else:
            await self._supervisor.restart(extension_id)
        return await asyncio.to_thread(self.view, extension_id)

    async def set_secret(self, extension_id: str, name: str, value: str) -> ExtensionView:
        """Stores a declared secret (SPEC-P3.1), then restarts the extension if it runs: secrets are read at start.
        Raises `UnknownExtension`, `UndeclaredSecret`, `ValueError`, `KeychainUnavailable`."""
        ext = self._known(extension_id)
        await asyncio.to_thread(self._require_secrets().set, ext, name, value)
        return await self._restart_if_running(extension_id)

    async def delete_secret(self, extension_id: str, name: str) -> ExtensionView:
        ext = self._known(extension_id)
        await asyncio.to_thread(self._require_secrets().delete, ext, name)
        return await self._restart_if_running(extension_id)

    async def _restart_if_running(self, extension_id: str) -> ExtensionView:
        status = self._supervisor.status(extension_id)
        if status is not None and status.state is not ExtensionState.STOPPED and extension_id not in self._disabled:
            await self._supervisor.restart(extension_id)
        return await asyncio.to_thread(self.view, extension_id)

    def _require_secrets(self) -> KeychainSecrets:
        if self._secrets is None:
            raise KeychainUnavailable("no keychain is configured")
        return self._secrets

    def logs(self, extension_id: str) -> tuple[str, ...]:
        """The rolling stderr tail (P2.2), in memory only. Raises `UnknownExtension`."""
        self._known(extension_id)
        status = self._supervisor.status(extension_id)
        return status.stderr_tail if status else ()

    def _known(self, extension_id: str) -> LoadedExtension:
        ext = self._discovery.get(extension_id)
        if ext is None:
            raise UnknownExtension(extension_id)
        return ext

    def _view(self, ext: LoadedExtension, statuses: Mapping[str, ExtensionStatus],
              usage: Mapping[str, ExtensionUsage]) -> ExtensionView:
        """Blocking when the extension declares secrets (keychain reads): callers off the event loop use a thread."""
        secrets_set = {s.name: self._secrets.is_set(ext, s.name) for s in ext.manifest.secrets} if self._secrets else {}
        return build_view(ext, statuses.get(ext.id), usage.get(ext.id), enabled=ext.id not in self._disabled,
                          secrets_set=secrets_set)


@contextlib.asynccontextmanager
async def open_extension_host(roots: Sequence[ExtensionRoot], *, supervisor: Supervisor | None = None,
                              core_context: Callable[[], str] | None = None,
                              disabled: Iterable[str] = (),
                              secrets: KeychainSecrets | None = None,
                              host_access: HostAccess | None = None) -> AsyncIterator[ExtensionHost]:
    """`core_context` builds the JSON that core-runtime built-ins receive (D-46); blocking, so run in a thread.
    `disabled`: ids the user turned off (SPEC-P2.6); they never start. `host_access`: tokens + URL for the core
    host API (SPEC-P5.4b)."""
    discovery = await asyncio.to_thread(discover, roots, core_version=current_core_version())
    if supervisor is None:
        core = await _core_launch(core_context, discovery)
        secrets = secrets or KeychainSecrets(current())
        supervisor = Supervisor(EnvManager(default_uv()), secrets, options=SupervisorOptions(core=core, host=host_access))
    host = ExtensionHost(discovery, supervisor, disabled=disabled, secrets=secrets,
                         rediscover=lambda: discover(roots, core_version=current_core_version()),
                         approved_calls=host_access.tokens if host_access else None)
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
