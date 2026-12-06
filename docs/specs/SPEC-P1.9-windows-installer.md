# SPEC-P1.9: Windows installer

**Step:** P1.9 · **Status:** done · **FINAL_PLAN:** §4, §7 · **Architecture:** SPEC-000, SPEC-P1.4

## Goal
Build an NSIS installer containing the desktop shell and frozen backend locally.

## Non-goals
Code signing, automatic updates, and data wiping are release work in phase 7.

## User flows
1. Download and run the installer; launch AgentOS and wait for the bundled backend to become ready.
2. Close the window to the tray, restore it, and quit; the backend stops with the shell.
3. Reinstall or uninstall without losing user data. Errors in building or finding the bundle fail the local build.

## CRUD and contract
NSIS installs and removes program files for the current user; existing user data and keychain entries are retained.
The build uses the one-directory sidecar and `tauri.sidecar.conf.json` to create the NSIS executable.
Desktop uploads default to the user data directory; explicit environment or config settings still take precedence.

## Data model and security
No migration. SQLite, uploads and secrets remain in the existing user data directory and OS keychain, not the installer.
The existing loopback, token and Host checks remain unchanged. CI artifacts contain no credentials.

## Design and performance
Reuse P1.4's PyInstaller build and smoke test; bundle its output with Tauri. Correct the Python package data mapping for
pricing. Record the installer size and installed startup measurements when a real installation is tested.

## Tests
- Desktop upload defaults and explicit override using a temporary platform and fake keychain.
- Verify wheel contains pricing data; existing sidecar smoke test validates handshake, health and shutdown.
- Build the installer and verify its contents and installed launch, tray and shutdown on Windows.

## Local results
- 2026-12-06 rebuild (with P2.3, P4.2): sidecar 142.1 MB / 968 files, smoke test `/health` 13.6 s cold on a loaded
  machine, 177 MB idle (budget 200), exit 0.71 s; NSIS installer 65.53 MiB; silent install launches the shell with
  its window and the bundled backend. The tray icon now has a tooltip (product name) for hover, screen readers and UI
  automation. Installed app (2026-12-06): `/health` answers, window opens, close keeps it in the tray with the
  backend running, tray menu shows "Backend: ready". Quit from the tray menu: see part 2 below.
- 2026-12-06 part 2: the first hand click on tray → Quit **hung** the installed app (both processes alive, 0 % CPU):
  `RunEvent::Exit` blocks the main thread on `supervisor.stop()`, whose `Stopped` status reached the tray's
  `MenuItem::set_text`, which waits for the main thread from a background thread. Fix: `tray::update_backend_status`
  queues the label change with `run_on_main_thread` (GOTCHAS). Killing the hung shell took `agentosd` down in 1.4 s
  (Job Object safety net). Rebuilt installer 65.53 MiB (8 min, `-j 2`, loaded machine); reinstalled over the test
  copy, `/health` 200 after 39.6 s (first start after install, CPU 76-88 %); tray → Quit by hand: `desktop.exe` and
  `agentosd.exe` both gone within 2.7 s. `uninstall.exe /S` removed the program files; `~\.agentos` unchanged
  (6 files, 3 MB, `config.toml` + `data`).
- NSIS installer: 62.96 MiB. Silent installation into an isolated test folder succeeded; its bundled sidecar
  passed handshake, health and shutdown checks (10.17 s startup, 167 MiB idle, 0.70 s shutdown).
- The test installation was uninstalled without the data-deletion option; the generated installer remains available.
- The Windows app-control helper could not connect (earlier run); tray and Quit were verified by hand in part 2.
- No GitHub Actions job was added or run, per the owner's request to conserve CI allowance.
- NSIS 3.13's zlib/libpng and LZMA/CPL-1.0 component licenses are outside the explicit allow-list and need owner
  review before shipping; the upstream LZMA linking exception is documented in REFERENCES.md.

## Acceptance criteria
- [x] Uploads default to a writable user data folder and configured overrides still work.
- [x] The built Python wheel contains `app/usage/pricing.json`.
- [x] A local Windows build produces an NSIS installer containing the sidecar.
- [x] Installed app starts its backend and its tray and quit flow work; record size and startup timing.
