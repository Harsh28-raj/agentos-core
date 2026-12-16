# SPEC-P2.2: MCP runner + extension process supervisor

**Step:** P2.2 · **Status:** done · **FINAL_PLAN:** §5 (extension system), §3 rule 6 · **Decisions:** D-33

## Goal
The core can turn a `LoadedExtension` (P2.1) into a running MCP server in its own process and its own `uv`
environment, list its tools, call them with a timeout, and keep every extension alive (or give up on it) without
one extension ever affecting another or the core.

## Non-goals
- Approvals (`interrupt()`), OTP redaction, cost per extension → P2.3 gateway. The supervisor never decides them.
- Where secrets come from (per-extension keychain entries) and permission enforcement → P3.1. Here the caller passes
  secret values in; the runner forwards only the names the manifest declares.
- Wiring into `app/main.py` lifespan, HTTP endpoints, the Extensions page → P2.3 / P2.6.
- Bundling `uv.exe` and choosing the built-in folder inside the PyInstaller bundle → P1.9 / P2.4. Decision recorded
  here: built-ins live in `<repo>/extensions/` in a checkout and `<bundle>/extensions/` when frozen; because the
  bundle is read-only, their environments go under a writable `venvs_root` (`<data_dir>/envs/<id>`) injected by the
  wiring. User extensions keep `<extension dir>/.venv` (deleted with the folder on uninstall).
- MCP over HTTP, resources, prompts, sampling (the core does not offer sampling yet).

## User flows (end to end)
1. Core start (P2.3 wiring) → `discover()` → `supervisor.start_all(result.extensions)` → per extension, bounded
   (4 at a time): `EnvManager.ensure` (skipped for executables; no-op when `requirements.txt` is unchanged) →
   spawn `python -m <module>` (or the executable) over stdio → `initialize` → `tools/list` → state `running`,
   `supervisor.tools()` lists its tools.
2. Tool call (P2.3 gateway, after its approval) → `supervisor.call_tool(id, name, args, timeout_s=)` →
   `ToolResult(content, structured, is_error)`.
3. Shutdown → `supervisor.stop_all()` → every server's stdin closed, 2 s grace, then the whole process tree is killed
   (Windows Job Object / POSIX process group, done by the MCP SDK).

Failure paths, each isolated to the one extension:

| Failure | Detected by | Result |
|---|---|---|
| Crash (process exits) | end of its stdout stream | `crashed` → restart after back-off (1, 2, 4, 8, 16 s); a 6th crash within 5 min → `failed` |
| Hang during start / bad handshake (garbage, wrong protocol, exits early) / spawn error | start timeout (20 s) / SDK error / `OSError` | start error counts as a crash (back-off, then `failed`); a hung handshake is cancelled at once, not stopped gracefully |
| Hang during a tool call | per-call timeout (60 s default) | `ToolTimeout`; the server keeps running |
| `uv` missing, `uv` fails or overruns 600 s | `EnvError` | `failed` at once (restarting cannot fix it); `last_error` says why |
| Declared secret not supplied | start | starts without it; status lists `missing_secrets` (secrets may be optional) |
| Call to an extension that is not running | `call_tool` | `ExtensionNotRunning` |

## Lifecycle state machine

```
             start()                 handshake ok
 stopped ─────────────▶ starting ───────────────────▶ running
    ▲                    │   │                          │
    │ stop()             │   │ env error                │ process exits / start error
    │ (from any state)   │   ▼                          ▼
    └──────────────────  │  failed ◀── give up ─── crashed ──(back-off 1,2,4,8,16 s)──▶ starting
                         └──────── start error ──────────▲
 restart() = stop() + start() and clears the crash history (also the way out of `failed`).
```

## CRUD-style matrix (operations × state)

| Operation | stopped | starting | running | crashed (back-off) | failed |
|---|---|---|---|---|---|
| `start(ext)` | → starting | waits for the running start (same lock) | no-op | no-op (restart pending) | no-op (use `restart`) |
| `stop(id)` | no-op | waits, then stops | → stopped | cancels the pending restart → stopped | → stopped |
| `restart(id)` | → starting | stop + start | stop + start | stop + start | stop + start |
| `status(id)` / `statuses()` | snapshot | snapshot | snapshot | snapshot (last stderr kept) | snapshot |
| `tools()` | — | — | listed | — | — |
| `call_tool` | `ExtensionNotRunning` | `ExtensionNotRunning` | call | `ExtensionNotRunning` | `ExtensionNotRunning` |

## Contract (`app/extensions/`)
- `envs.py`: `EnvManager(uv="uv", *, venvs_root=None, run=run_command, install_timeout_s=600)`,
  `await ensure(ext) -> Path | None` (venv python, `None` for executables), `venv_dir(ext)`, `EnvError`,
  `requirements_hash(path)`, `run_command(argv, *, cwd, timeout_s) -> CommandResult(returncode, output_tail)`.
  Commands: `uv venv <venv> --clear --quiet`, then `uv pip install --python <venv python> -r <requirements> --quiet`;
  marker `<venv>/.requirements.sha256` written last (a half-done install re-runs next time).
- `runner.py`: `LaunchSpec(command, args, cwd, env)`, `build_launch(ext, python, secrets) -> LaunchSpec`,
  `child_env(manifest, folder, secrets) -> dict`, `McpRunner(launch, *, start_timeout_s=20, call_timeout_s=60)`
  with `await start() -> tuple[ToolInfo, ...]`, `await call_tool(name, arguments, *, timeout_s=None) -> ToolResult`,
  `await wait_exited()`, `await stop()`, `stderr_tail() -> tuple[str, ...]`. Value types `ToolInfo(name, title,
  description, input_schema)`, `ToolResult(content, structured, is_error)` (SDK types never leak). Errors:
  `RunnerError` ⊃ `StartError`, `ToolCallError` ⊃ `ToolTimeout`, `NotRunning`.
