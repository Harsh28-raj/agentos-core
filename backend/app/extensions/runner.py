"""One extension's MCP server over stdio: spawn, handshake, list tools, call tools, stop (SPEC-P2.2).

Built on the official MCP Python SDK, which also owns graceful shutdown (close stdin, 2 s grace, then kill the whole
process tree: a Job Object on Windows, the process group on POSIX). The SDK connection must be opened and closed in
one task, so each runner keeps it in a background task until `stop()` or until the server's stdout ends (a crash).
The child gets a minimal environment plus only the secrets its manifest declares: the core's AI key never reaches an
extension (FINAL_PLAN §5). Its stderr is drained into a bounded rolling tail. Policy (restarts, approvals) is not
decided here: see supervisor.py and the P2.3 gateway.
"""
from __future__ import annotations

import asyncio
import codecs
import logging
import os
import threading
from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import IO, Any

from app.core import brand

from .core_runtime import CONTEXT_ENV, CoreRuntime
from .envs import EnvError
from .loader import LoadedExtension, current_core_version
from .manifest import ExtensionManifest, PythonServer

logger = logging.getLogger(__name__)

START_TIMEOUT_S = 20.0  # spawn + initialize + tools/list; the SDK import alone takes ~1.5 s in the child
CALL_TIMEOUT_S = 60.0  # default per tool call; callers may pass their own
STOP_TIMEOUT_S = 10.0  # above the SDK's own worst case (0.5 s flush + 2 s grace + kill + reap)
STDERR_MAX_LINES = 200
STDERR_MAX_LINE_CHARS = 1_000
MAX_TOOL_PAGES = 20  # tools/list pagination guard against a server that never stops paging
_ERROR_TEXT_CHARS = 300
# Set for every child: UTF-8 pipes on Windows, no user site-packages leaking into the extension's env.
_PYTHON_ENV = MappingProxyType({"PYTHONIOENCODING": "utf-8", "PYTHONNOUSERSITE": "1", "PYTHONUNBUFFERED": "1"})


class RunnerError(Exception):
    """Base for runner failures. Messages are safe to show and log (no secrets, no tool arguments)."""


class StartError(RunnerError):
    """The server could not be spawned or did not complete the MCP handshake."""


class NotRunning(RunnerError):
    pass


class ToolCallError(RunnerError):
    """The server answered a tool call with a protocol error, or the connection closed during the call."""


class ToolTimeout(ToolCallError):
    pass


@dataclass(frozen=True, slots=True)
class LaunchSpec:
    command: str
    args: tuple[str, ...]
    cwd: Path
    env: Mapping[str, str]  # merged over the SDK's minimal allow-list by the SDK itself


@dataclass(frozen=True, slots=True)
class ToolInfo:
    name: str
    title: str | None
    description: str
    input_schema: dict[str, Any] = field(hash=False)


@dataclass(frozen=True, slots=True)
class ToolResult:
    """MCP content blocks as plain JSON dicts (`{"type": "text", "text": ...}`), ready for redaction in P2.3."""

    content: tuple[dict[str, Any], ...]
    structured: dict[str, Any] | None
    is_error: bool


def child_env(manifest: ExtensionManifest, folder: Path, secrets: Mapping[str, str],
              core: CoreLaunch | None = None, extra: Mapping[str, str] | None = None) -> dict[str, str]:
    """Extra variables for the child: Python settings plus the declared secrets that the caller supplied.

    Undeclared entries in `secrets` are ignored, and a secret may not override a base variable (PATH, PYTHONPATH…).
    A core-runtime built-in (D-46) also gets the core's packages on its path and the non-secret context; `extra`
    holds core-provided variables such as the host API URL and token (SPEC-P5.4b).
    """
    from mcp.client.stdio import DEFAULT_INHERITED_ENV_VARS  # lazy: importing mcp costs ~1.5 s

    env = dict(_PYTHON_ENV)
    if isinstance(manifest.server, PythonServer):
        server_root = folder / manifest.server.root
        env["PYTHONPATH"] = core.runtime.python_path(server_root) if core else str(server_root)
    if core is not None:
        env[CONTEXT_ENV] = core.context
        # A core-runtime built-in imports the core's own packages, wherever the core found them, the user site
        # included (`pip install --user`); only isolated extensions are kept out of it.
        del env["PYTHONNOUSERSITE"]
    env.update(extra or {})
    reserved = {name.upper() for name in (*DEFAULT_INHERITED_ENV_VARS, *env)}
    for secret in manifest.secrets:
        value = secrets.get(secret.name)
        if value is None:
            continue
        if secret.name in reserved:
            logger.warning("Extension %s: secret %s skipped, it would override a base variable", manifest.id, secret.name)
            continue
        env[secret.name] = value
    return env


