"""Owns every extension process: start/stop/restart, status, crash restarts with back-off (SPEC-P2.2).

One extension can never affect another or the core: each has its own lock, runner and error state, and every failure
becomes that extension's status instead of an exception for the caller. Starts run at most `max_parallel_starts` at
a time. The supervisor lists tools by extension id and forwards calls; it never decides approvals, redaction or cost
(the P2.3 gateway does). Environments, secrets, the runner factory and the clock are injected.
"""
from __future__ import annotations

import asyncio
import logging
import time
from collections import deque
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any, Protocol

from .envs import EnvError
from .host_api import HostAccess, host_env
from .loader import LoadedExtension
from .runner import CoreLaunch, LaunchSpec, McpRunner, NotRunning, StartError, ToolInfo, ToolResult, build_launch

logger = logging.getLogger(__name__)

MAX_PARALLEL_STARTS = 4  # env builds and interpreter start-ups are CPU/disk heavy; keep the machine responsive


class ExtensionState(StrEnum):
    STOPPED = "stopped"
    STARTING = "starting"
    RUNNING = "running"
    CRASHED = "crashed"  # waiting out the back-off before the next start
    FAILED = "failed"  # gave up, or cannot start at all; `restart()` re-arms it


class UnknownExtension(LookupError):
    pass


class ExtensionNotRunning(NotRunning):
    pass


@dataclass(frozen=True, slots=True)
class BackoffPolicy:
    """Restart after 1, 2, 4, 8, 16 s (capped at `max_s`); more than `max_restarts` crashes in `window_s` → failed."""

    base_s: float = 1.0
    factor: float = 2.0
    max_s: float = 30.0
    max_restarts: int = 5
    window_s: float = 300.0

    def delay_s(self, crash_number: int) -> float:
        """Delay before the restart that follows the `crash_number`-th crash in the window (1-based)."""
        return min(self.max_s, self.base_s * self.factor ** (crash_number - 1))


@dataclass(frozen=True, slots=True)
class ExtensionStatus:
    id: str
    state: ExtensionState
    last_error: str | None
    stderr_tail: tuple[str, ...]
    tool_names: tuple[str, ...]
    recent_crashes: int
    missing_secrets: tuple[str, ...]


class EnvProvider(Protocol):
    async def ensure(self, ext: LoadedExtension) -> Path | None: ...


class Runner(Protocol):
    exit_error: str | None

    async def start(self) -> tuple[ToolInfo, ...]: ...
    async def call_tool(self, name: str, arguments: Mapping[str, Any], *, timeout_s: float | None = None) -> ToolResult: ...
    async def wait_exited(self) -> None: ...
    async def stop(self) -> None: ...
    def stderr_tail(self) -> tuple[str, ...]: ...


SecretSource = Callable[[LoadedExtension], Mapping[str, str]]  # declared secret name → value (P3.1: keychain)
RunnerFactory = Callable[[LaunchSpec], Runner]


@dataclass(eq=False)
class _Slot:
    """Mutable per-extension state; only the supervisor touches it, and only under `lock` for transitions."""

    ext: LoadedExtension
    state: ExtensionState = ExtensionState.STOPPED
    runner: Runner | None = None
    tools: tuple[ToolInfo, ...] = ()
    last_error: str | None = None
    stderr_tail: tuple[str, ...] = ()
    missing_secrets: tuple[str, ...] = ()
    crashes: deque[float] = field(default_factory=deque)
    restart_task: asyncio.Task[None] | None = None
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    def snapshot(self) -> ExtensionStatus:
        tail = self.runner.stderr_tail() if self.runner else self.stderr_tail
        return ExtensionStatus(self.ext.id, self.state, self.last_error, tail, tuple(t.name for t in self.tools),
                               len(self.crashes), self.missing_secrets)


class Clock(Protocol):
    def now(self) -> float: ...
    async def sleep(self, seconds: float) -> None: ...


class SystemClock:
    def now(self) -> float:
        return time.monotonic()

    async def sleep(self, seconds: float) -> None:
        await asyncio.sleep(seconds)


