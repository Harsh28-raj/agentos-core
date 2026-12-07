# SPEC-P1.5: Desktop controls

**Step:** P1.5 · **Status:** adopted · **FINAL_PLAN:** §3, §7 · **Decisions:** D-31

## Goal

Let a desktop user show or hide AgentOS with a global shortcut, keep it running after
closing its window, and control visibility, autostart, and quitting from the system tray.

## Non-goals

The radial overlay is P6.1–P6.2. This step does not add a React settings control; the
shell exposes typed IPC for the existing and future settings UI.

## User flows (end to end)

1. User presses `Ctrl+Shift+Space` anywhere → the main window toggles visible/hidden and
   is focused when shown. If registration fails, the app remains usable and logs the reason.
2. User closes the main window → the close event is prevented and the window hides while
   the sidecar remains running. User chooses **Show AgentOS** in the tray → it is shown and focused.
3. User chooses **Launch at login** in the tray or invokes `set_autostart` → the native
   autostart entry is enabled/disabled and the checkmark reflects the resulting state. OS/plugin errors return a
   friendly IPC error; they never terminate the shell.
4. User chooses **Quit** → the normal app exit runs and P1.3 stops the sidecar.

## CRUD matrix

| Entity | Create | Read | Update | Delete | Who / scope |
|---|---|---|---|---|---|
| OS autostart entry | enable | `is_enabled` | enable/disable | disable | current desktop user |
| Global shortcut registration | initial registration | — | replace shortcut | unregister on replacement | current desktop session |

## Contract

- IPC: `get_autostart() -> bool`; `set_autostart(enabled: bool) -> Result<bool, String>`;
  `set_global_shortcut(shortcut: String) -> Result<String, String>`. Invalid or unavailable shortcuts return a
  user-safe error string.
- Tray: **Show AgentOS**, checked **Launch at login**, disabled **Backend: starting**, separator, **Quit**.
  The backend item is updated from `backend://status` events.
- Initial global shortcut: `Ctrl+Shift+Space`. It toggles the `main` window. **Since P6.1 it opens the radial menu at
  the pointer** (SPEC-P6.1); the main window is reached from the menu's centre or the tray.

## Data model

No app database or config file. The platform autostart plugin owns the native per-user
entry; shortcut registration is process-local. No migration.

## Design

- `shortcut.rs` owns registration and replacement, delegating visibility to an injected window helper.
- `tray.rs` builds the menu and handles its IDs. It delegates visibility and autostart actions to small helpers.
- `lib.rs` wires plugins, setup, window-close interception, and commands only.
- Uses Tauri plugins `tauri-plugin-global-shortcut` 2.4.1 and `tauri-plugin-autostart` 2.7.0 (MIT OR Apache-2.0).
  Tray design adapts OpenJarvis `frontend/src-tauri/src/lib.rs:3398–3458` (Apache-2.0); no source is copied.

## Concurrency, caching, performance

Tray and shortcut callbacks do only window/plugin calls. No blocking work, cache, or background task;
the platform handles registration and autostart persistence. Startup must not fail if a shortcut is unavailable.

## Security and privacy

All actions apply only to the current desktop user's shell. The shortcut and tray expose no secret,
backend token, or privileged action; quitting preserves P1.3's supervised sidecar shutdown.

## Tests

- Pure menu-ID and shortcut parsing tests cover all menu actions and accepted/rejected shortcuts.
- Visibility helper tests cover show/focus and hide choices through a fake window interface.
- Command tests cover typed return shapes; plugin/OS registration is covered by Tauri integration at manual smoke time.

## Acceptance criteria

- [x] `Ctrl+Shift+Space` toggles the main window without crashing if registration is unavailable.
- [x] Closing the main window hides it; tray Show restores and focuses it.
- [x] Tray has Show, backend status, Launch at login, and Quit.
- [x] Autostart is queryable and toggleable through tray and typed IPC.
- [x] Rust unit tests, clippy, cargo tests, and desktop checks are green.