@dataclass(frozen=True, slots=True)
class CoreLaunch:
    """What a core-runtime built-in needs from the core: how to start its interpreter and the JSON context."""

    runtime: CoreRuntime
    context: str


def build_launch(ext: LoadedExtension, python: Path | None, secrets: Mapping[str, str],
                 core: CoreLaunch | None = None, extra: Mapping[str, str] | None = None) -> LaunchSpec:
    """`python -m <module>` in the extension's env, the core's interpreter for a core-runtime built-in (D-46), or
    the extension's executable; cwd is always the extension folder."""
    server = ext.manifest.server
    if isinstance(server, PythonServer) and server.uses_core_runtime:
        if core is None or not ext.builtin:
            raise EnvError(f"extension {ext.id} needs the core runtime, which only built-ins get")
        env = child_env(ext.manifest, ext.folder, secrets, core, extra)
        return LaunchSpec(str(core.runtime.executable), core.runtime.module_args(server.module), ext.folder, env)
    env = child_env(ext.manifest, ext.folder, secrets, extra=extra)
    if isinstance(server, PythonServer):
        if python is None:
            raise ValueError(f"extension {ext.id} runs Python and needs its environment's interpreter")
        return LaunchSpec(str(python), ("-m", server.module), ext.folder, env)
    return LaunchSpec(str(ext.folder / server.path), (), ext.folder, env)


class StderrTail:
    """Drains a child's stderr on a daemon thread into a rolling tail; memory stays bounded whatever the child writes.

    A thread, not the event loop, because anonymous pipes can't be read asynchronously on every Windows event loop.
    """

    def __init__(self, max_lines: int = STDERR_MAX_LINES, max_line_chars: int = STDERR_MAX_LINE_CHARS) -> None:
        self._lines: deque[str] = deque(maxlen=max_lines)
        self._max_chars = max_line_chars
        self._partial = ""
        self._decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        self._lock = threading.Lock()

    def open_pipe(self) -> IO[str]:
        """The write end to hand to the child. Close it once the child is spawned, so EOF can arrive."""
        read_fd, write_fd = os.pipe()
        threading.Thread(target=self._drain, args=(read_fd,), name="extension-stderr", daemon=True).start()
        return open(write_fd, "w", encoding="utf-8")  # noqa: SIM115 - closed by the caller right after the spawn

    def feed(self, data: bytes) -> None:
        text = self._decoder.decode(data, final=not data)
        with self._lock:
            parts = (self._partial + text).split("\n")
            self._partial = parts.pop()[: self._max_chars]
            self._lines.extend(line[: self._max_chars].rstrip("\r") for line in parts)
            if not data and self._partial:
                self._lines.append(self._partial)
                self._partial = ""

    def lines(self) -> tuple[str, ...]:
        with self._lock:
            return tuple(self._lines)

    def _drain(self, fd: int) -> None:
        with open(fd, "rb", buffering=0) as stream:
            while chunk := stream.read(4096):
                self.feed(chunk)
        self.feed(b"")