@dataclass(frozen=True, slots=True)
class SupervisorOptions:
    policy: BackoffPolicy = field(default_factory=BackoffPolicy)
    max_parallel_starts: int = MAX_PARALLEL_STARTS
    clock: Clock = field(default_factory=SystemClock)
    core: CoreLaunch | None = None  # how core-runtime built-ins start (D-46); None = they fail to start
    host: HostAccess | None = None  # host API tokens for mediated permissions (SPEC-P5.4b); None = no host access


class Supervisor:
    def __init__(
        self,
        envs: EnvProvider,
        secrets: SecretSource,
        runner_factory: RunnerFactory = McpRunner,
        options: SupervisorOptions | None = None,
    ) -> None:
        self._envs = envs
        self._secrets = secrets
        self._runner_factory = runner_factory
        self._options = options or SupervisorOptions()
        self._starts = asyncio.Semaphore(self._options.max_parallel_starts)
        self._slots: dict[str, _Slot] = {}
        self._background: set[asyncio.Task[None]] = set()  # strong refs, so watch tasks aren't garbage-collected

    # --- commands -------------------------------------------------------------------------------------------------

    async def start(self, ext: LoadedExtension) -> ExtensionStatus:
        """Starts a stopped extension. Never raises for the extension's own failures: they end up in the status."""
        slot = self._slots.setdefault(ext.id, _Slot(ext))
        async with slot.lock:
            if slot.state is ExtensionState.STOPPED:
                slot.ext = ext  # a stopped extension may have been updated on disk
                await self._launch(slot)
            return slot.snapshot()

    async def start_all(self, extensions: Iterable[LoadedExtension]) -> dict[str, ExtensionStatus]:
        statuses = await asyncio.gather(*(self.start(ext) for ext in extensions))
        return {status.id: status for status in statuses}

    async def stop(self, extension_id: str) -> ExtensionStatus:
        slot = self._slot(extension_id)
        async with slot.lock:
            await self._stop_locked(slot)
            return slot.snapshot()

    async def restart(self, extension_id: str) -> ExtensionStatus:
        """Stop + start with a clean crash history: the way out of `failed`."""
        slot = self._slot(extension_id)
        async with slot.lock:
            await self._stop_locked(slot)
            await self._launch(slot)
            return slot.snapshot()

    async def stop_all(self) -> None:
        """For shutdown: stops every extension in parallel; one failing stop never blocks the others."""
        results = await asyncio.gather(*(self.stop(ext_id) for ext_id in list(self._slots)), return_exceptions=True)
        for ext_id, result in zip(list(self._slots), results, strict=True):
            if isinstance(result, BaseException):
                logger.error("Extension %s did not stop cleanly: %s", ext_id, result)

    async def call_tool(
        self, extension_id: str, tool: str, arguments: Mapping[str, Any], *, timeout_s: float | None = None
    ) -> ToolResult:
        """Forwards a call that the gateway (P2.3) already approved. Raises `ExtensionNotRunning`, `ToolCallError`."""
        slot = self._slot(extension_id)
        runner = slot.runner
        if slot.state is not ExtensionState.RUNNING or runner is None:
            raise ExtensionNotRunning(f"extension {extension_id} is {slot.state}")
        try:
            return await runner.call_tool(tool, arguments, timeout_s=timeout_s)
        except NotRunning as e:
            raise ExtensionNotRunning(f"extension {extension_id} stopped") from e

    # --- queries --------------------------------------------------------------------------------------------------

    def status(self, extension_id: str) -> ExtensionStatus | None:
        slot = self._slots.get(extension_id)
        return slot.snapshot() if slot else None

    def statuses(self) -> dict[str, ExtensionStatus]:
        return {ext_id: slot.snapshot() for ext_id, slot in self._slots.items()}

    def tools(self) -> dict[str, tuple[ToolInfo, ...]]:
        """Tools of the running extensions, keyed by extension id."""
        return {ext_id: slot.tools for ext_id, slot in self._slots.items() if slot.state is ExtensionState.RUNNING}

    # --- lifecycle internals (callers hold slot.lock) -------------------------------------------------------------

    def _slot(self, extension_id: str) -> _Slot:
        try:
            return self._slots[extension_id]
        except KeyError:
            raise UnknownExtension(extension_id) from None

    async def _launch(self, slot: _Slot) -> None:
        slot.state, slot.last_error = ExtensionState.STARTING, None
        ext = slot.ext
        try:
            async with self._starts:
                python = await self._envs.ensure(ext)
                secrets = self._secrets(ext)
                slot.missing_secrets = tuple(s.name for s in ext.manifest.secrets if s.name not in secrets)
                launch = build_launch(ext, python, secrets, self._options.core, host_env(self._options.host, ext))
                runner = slot.runner = self._runner_factory(launch)
                slot.tools = await runner.start()
        except EnvError as e:
            self._fail(slot, str(e))
            return
        except StartError as e:
            self._on_crash(slot, str(e))
            return
        except Exception:  # noqa: BLE001 - a bug in one extension's start must not stop the others
            logger.exception("Extension %s: unexpected error while starting", ext.id)
            self._fail(slot, "unexpected error while starting (see the log)")
            return
        slot.state = ExtensionState.RUNNING
        logger.info("Extension %s running with %d tools", ext.id, len(slot.tools))
        self._spawn(self._watch(slot, runner))

    async def _stop_locked(self, slot: _Slot) -> None:
        if slot.restart_task:
            slot.restart_task.cancel()
            slot.restart_task = None
        runner, slot.runner = slot.runner, None  # detach first, so the watcher doesn't count this as a crash
        self._revoke_host_access(slot)
        slot.state, slot.tools, slot.last_error = ExtensionState.STOPPED, (), None
        slot.crashes.clear()
        if runner:
            await runner.stop()
            slot.stderr_tail = runner.stderr_tail()

    async def _watch(self, slot: _Slot, runner: Runner) -> None:
        await runner.wait_exited()
        if slot.runner is runner and slot.state is ExtensionState.RUNNING:
            self._on_crash(slot, runner.exit_error or "the server process exited")

    def _on_crash(self, slot: _Slot, reason: str) -> None:
        """Synchronous on purpose: the state change and the restart scheduling can't interleave with other tasks."""
        policy, now = self._options.policy, self._options.clock.now()
        slot.crashes.append(now)
        while now - slot.crashes[0] > policy.window_s:
            slot.crashes.popleft()
        self._detach(slot)
        if len(slot.crashes) > policy.max_restarts:
            self._fail(slot, f"gave up after {len(slot.crashes)} crashes in {policy.window_s:g} s: {reason}")
            return
        delay = policy.delay_s(len(slot.crashes))
        slot.state, slot.last_error = ExtensionState.CRASHED, reason
        logger.warning("Extension %s crashed (%s); restarting in %g s", slot.ext.id, reason, delay)
        slot.restart_task = self._spawn(self._restart_later(slot, delay))

    async def _restart_later(self, slot: _Slot, delay_s: float) -> None:
        await self._options.clock.sleep(delay_s)
        async with slot.lock:
            if slot.state is ExtensionState.CRASHED:
                slot.restart_task = None
                await self._launch(slot)

    def _fail(self, slot: _Slot, reason: str) -> None:
        self._detach(slot)
        slot.state, slot.last_error = ExtensionState.FAILED, reason
        logger.error("Extension %s failed: %s", slot.ext.id, reason)

    def _revoke_host_access(self, slot: _Slot) -> None:
        if self._options.host is not None:
            self._options.host.tokens.revoke(slot.ext.id)  # a stopped or crashed process keeps no host access

    def _detach(self, slot: _Slot) -> None:
        self._revoke_host_access(slot)
        if slot.runner:
            slot.stderr_tail = slot.runner.stderr_tail()
        slot.runner, slot.tools = None, ()

    def _spawn(self, coro: Awaitable[None]) -> asyncio.Task[None]:
        task: asyncio.Task[None] = asyncio.ensure_future(coro)
        self._background.add(task)
        task.add_done_callback(self._background.discard)
        return task
