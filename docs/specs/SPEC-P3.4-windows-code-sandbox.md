# SPEC-P3.4: Windows code sandbox, coder agent back on desktop

**Step:** P3.4 · **Status:** done · **FINAL_PLAN:** §6.6 "Code Sandbox" · **Decisions:** D-50 · **Replaces:** the
"not a sandbox" note for Windows desktop in SECURITY.md

## Goal
On the Windows desktop app, approved code from the coder agent runs in a real sandbox: a separate low-privilege
process with no network, no access to the user's files outside its own scratch folder, bounded memory and processes,
and a wall-clock timeout. With it, the code interpreter is on by default in desktop mode on Windows.

## Non-goals
- macOS / Linux sandboxes (the interpreter stays off on desktop there; `Unsupported`).
- Third-party packages in the sandbox beyond what the interpreter ships (frozen bundle: what `agentosd` contains;
  checkout: the base interpreter's standard library, `-I` so no user site).
- Server mode: unchanged (`ENABLE_CODE_INTERPRETER`, POSIX rlimits, approval), still documented as not a sandbox.

## Design (D-50)
**AppContainer + Job Object + timeout** (`app/platform/win_sandbox.py`, ctypes only):
- **AppContainer** profile `<brand.NAME>.code-sandbox` (created once, `DeriveAppContainerSidFromAppContainerName` after).
  No capabilities ⇒ no network at all, loopback included (a loopback connect fails as a timeout, not 10013), low integrity, and no access to
  any file or registry key that does not grant the container. Prototype on this machine: the user's files can't be read
  or written, the scratch folder can.
- **Filesystem:** the scratch folder (a fresh temp dir per run) grants the container SID full control. The interpreter
  folder must be readable: it grants `ALL APPLICATION PACKAGES` (S-1-15-2-1) read+execute, inheritable — the same ACE
  `C:\Program Files` and `C:\Windows` already carry. Granted once per folder (checked first; ~1 s for the 966-file
  bundle). A checkout never grants the developer's Python install (87k files, ~4 min, and it would change the
  user's install): `ai/tools/sandbox_runtime.py` makes a stdlib-only copy under `<data dir>/sandbox-runtime/pythonX.Y`
  once and grants only that.
- **Disk:** the run's folder is polled with `os.stat` (scandir sizes are stale for files being written); over the cap
  (10 MB, the server's file-size limit) the job is terminated and the tool says so.
- **Job Object** assigned while the process is suspended: kill on job close, 512 MiB per process, 4 active processes,
  below-normal priority, UI restrictions (no clipboard, desktop switch, global atoms, system parameters, exit
  Windows). Timeout → `TerminateJobObject` (the whole tree).
- **Handles:** stdout / stderr are files in the scratch folder, opened by the core and passed with
  `PROC_THREAD_ATTRIBUTE_HANDLE_LIST`, so the child inherits exactly those two handles and nothing else of the core.
- **Environment:** built from scratch: `SYSTEMROOT`, `TEMP`/`TMP` = scratch, `PYTHONIOENCODING`, `PYTHONDONTWRITEBYTECODE`
  and the profile path variables Windows remaps for AppContainers (`USERPROFILE`, `LOCALAPPDATA`, `APPDATA`,
  `HOMEDRIVE`, `HOMEPATH`, `USERNAME`; without them `CreateProcess` fails with error 203). No keys, no tokens.
- **Interpreter:** checkout: the stdlib-only copy of the base interpreter, `-I -S -B script`; frozen: `agentosd code-run
  <script>` (runs the script with `runpy`, nothing else).

**Contract.** `Platform.run_sandboxed(SandboxRun) -> SandboxResult | Unsupported` (base: `Unsupported`; Windows: the
above). `SandboxRun(argv, workdir, stdout, stderr, timeout_s, readable_dirs, memory_limit_bytes)`;
`SandboxResult(returncode, timed_out)`; `SandboxError` (setup failed: user-safe text).
`code_interpreter.run_python`: in desktop mode it runs only through `run_sandboxed`; `Unsupported` → "the code
sandbox is not available on this OS" (never unsandboxed on desktop). Approval with the exact code is unchanged.

**Config.** `ENABLE_CODE_INTERPRETER` default: `true` in desktop mode on Windows, `false` elsewhere (explicit values
win; on desktop the sandbox is still required).

## Security
The interrupt with the exact code stays the first control; the sandbox is the second. Not contained: CPU use within the
timeout, reading files that grant `ALL APPLICATION PACKAGES` or `Everyone`-style access (system folders, the interpreter
itself). The core's own environment, handles, keychain and the user's profile are out of reach.

## Tests (`tests/test_code_sandbox.py`, Windows-only parts skip elsewhere)
Hello world output; a script cannot read or write a file in the user's temp area outside its folder; cannot connect to
a socket the test listens on (127.0.0.1) nor create one to the internet; secrets in the core's env are absent; timeout
kills a busy loop and its child process; memory beyond the cap fails; only the two handles are inherited (a handle the
core marked inheritable is not visible); `Unsupported` on other platforms → desktop refuses to run; server path
unchanged (existing `test_units` / `test_fixes` interpreter tests).

## Acceptance criteria
- [x] Desktop Windows: approved code runs, prints, and can write only its scratch folder.
- [x] No network (loopback included), no access to the user's files, no core secrets or handles.
- [x] Timeout and memory limits stop the code and everything it started.
- [x] Desktop without a sandbox never runs code; the coder agent says why.

## Results
`tests/test_code_sandbox.py`: 10 tests (8 Windows-only) green on Windows 11 with Python 3.11, together with the
interpreter tests in `test_units` / `test_fixes` (131 passed, 3 skipped). The first checkout run copies the
standard library once; later runs reuse it. Not done here: `agentos wipe` does not delete the AppContainer
profile yet (`DeleteAppContainerProfile`), a small follow-up.