- `supervisor.py`: `Supervisor(envs, secrets, runner_factory=McpRunner, options=SupervisorOptions())` with
  `SupervisorOptions(policy=BackoffPolicy(), max_parallel_starts=4, clock=SystemClock())` (`Clock` protocol:
  `now()`, `async sleep(s)`); `start`, `start_all`, `stop`, `stop_all`,
  `restart`, `status`, `statuses`, `tools() -> dict[id, tuple[ToolInfo, ...]]`, `call_tool`; `ExtensionState`
  (`stopped|starting|running|crashed|failed`), `ExtensionStatus(id, state, last_error, stderr_tail, tool_names,
  recent_crashes, missing_secrets)`, `BackoffPolicy(base_s=1, factor=2, max_s=30, max_restarts=5, window_s=300)`,
  `ExtensionNotRunning`, `UnknownExtension`. `secrets` is a callable `ext -> Mapping[name, value]` supplied by the caller.

## Data model
No tables. Files: `<venv>/.requirements.sha256` (hex sha256 of `requirements.txt` bytes + format tag). All other
state is in memory, per process.

## Design
- `envs.py` (environments), `runner.py` (one stdio MCP connection), `supervisor.py` (policy over many runners):
  three single-purpose modules. The supervisor depends on two small Protocols (`EnvProvider`, `Runner`), so tests
  inject fakes and P2.3 can wrap it.
- Reuse: the official MCP Python SDK (`mcp==2.3.0`, MIT) for the client, stdio transport, Job Object / process
  group tree kill and graceful shutdown. OpenJarvis `src/openjarvis/mcp/` (Apache-2.0, 2e3203b) is a hand-written
  synchronous JSON-RPC client with threads; not ported (the SDK covers it, async and maintained).
- The SDK spawns inside an async context manager that must be entered and left in one task, so each runner owns one
  background task that holds the connection open until `stop()` or end-of-stream. A relay on the read stream turns
  end-of-stream into the crash signal (the SDK exposes no process handle).
- `mcp` is imported lazily inside `envs`/`runner` functions: `import mcp` costs ~1.5 s and tens of MB (pydantic
  models for every protocol version), paid only once an extension starts.
- The venv python path comes from `sysconfig` (`venv` scheme + `EXE`), not an OS branch.

## Concurrency, caching, performance
asyncio throughout; `Semaphore(4)` around env + spawn; one `asyncio.Lock` per extension serialises
start/stop/restart; one lock per venv folder in `EnvManager`. Stderr is drained by one daemon thread per process
into a rolling tail (200 lines × 1,000 chars max), so a chatty or stuck reader can never block the child or grow
memory. Budgets: start of a Python extension with an unchanged env < 5 s warm (SDK import ~1.5 s in the child);
idle RAM ≈ one Python interpreter + its imports per extension (~40-60 MB with the SDK), core side < 1 MB per
extension; unchanged `requirements.txt` → zero `uv` calls (hash check only).

## Security and privacy
- **The AI key never reaches an extension** (FINAL_PLAN §5): the child gets the SDK's minimal allow-list
  (`PATH`, `SYSTEMROOT`, `TEMP`, user profile dirs…), `PYTHONPATH=<server root>`, `PYTHONIOENCODING=utf-8`,
  `PYTHONNOUSERSITE=1` (not for core-runtime built-ins, which use the core's packages, user site included) and only the secrets whose names the manifest declares; names that collide with those base
  variables are dropped. `uv` runs with the same minimal env plus proxy/certificate variables (package builds run
  third-party code).
- cwd = the extension folder. Error texts and logs never include secret values or tool arguments.
- A separate process is not a sandbox (FINAL_PLAN §5); only first-party extensions install.

## Tests (`tests/test_extension_runner.py`)
Env: first ensure creates + installs + writes marker; unchanged → no `uv` call; changed → `--clear` reinstall; failed
install → `EnvError`, no marker, retried next time; `uv` missing → `EnvError`; executable → `None`; concurrent
ensure installs once; `venvs_root`; real `uv` (skip if missing). Runner (stdlib fake MCP server in `tmp_path`, real
stdio): start + list + call; env has no AI key and no undeclared secret, declared secret present, cwd = folder;
tool timeout keeps the server up; bad handshake and handshake hang → `StartError`; crash → `wait_exited` + stderr
tail; stderr tail bounded; `child_env` filtering; one real SDK server round-trip (~3.5 s, the only test over 2 s: the child imports
the SDK). Supervisor (fake runners, fake
clock): start → running/tools; crash → back-off schedule; give up on the 6th crash in the window; crash after the window
resets; env error → failed without restart; stop cancels a pending restart; restart re-arms `failed`; stop_all;
one failing start never affects others; parallel starts bounded; missing secrets reported; `ExtensionNotRunning`.
Integration: two real fake servers, one crashes, the other still answers; stop_all. Back-off schedule (pure).

## Acceptance criteria
- [x] Python extensions run in their own `uv` env, rebuilt only when `requirements.txt` changes; executables skip it
- [x] Start / list tools / call with timeout / stop over real stdio
- [x] Child env = allow-list + declared secrets only; AI key never present; cwd = extension folder
- [x] Stderr kept as a bounded tail and shown in status
- [x] Crash → restart with back-off → give up on the 6th crash within 5 min; one extension never affects another
- [x] Graceful stop then process-tree kill; `stop_all` for shutdown
- [x] Supervisor returns tool lists keyed by extension id and makes no approval or redaction decisions
