# SPEC-P1.3: Sidecar lifecycle (shell starts, watches and stops the backend)

**Step:** P1.3 · **Status:** done · **FINAL_PLAN:** §3, §4 "Lifecycle" · **Decisions:** D-1, D-5, D-36, D-39 · **Arch:** SPEC-000

## Goal
Opening the desktop app starts the local backend automatically; the UI knows when it is ready and how to reach it;
a crash restarts it; closing the app (or the app crashing) never leaves a backend process behind.

## Non-goals
Freezing the backend into `agentosd.exe` (P1.4: until then the shell runs `agentos` from PATH, i.e.
`pip install -e backend`). Tray/hotkey (P1.5). API calls from the UI (P1.2/P1.7).

## Reuse (OpenJarvis `frontend/src-tauri/src/lib.rs`, commit 2e3203b, Apache-2.0)
`spawn_owned_child` (`kill_on_drop(true)`), the rolling stderr tail drainer (last 16 KB), the health wait that also
watches `try_wait()` for an early exit, `stop_all` (abort the boot task before killing). Their manager kills only the
direct child; we add a Windows Job Object and an exit-with-parent pipe for the whole tree.

## User flows
1. App opens → status `starting` → backend healthy → `ready {baseUrl, token}` (UI shows "Connected").
2. Backend fails to start (no `agentos` on PATH, port taken, crash on import) → retries with back-off
   (1 s, 2 s, 4 s … 30 s); 5 failures within 2 minutes → `failed {reason, stderrTail}`; UI shows the reason and a
   **Retry** button (`restart_backend`).
3. Backend dies while running → `restarting {attempt}` → same back-off → `ready` again (new port and token reuse).
4. User quits / closes the app → backend stopped; if the shell is killed, Windows kills the job's processes and the
   backend also exits when its stdin closes (all OSes).

## Contract
**Backend (`agentos serve`)**
- `GET /health` → `200 {"status": "ok"}`. No auth, no data. The desktop Host check still applies.
- `--handshake` (desktop mode only, else exit 2): before serving, prints exactly one line to stdout:
  `{"event": "handshake", "port": <int>, "token": "<local token>"}`. Stdout is a private pipe to the shell; the
  token is the same one `agentos token` prints.
- `--exit-with-parent`: a daemon thread reads stdin; at EOF (parent gone) it asks uvicorn to shut down gracefully
  and hard-exits after 5 s. Not combinable with `--reload`.

**Shell (Tauri)**
- Command `backend_status() -> BackendStatus`; command `restart_backend()`; event `backend://status` with the same
  payload on every change.
- `BackendStatus = {state: "starting"|"ready"|"restarting"|"failed"|"stopped", baseUrl?, token?, attempt?,
  reason?, stderrTail?}`; `baseUrl`/`token` only when `ready`.
- Sidecar command resolution: env `AGENTOS_SIDECAR` (path to an executable, dev override) → bundled `agentosd` next
  to the shell executable (P1.4) → `agentos` on PATH. Args: `serve --port <free port> --handshake
  --exit-with-parent`; env `AGENTOS_MODE=desktop`. Names come from `src-tauri/src/brand.rs` (rename touchpoint, D-31).
  Debug builds with no override and no bundled sidecar run `python -m app.cli` from the repo's `backend/`.

## Design (Rust, one concern per module, `lib.rs` wires)
| Module | Responsibility |
|---|---|
| `brand.rs` | `ENV_PREFIX`, `CLI_NAME`, `SIDECAR_NAME` |
| `sidecar/command.rs` | resolve the executable, build args/env, hide the console window on Windows |
| `sidecar/net.rs` | `free_port()`, `health_ok(port)` (raw HTTP/1.1 GET over `TcpStream`, no HTTP client crate) |
| `sidecar/handshake.rs` | parse and validate the handshake line |
| `sidecar/job.rs` | Windows Job Object with `KILL_ON_JOB_CLOSE` (no-op elsewhere) |
| `sidecar/stderr.rs` | rolling 16 KB stderr tail (ported) |
| `sidecar/mod.rs` | `Supervisor`: state machine, boot loop with back-off, crash watch, `stop()`, status events |
| `commands.rs` | `backend_status`, `restart_backend` (+ `app_info`) |

**UI:** `src/lib/tauri.ts` gains `getBackendStatus`, `restartBackend`, `onBackendStatus`; `useBackendStatus()`
hook (initial fetch + event subscription); the home panel shows the state (icon + text, never colour alone), the
failure reason, stderr tail (collapsible) and Retry.

## Concurrency
One supervisor task (Tauri async runtime) owns the child; state behind a `Mutex`, cloned for commands. Health polls
every 250 ms (startup budget 60 s: first start runs migrations and imports). Port race (port taken between pick and
bind) shows up as an early exit → next attempt picks a new port.

## Security
The token never touches disk or logs on the shell side; only the UI receives it (in memory). Backend binds
`127.0.0.1` only. CSP already limits the webview to `http://127.0.0.1:*`. No change to the auth model: the token is
the existing keychain token.

## Tests
- Python: `/health` 200 without auth; `--handshake` prints one valid line and refuses outside desktop mode;
  exit-with-parent triggers shutdown on EOF; `--exit-with-parent` + `--reload` rejected.
- Rust: handshake parsing (valid, garbage, missing token, wrong event); back-off schedule and give-up window;
  `health_ok` against a local test listener (200, 503, closed port); command resolution order; stderr tail cap.
- Manual (Windows): `pnpm --filter desktop tauri dev` → Connected; kill the backend in Task Manager → restarts;
  close the app → no `python`/`agentos` processes left.

## Acceptance criteria
- [x] All flows above work on Windows; checks green (clippy, cargo test 14/14, desktop lint/TS 7/related tests, changed
      backend tests 18/18).
- [x] No orphan backend process after normal quit or after killing the shell (verified: `taskkill /F` on the shell →
      backend gone within 1 s; stdin close → backend exits cleanly in 2.1 s).