class McpRunner:
    """One connection to one MCP server process. Single use: create a new runner to start again."""

    def __init__(
        self, launch: LaunchSpec, *, start_timeout_s: float = START_TIMEOUT_S, call_timeout_s: float = CALL_TIMEOUT_S
    ) -> None:
        self._launch = launch
        self._start_timeout_s = start_timeout_s
        self._call_timeout_s = call_timeout_s
        self._stderr = StderrTail()
        self._session: Any = None  # mcp.ClientSession while running; Any keeps the SDK import lazy
        self._task: asyncio.Task[None] | None = None
        self._wake = asyncio.Event()  # stop requested, or the server's stdout ended
        self._exited = asyncio.Event()
        self._stopping = False
        self.exit_error: str | None = None  # why the connection ended, when it was not stop()

    async def start(self) -> tuple[ToolInfo, ...]:
        """Spawns the server and completes initialize + tools/list, or raises `StartError` (process already gone)."""
        if self._task is not None:
            raise RuntimeError("a runner starts only once")
        ready: asyncio.Future[tuple[ToolInfo, ...]] = asyncio.get_running_loop().create_future()
        self._task = asyncio.create_task(self._serve(ready), name=f"mcp-server:{Path(self._launch.cwd).name}")
        try:
            async with asyncio.timeout(self._start_timeout_s):
                return await asyncio.shield(ready)
        except TimeoutError:
            ready.cancel()
            await self.stop()
            raise StartError(f"no MCP handshake within {self._start_timeout_s:g} s") from None
        except StartError:
            await self.stop()
            raise

    async def call_tool(self, name: str, arguments: Mapping[str, Any], *, timeout_s: float | None = None) -> ToolResult:
        from mcp import MCPError

        session = self._session
        if session is None:
            raise NotRunning("the extension is not running")
        limit = timeout_s or self._call_timeout_s
        try:
            async with asyncio.timeout(limit):
                result = await session.call_tool(name, dict(arguments))
        except TimeoutError:
            raise ToolTimeout(f"tool {name!r} did not answer within {limit:g} s") from None
        except MCPError as e:
            raise ToolCallError(f"tool {name!r} failed: {e.message[:_ERROR_TEXT_CHARS]}") from e
        return ToolResult(
            content=tuple(block.model_dump(mode="json", by_alias=True, exclude_none=True) for block in result.content),
            structured=result.structured_content,
            is_error=bool(result.is_error),
        )

    @property
    def is_running(self) -> bool:
        return self._session is not None

    async def wait_exited(self) -> None:
        """Returns once the connection is closed for any reason (stop, crash, failed start)."""
        await self._exited.wait()

    async def stop(self) -> None:
        """Graceful stop (the SDK closes stdin, waits, kills the tree); cancelled if it overruns STOP_TIMEOUT_S."""
        self._stopping = True
        self._wake.set()
        if self._task is None or self._task.done():
            return
        if self._session is None:  # still in the handshake: nothing to close gracefully, and it may never answer
            self._task.cancel()
        await asyncio.wait([self._task], timeout=STOP_TIMEOUT_S)
        if not self._task.done():
            logger.warning("MCP server in %s did not stop in %g s; cancelling", self._launch.cwd, STOP_TIMEOUT_S)
            self._task.cancel()
            await asyncio.wait([self._task])

    def stderr_tail(self) -> tuple[str, ...]:
        return self._stderr.lines()

    async def _serve(self, ready: asyncio.Future[tuple[ToolInfo, ...]]) -> None:
        try:
            await self._connect_and_wait(ready)
            if not self._stopping:
                self.exit_error = "the server process exited"
        except Exception as e:  # noqa: BLE001 - one server's failure must become its error, never the core's
            self.exit_error = _describe(e)
            if not ready.done():
                ready.set_exception(StartError(f"server did not start ({self.exit_error})"))
        finally:
            self._session = None
            self._exited.set()

    async def _connect_and_wait(self, ready: asyncio.Future[tuple[ToolInfo, ...]]) -> None:
        import anyio
        from mcp import ClientSession
        from mcp.client.stdio import StdioServerParameters, stdio_client

        launch = self._launch
        params = StdioServerParameters(command=launch.command, args=list(launch.args), env=dict(launch.env),
                                       cwd=launch.cwd, encoding_error_handler="replace")
        errlog = self._stderr.open_pipe()
        try:
            async with stdio_client(params, errlog=errlog) as (read, write):
                errlog.close()  # the child has its own copy; ours would keep the drain thread from seeing EOF
                relay_send, relay_recv = anyio.create_memory_object_stream[Any](0)
                async with anyio.create_task_group() as group:
                    group.start_soon(self._relay, read, relay_send)
                    async with ClientSession(relay_recv, write, client_info=_client_info()) as session:
                        await session.initialize()
                        tools = await _list_tools(session)
                        self._session = session
                        if not ready.done():
                            ready.set_result(tools)
                        await self._wake.wait()
                        self._session = None
                    group.cancel_scope.cancel()
        finally:
            errlog.close()

    async def _relay(self, source: Any, sink: Any) -> None:
        """Forwards server messages to the session; the end of the stream is our crash signal."""
        import anyio

        async with sink:
            try:
                async for item in source:
                    await sink.send(item)
            except (anyio.ClosedResourceError, anyio.BrokenResourceError):
                pass
        self._wake.set()


def _client_info() -> Any:
    from mcp.types import Implementation

    return Implementation(name=brand.NAME, version=str(current_core_version() or "0.0.0"))


async def _list_tools(session: Any) -> tuple[ToolInfo, ...]:
    from mcp.types import PaginatedRequestParams

    tools: list[Any] = []
    cursor: str | None = None
    for _ in range(MAX_TOOL_PAGES):
        page = await session.list_tools(params=PaginatedRequestParams(cursor=cursor) if cursor else None)
        tools += page.tools
        cursor = page.next_cursor
        if not cursor:
            break
    return tuple(ToolInfo(t.name, t.title, t.description or "", dict(t.input_schema)) for t in tools)


def _describe(error: BaseException) -> str:
    """A short, loggable reason: the first leaf of an exception group, its type and message."""
    while isinstance(error, BaseExceptionGroup) and error.exceptions:
        error = error.exceptions[0]
    if isinstance(error, OSError) and error.strerror:
        return f"cannot run it: {error.strerror}"
    message = getattr(error, "message", None) or str(error) or type(error).__name__
    return f"{type(error).__name__}: {message}"[:_ERROR_TEXT_CHARS]
