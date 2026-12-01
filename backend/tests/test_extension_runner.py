"""P2.2: extension environments, the stdio MCP runner and the supervisor (docs/specs/SPEC-P2.2-mcp-runner.md).

Real stdio round-trips use a tiny stdlib MCP server written into tmp_path (starts in ~0.1 s); one test runs a real
MCP SDK server (slower: the SDK import alone takes ~1.5 s in the child). Supervisor policy is tested with fake
runners and a fake clock, so no test sleeps for real back-off delays.
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

from app.extensions import ExtensionManifest, LoadedExtension
from app.extensions.envs import MARKER_FILENAME, CommandResult, EnvError, EnvManager, run_command, venv_python
from app.extensions.runner import (
    LaunchSpec,
    McpRunner,
    StartError,
    StderrTail,
    ToolCallError,
    ToolInfo,
    ToolResult,
    ToolTimeout,
    build_launch,
    child_env,
)
from app.extensions.supervisor import (
    BackoffPolicy,
    ExtensionNotRunning,
    ExtensionState,
    Supervisor,
    SupervisorOptions,
    UnknownExtension,
)

PYTHON = Path(sys.executable)

FAKE_SERVER = r'''
import json, os, sys, time
MODE = os.environ.get("FAKE_MODE", "ok")
def send(mid, result):
    sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": mid, "result": result}) + "\n")
    sys.stdout.flush()
print("fake server up", file=sys.stderr, flush=True)
if MODE == "garbage":
    print("this is not json-rpc", flush=True)
    sys.exit(2)
TOOLS = [{"name": n, "description": n, "inputSchema": {"type": "object"}} for n in ("echo", "env", "sleep", "crash")]
while line := sys.stdin.readline():
    msg = json.loads(line)
    mid, method = msg.get("id"), msg.get("method")
    if mid is None:
        continue
    if method == "initialize":
        if MODE == "hang":
            continue
        send(mid, {"protocolVersion": msg["params"]["protocolVersion"], "capabilities": {"tools": {}},
                   "serverInfo": {"name": "fake", "version": "1.0.0"}})
    elif method == "tools/list":
        send(mid, {"tools": TOOLS})
    elif method == "tools/call":
        name, args = msg["params"]["name"], msg["params"].get("arguments") or {}
        if name == "crash":
            print("boom: crashing on purpose", file=sys.stderr, flush=True)
            os._exit(3)
        if name == "sleep":
            time.sleep(args.get("seconds", 5))
        env = {"keys": sorted(os.environ), "token": os.environ.get("FAKE_TOKEN"), "cwd": os.getcwd()}
        text = {"echo": args.get("text", ""), "env": json.dumps(env), "sleep": "done"}[name]
        send(mid, {"content": [{"type": "text", "text": text}], "isError": False})
    else:
        sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "no"}}) + "\n")
        sys.stdout.flush()
'''

SDK_SERVER = '''
from mcp.server import MCPServer

app = MCPServer("sdk-fake")


@app.tool()
def add(a: int, b: int) -> int:
    return a + b


if __name__ == "__main__":
    app.run()
'''


def run(coro):
    return asyncio.run(coro)


def make_ext(root: Path, ext_id: str = "fake-ext", *, source: str = FAKE_SERVER, executable: bool = False,
             secrets: Sequence[str] = ("FAKE_MODE", "FAKE_TOKEN")) -> LoadedExtension:
    folder = root / ext_id
    (folder / "server").mkdir(parents=True)
    (folder / "server" / "requirements.txt").write_text("# none\n", encoding="utf-8")
    (folder / "server" / "fake_server.py").write_text(source, encoding="utf-8")
    server = ({"type": "executable", "path": "server/fake.exe"} if executable
              else {"type": "python", "module": "fake_server"})
    manifest = ExtensionManifest.model_validate({
        "manifest_version": 1, "id": ext_id, "name": "Fake", "version": "1.0.0", "publisher": "tests",
        "core": {"min": "0.1.0"}, "secrets": [{"name": name} for name in secrets], "server": server,
    })
    return LoadedExtension(manifest, folder, builtin=False)


def launch_for(ext: LoadedExtension, **secrets: str) -> LaunchSpec:
    return build_launch(ext, PYTHON, secrets)


def text_of(result: ToolResult) -> str:
    return result.content[0]["text"]


# --- environments ---------------------------------------------------------------------------------------------


class FakeUv:
    """Records uv invocations; `venv` creates the interpreter file the way uv would."""

    def __init__(self, fail_step: str | None = None) -> None:
        self.calls: list[str] = []
        self.fail_step = fail_step

    async def __call__(self, argv: Sequence[str], *, cwd: Path, timeout_s: float) -> CommandResult:
        step = argv[1]
        self.calls.append(step if step == "pip" else f"venv{' --clear' if '--clear' in argv else ''}")
        await asyncio.sleep(0.01)  # lets concurrent callers overlap
        if step == "venv":
            python = venv_python(Path(argv[2]))
            python.parent.mkdir(parents=True, exist_ok=True)
            python.write_text("", encoding="utf-8")
        return CommandResult(1, "resolution failed") if step == self.fail_step else CommandResult(0, "")


def test_first_ensure_creates_the_env_installs_and_writes_the_marker(tmp_path):
    ext, uv = make_ext(tmp_path), FakeUv()
    python = run(EnvManager(run=uv).ensure(ext))
    assert uv.calls == ["venv --clear", "pip"]
    assert python == venv_python(ext.folder / ".venv") and python.is_file()
    assert (ext.folder / ".venv" / MARKER_FILENAME).is_file()


def test_unchanged_requirements_never_reinstall(tmp_path):
    ext, uv = make_ext(tmp_path), FakeUv()
    run(EnvManager(run=uv).ensure(ext))
    run(EnvManager(run=uv).ensure(ext))  # a new manager: the cache is the marker on disk, not memory
    assert uv.calls == ["venv --clear", "pip"]


def test_changed_requirements_rebuild_the_env_from_scratch(tmp_path):
    ext, uv = make_ext(tmp_path), FakeUv()
    manager = EnvManager(run=uv)
    run(manager.ensure(ext))
    (ext.folder / "server" / "requirements.txt").write_text("httpx==0.28.1\n", encoding="utf-8")
    run(manager.ensure(ext))
    assert uv.calls == ["venv --clear", "pip", "venv --clear", "pip"]


def test_failed_install_raises_and_is_retried_next_time(tmp_path):
    ext = make_ext(tmp_path)
    with pytest.raises(EnvError, match="uv pip failed .*resolution failed"):
        run(EnvManager(run=FakeUv(fail_step="pip")).ensure(ext))
    assert not (ext.folder / ".venv" / MARKER_FILENAME).exists()
    uv = FakeUv()
    run(EnvManager(run=uv).ensure(ext))
    assert uv.calls == ["venv --clear", "pip"]


def test_missing_uv_is_an_env_error(tmp_path):
    ext = make_ext(tmp_path)
    with pytest.raises(EnvError, match="cannot run"):
        run(EnvManager(uv=str(tmp_path / "no-such-uv")).ensure(ext))


def test_executable_extensions_need_no_env(tmp_path):
    uv = FakeUv()
    assert run(EnvManager(run=uv).ensure(make_ext(tmp_path, executable=True))) is None
    assert uv.calls == []


def test_concurrent_ensures_of_one_extension_install_once(tmp_path):
    ext, uv = make_ext(tmp_path), FakeUv()
    manager = EnvManager(run=uv)

    async def both():
        return await asyncio.gather(manager.ensure(ext), manager.ensure(ext))

    first, second = run(both())
    assert first == second and uv.calls == ["venv --clear", "pip"]


def test_venvs_root_keeps_read_only_builtin_folders_untouched(tmp_path):
    ext = make_ext(tmp_path / "bundle")
    python = run(EnvManager(venvs_root=tmp_path / "envs", run=FakeUv()).ensure(ext))
    assert python == venv_python(tmp_path / "envs" / "fake-ext")
    assert not (ext.folder / ".venv").exists()


def test_commands_that_overrun_are_killed(tmp_path):
    with pytest.raises(EnvError, match="did not finish"):
        run(run_command([sys.executable, "-c", "import time; time.sleep(30)"], cwd=tmp_path, timeout_s=0.5))


@pytest.mark.skipif(shutil.which("uv") is None, reason="needs uv on PATH")
def test_real_uv_builds_a_working_env(tmp_path):
    ext = make_ext(tmp_path)
    python = run(EnvManager().ensure(ext))
    assert python.is_file() and python.is_relative_to(ext.folder / ".venv")


# --- runner: launch and env -----------------------------------------------------------------------------------


def test_child_env_forwards_only_declared_secrets_that_were_supplied(tmp_path):
    ext = make_ext(tmp_path, secrets=("FAKE_TOKEN", "PATH", "NOT_SUPPLIED"))
    env = child_env(ext.manifest, ext.folder, {"FAKE_TOKEN": "t0k", "PATH": "evil", "UNDECLARED": "x"})
    assert env["FAKE_TOKEN"] == "t0k"
    assert "PATH" not in env and "UNDECLARED" not in env and "NOT_SUPPLIED" not in env
    assert env["PYTHONPATH"] == str(ext.folder / "server") and env["PYTHONNOUSERSITE"] == "1"


def test_launch_specs_run_in_the_extension_folder(tmp_path):
    python_ext, exe_ext = make_ext(tmp_path), make_ext(tmp_path, "exe-ext", executable=True)
    assert launch_for(python_ext) == LaunchSpec(str(PYTHON), ("-m", "fake_server"), python_ext.folder,
                                                child_env(python_ext.manifest, python_ext.folder, {}))
    exe = build_launch(exe_ext, None, {})
    assert exe.command == str(exe_ext.folder / "server" / "fake.exe") and exe.cwd == exe_ext.folder
    with pytest.raises(ValueError, match="interpreter"):
        build_launch(python_ext, None, {})


def test_stderr_tail_is_bounded_in_lines_and_line_length():
    tail = StderrTail(max_lines=3, max_line_chars=5)
    tail.feed(b"one\ntwo\nthree\nfour-is-long\n")
    tail.feed("é".encode()[:1])  # a UTF-8 character split across reads
    tail.feed("é".encode()[1:] + b"x" * 10_000)  # a huge line with no newline yet
    tail.feed(b"")
    assert tail.lines() == ("three", "four-", "éxxxx")


# --- runner: real stdio round-trips ---------------------------------------------------------------------------


def test_runner_starts_lists_calls_and_stops(tmp_path):
    ext = make_ext(tmp_path)

    async def scenario():
        runner = McpRunner(launch_for(ext))
        tools = await runner.start()
        echoed = await runner.call_tool("echo", {"text": "hi"})
        await runner.stop()
        await asyncio.wait_for(runner.wait_exited(), 5)
        return runner, tools, echoed

    runner, tools, echoed = run(scenario())
    assert [tool.name for tool in tools] == ["echo", "env", "sleep", "crash"]
    assert text_of(echoed) == "hi" and not echoed.is_error
    assert runner.exit_error is None and not runner.is_running
    assert "fake server up" in runner.stderr_tail()


def test_the_ai_key_and_undeclared_secrets_never_reach_the_server(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-must-not-leak")
    monkeypatch.setenv("FAKE_TOKEN", "from-the-core-env")
    ext = make_ext(tmp_path)

    async def scenario():
        runner = McpRunner(build_launch(ext, PYTHON, {"FAKE_TOKEN": "declared", "UNDECLARED": "x"}))
        await runner.start()
        try:
            return json.loads(text_of(await runner.call_tool("env", {})))
        finally:
            await runner.stop()

    env = run(scenario())
    assert "OPENAI_API_KEY" not in env["keys"] and "UNDECLARED" not in env["keys"]
    assert env["token"] == "declared"
    assert Path(env["cwd"]).resolve() == ext.folder.resolve()


def test_a_slow_tool_times_out_and_the_server_keeps_running(tmp_path):
    ext = make_ext(tmp_path)

    async def scenario():
        runner = McpRunner(launch_for(ext))
        await runner.start()
        try:
            with pytest.raises(ToolTimeout):
                await runner.call_tool("sleep", {"seconds": 0.5}, timeout_s=0.1)
            return await runner.call_tool("echo", {"text": "still up"})
        finally:
            await runner.stop()

    assert text_of(run(scenario())) == "still up"


@pytest.mark.parametrize("mode", ["garbage", "hang"])
def test_a_bad_or_missing_handshake_is_a_start_error(tmp_path, mode):
    ext = make_ext(tmp_path)

    async def scenario():
        runner = McpRunner(launch_for(ext, FAKE_MODE=mode), start_timeout_s=1)
        with pytest.raises(StartError):
            await runner.start()
        return runner

    started = time.monotonic()
    runner = run(scenario())
    assert time.monotonic() - started < 2.5  # a hung server is killed, not waited for
    assert not runner.is_running


def test_a_crash_ends_the_connection_and_keeps_the_stderr_tail(tmp_path):
    ext = make_ext(tmp_path)

    async def scenario():
        runner = McpRunner(launch_for(ext))
        await runner.start()
        with pytest.raises(ToolCallError):
            await runner.call_tool("crash", {})
        await asyncio.wait_for(runner.wait_exited(), 5)
        return runner

    runner = run(scenario())
    assert runner.exit_error == "the server process exited"
    assert "boom: crashing on purpose" in runner.stderr_tail()


def _sdk_importable_in_isolation() -> bool:
    """Extension children run with PYTHONNOUSERSITE=1. When the SDK sits in the user site-packages (pip --user,
    e.g. a read-only system Python on Windows), the test interpreter's child can't import it. Real extensions use
    their own venv, so this only concerns the test setup (see GOTCHAS)."""
    probe = subprocess.run([sys.executable, "-c", "import mcp.server"], capture_output=True,
                           env={**os.environ, "PYTHONNOUSERSITE": "1"}, timeout=60)
    return probe.returncode == 0


@pytest.mark.skipif(not _sdk_importable_in_isolation(),
                    reason="mcp SDK only in the user site-packages; extension children ignore it (PYTHONNOUSERSITE)")
def test_a_real_mcp_sdk_server_round_trip(tmp_path):
    ext = make_ext(tmp_path, source=SDK_SERVER)

    async def scenario():
        runner = McpRunner(launch_for(ext))
        tools = await runner.start()
        try:
            return tools, await runner.call_tool("add", {"a": 2, "b": 3})
        finally:
            await runner.stop()

    tools, result = run(scenario())
    assert [tool.name for tool in tools] == ["add"] and tools[0].input_schema["required"] == ["a", "b"]
    assert text_of(result) == "5" and result.structured == {"result": 5}


# --- supervisor policy (fake runners, fake clock) -------------------------------------------------------------


class FakeClock:
    def __init__(self, *, block: bool = False) -> None:
        self.t = 0.0
        self.sleeps: list[float] = []
        self.block = block

    def now(self) -> float:
        return self.t

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        if self.block:
            await asyncio.Event().wait()  # a restart that never comes due (until cancelled)
        self.t += seconds


class FakeRunner:
    def __init__(self, launch: LaunchSpec, outcome: str, farm: FakeRunnerFarm) -> None:
        self.ext_id, self.outcome, self.farm = launch.cwd.name, outcome, farm
        self.exit_error: str | None = None
        self.stopped = False
        self._exited = asyncio.Event()

    async def start(self) -> tuple[ToolInfo, ...]:
        self.farm.active += 1
        self.farm.peak = max(self.farm.peak, self.farm.active)
        await asyncio.sleep(0)  # lets parallel starts overlap
        self.farm.active -= 1
        if self.outcome == "fail":
            self._exited.set()
            raise StartError("server did not start (bad handshake)")
        return (ToolInfo("ping", None, "", {}),)

    async def call_tool(self, name: str, arguments: Mapping[str, Any], *, timeout_s: float | None = None) -> ToolResult:
        return ToolResult(({"type": "text", "text": f"{self.ext_id}:{name}"},), None, False)

    def crash(self) -> None:
        self.exit_error = "the server process exited"
        self._exited.set()

    async def wait_exited(self) -> None:
        await self._exited.wait()

    async def stop(self) -> None:
        self.stopped = True
        self._exited.set()

    def stderr_tail(self) -> tuple[str, ...]:
        return (f"{self.ext_id} stderr",)


class FakeRunnerFarm:
    """Runner factory: successive starts of an extension take the next scripted outcome ("ok" by default)."""

    def __init__(self, **outcomes: list[str]) -> None:
        self.outcomes = {ext_id.replace("_", "-"): list(script) for ext_id, script in outcomes.items()}
        self.runners: dict[str, list[FakeRunner]] = {}
        self.active = self.peak = 0

    def __call__(self, launch: LaunchSpec) -> FakeRunner:
        script = self.outcomes.get(launch.cwd.name, [])
        runner = FakeRunner(launch, script.pop(0) if script else "ok", self)
        self.runners.setdefault(runner.ext_id, []).append(runner)
        return runner

    def latest(self, ext_id: str) -> FakeRunner:
        return self.runners[ext_id][-1]


class FakeEnvs:
    def __init__(self, *, broken: Sequence[str] = ()) -> None:
        self.broken = set(broken)

    async def ensure(self, ext: LoadedExtension) -> Path | None:
        if ext.id in self.broken:
            raise EnvError("cannot run uv: not found")
        return PYTHON


def make_supervisor(farm: FakeRunnerFarm, clock: FakeClock | None = None, *, broken: Sequence[str] = (),
                    secrets: Mapping[str, str] | None = None, max_parallel_starts: int = 4) -> Supervisor:
    options = SupervisorOptions(clock=clock or FakeClock(), max_parallel_starts=max_parallel_starts)
    return Supervisor(FakeEnvs(broken=broken), lambda ext: secrets or {"FAKE_MODE": "ok", "FAKE_TOKEN": "t"},
                      farm, options)


async def settle() -> None:
    """Lets watcher and restart tasks run until nothing is left to do."""
    for _ in range(200):
        await asyncio.sleep(0)


def test_backoff_doubles_up_to_the_cap():
    policy = BackoffPolicy()
    assert [policy.delay_s(n) for n in range(1, 8)] == [1, 2, 4, 8, 16, 30, 30]


def test_start_runs_the_extension_and_lists_its_tools_by_id(tmp_path):
    ext, farm = make_ext(tmp_path), FakeRunnerFarm()
    sup = make_supervisor(farm)

    async def scenario():
        status = await sup.start(ext)
        return status, sup.tools(), await sup.call_tool("fake-ext", "ping", {})

    status, tools, result = run(scenario())
    assert status.state is ExtensionState.RUNNING and status.tool_names == ("ping",)
    assert list(tools) == ["fake-ext"] and text_of(result) == "fake-ext:ping"


def test_crashes_restart_with_backoff_then_the_supervisor_gives_up(tmp_path):
    ext, farm, clock = make_ext(tmp_path), FakeRunnerFarm(), FakeClock()
    sup = make_supervisor(farm, clock)

    async def scenario():
        await sup.start(ext)
        for _ in range(6):
            farm.latest("fake-ext").crash()
            await settle()
        return sup.status("fake-ext")

    status = run(scenario())
    assert clock.sleeps == [1, 2, 4, 8, 16]
    assert status.state is ExtensionState.FAILED and status.last_error.startswith("gave up after 6 crashes")
    assert status.stderr_tail == ("fake-ext stderr",) and sup.tools() == {}


def test_crashes_spread_beyond_the_window_never_give_up(tmp_path):
    ext, farm, clock = make_ext(tmp_path), FakeRunnerFarm(), FakeClock()
    sup = make_supervisor(farm, clock)

    async def scenario():
        await sup.start(ext)
        for _ in range(8):
            clock.t += 301
            farm.latest("fake-ext").crash()
            await settle()
        return sup.status("fake-ext")

    assert run(scenario()).state is ExtensionState.RUNNING
    assert clock.sleeps == [1] * 8


def test_a_failed_start_counts_as_a_crash_and_is_retried(tmp_path):
    ext, farm, clock = make_ext(tmp_path), FakeRunnerFarm(fake_ext=["fail", "ok"]), FakeClock()
    sup = make_supervisor(farm, clock)

    async def scenario():
        first = await sup.start(ext)
        await settle()
        return first, sup.status("fake-ext")

    first, later = run(scenario())
    assert first.state is ExtensionState.CRASHED and "bad handshake" in first.last_error
    assert later.state is ExtensionState.RUNNING and clock.sleeps == [1]


def test_an_env_error_fails_at_once_without_restarts(tmp_path):
    ext, farm, clock = make_ext(tmp_path), FakeRunnerFarm(), FakeClock()
    status = run(make_supervisor(farm, clock, broken=["fake-ext"]).start(ext))
    assert status.state is ExtensionState.FAILED and "uv" in status.last_error
    assert clock.sleeps == [] and farm.runners == {}


def test_stop_cancels_a_pending_restart(tmp_path):
    ext, farm = make_ext(tmp_path), FakeRunnerFarm()
    sup = make_supervisor(farm, FakeClock(block=True))

    async def scenario():
        await sup.start(ext)
        farm.latest("fake-ext").crash()
        await settle()
        crashed = sup.status("fake-ext")
        stopped = await sup.stop("fake-ext")
        await settle()
        return crashed, stopped

    crashed, stopped = run(scenario())
    assert crashed.state is ExtensionState.CRASHED and crashed.recent_crashes == 1
    assert stopped.state is ExtensionState.STOPPED and stopped.recent_crashes == 0
    assert len(farm.runners["fake-ext"]) == 1  # the restart never happened


def test_restart_rearms_a_failed_extension(tmp_path):
    ext, farm = make_ext(tmp_path), FakeRunnerFarm(fake_ext=["fail"] * 6)
    sup = make_supervisor(farm)

    async def scenario():
        await sup.start(ext)
        await settle()
        failed = sup.status("fake-ext")
        return failed, await sup.restart("fake-ext")

    failed, restarted = run(scenario())
    assert failed.state is ExtensionState.FAILED
    assert restarted.state is ExtensionState.RUNNING and restarted.recent_crashes == 0


def test_stop_all_stops_every_extension(tmp_path):
    exts = [make_ext(tmp_path, f"ext-{n}") for n in range(3)]
    farm = FakeRunnerFarm()
    sup = make_supervisor(farm)

    async def scenario():
        await sup.start_all(exts)
        await sup.stop_all()
        await settle()

    run(scenario())
    assert all(status.state is ExtensionState.STOPPED for status in sup.statuses().values())
    assert all(runners[-1].stopped for runners in farm.runners.values())
    assert all(len(runners) == 1 for runners in farm.runners.values())  # a stop is never mistaken for a crash


def test_one_broken_or_crashing_extension_never_affects_the_others(tmp_path):
    good, broken, crashy = (make_ext(tmp_path, name) for name in ("good-ext", "broken-ext", "crashy-ext"))
    farm = FakeRunnerFarm()
    sup = make_supervisor(farm, FakeClock(block=True), broken=["broken-ext"])

    async def scenario():
        await sup.start_all([good, broken, crashy])
        farm.latest("crashy-ext").crash()
        await settle()
        return {ext_id: s.state for ext_id, s in sup.statuses().items()}, await sup.call_tool("good-ext", "ping", {})

    states, result = run(scenario())
    assert states == {"good-ext": ExtensionState.RUNNING, "broken-ext": ExtensionState.FAILED,
                      "crashy-ext": ExtensionState.CRASHED}
    assert text_of(result) == "good-ext:ping"


def test_parallel_starts_are_bounded(tmp_path):
    exts = [make_ext(tmp_path, f"ext-{n}") for n in range(6)]
    farm = FakeRunnerFarm()
    run(make_supervisor(farm, max_parallel_starts=2).start_all(exts))
    assert farm.peak == 2


def test_missing_declared_secrets_are_reported_but_do_not_block(tmp_path):
    ext = make_ext(tmp_path)
    status = run(make_supervisor(FakeRunnerFarm(), secrets={"FAKE_TOKEN": "t"}).start(ext))
    assert status.state is ExtensionState.RUNNING and status.missing_secrets == ("FAKE_MODE",)


def test_calls_to_stopped_or_unknown_extensions_are_refused(tmp_path):
    ext = make_ext(tmp_path)
    sup = make_supervisor(FakeRunnerFarm())

    async def scenario():
        await sup.start(ext)
        await sup.stop("fake-ext")
        with pytest.raises(ExtensionNotRunning):
            await sup.call_tool("fake-ext", "ping", {})
        with pytest.raises(UnknownExtension):
            await sup.call_tool("nope", "ping", {})

    run(scenario())


# --- supervisor + real servers --------------------------------------------------------------------------------


def test_a_crashing_real_server_never_affects_its_neighbour(tmp_path):
    crashy, steady = make_ext(tmp_path, "crashy-ext"), make_ext(tmp_path, "steady-ext")
    sup = Supervisor(FakeEnvs(), lambda ext: {"FAKE_MODE": "ok"}, McpRunner, SupervisorOptions(clock=FakeClock(block=True)))

    async def scenario():
        await sup.start_all([crashy, steady])
        with pytest.raises(ToolCallError):
            await sup.call_tool("crashy-ext", "crash", {})
        for _ in range(100):  # the watcher notices the exit within a few event-loop turns
            if sup.status("crashy-ext").state is ExtensionState.CRASHED:
                break
            await asyncio.sleep(0.02)
        echoed = await sup.call_tool("steady-ext", "echo", {"text": "fine"})
        crashed = sup.status("crashy-ext")
        await sup.stop_all()
        return crashed, echoed

    crashed, echoed = run(scenario())
    assert crashed.state is ExtensionState.CRASHED and "boom: crashing on purpose" in crashed.stderr_tail
    assert text_of(echoed) == "fine"
    assert {s.state for s in sup.statuses().values()} == {ExtensionState.STOPPED}
