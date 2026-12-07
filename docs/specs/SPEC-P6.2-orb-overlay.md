# SPEC-P6.2: Minimized orb + quick-chat overlay

**Step:** P6.2 · **Status:** done (by-hand check: owner) · **FINAL_PLAN:** §1, §3 ("overlay, minimized orb") · **Needs:** P6.1
(radial window code), P1.10 (the CSS core), P1.7 (chat), P5.3 (notifications) · **Decision:** D-54

## Goal
While the main window is hidden or minimized, a small orb floats over other apps. Clicking it opens a compact chat
right there; double-clicking brings back the full app. The assistant stays one click away without the full window.

## Non-goals
Voice; a second, independent chat engine (it is the same agent and the same threads); the three.js core in the orb
(CSS only); remembering the orb position across restarts; macOS / Linux polish.

## User flows
1. Close or minimize the main window → the orb appears (bottom-right of the primary screen the first time, then where
   it was last dragged). Showing the main window again hides the orb.
2. Drag the orb to move it. A badge shows the number of unread notifications.
3. Click the orb → it grows into the quick chat (400 × 560), kept inside the screen. The quick chat has a composer,
   streamed answers and approval cards. "Open app" shows the main window; "Collapse" (or Esc) shrinks back to the orb.
4. Double-click the orb → the main window.
5. Settings → "Floating orb" turns the orb off or on. The setting is per device (localStorage) and is sent to the
   shell when the main window starts.

## Contract
- `src-tauri/src/geometry.rs` (pure): `Area`, `centered_at` (moved from `overlay.rs`), `keep_inside(x, y, w, h,
  area)` and `corner(area, side, margin)`.
- `src-tauri/src/orb.rs`:
  - Window label `orb`; 88 × 88 logical when collapsed, 400 × 560 expanded; transparent, no decorations, always on
    top, not in the taskbar, not resizable, no shadow. Built the first time it is needed.
  - `on_main_hidden(app)`: shows the orb if enabled. `on_main_shown(app)`: hides it.
  - `expand(app, bool)` resizes around the orb's position and keeps the result inside the monitor's work area.
  - `OrbState { enabled: AtomicBool }`, default on.
- Hooks:
  - `shortcut::hide_main_window` and `show_main_window` call `on_main_hidden` / `on_main_shown`.
  - Main window `Resized` while minimized → `on_main_hidden`.
- Commands:
  - `orb_expand(expanded: bool)`.
  - `orb_open_main()`: shows the main window, which hides the orb.
  - `set_orb_enabled(enabled: bool)`: turning it off hides the orb.
- Capability `capabilities/orb.json` for the `orb` window: `core:default` + `core:window:allow-start-dragging`.
- Desktop:
  - `lib/tauri.ts`: `windowView()` (replaces `isRadialWindow`), `expandOrb`, `openMainFromOrb`, `setOrbEnabled`,
    `onOrbCollapsed`. The shell emits `orb://collapsed` when it shrinks the window back, for example after it was
    hidden while expanded.
  - `features/orb/orbSetting.ts`: `isOrbEnabled` / `saveOrbEnabled` (localStorage, default on).
  - `features/orb/OrbRoot.tsx`: the `orb` window, collapsed ⇄ expanded.
  - `features/orb/OrbButton.tsx`: the CSS core plus a badge; click, double-click, and dragging from its edge.
  - `features/orb/QuickChat.tsx`: `useChatSession` on a fresh thread per app session; "New chat" starts another one.
    It shares `features/chat/ChatTranscript` (messages, approval card, typing) with the Chat panel.
  - `lib/useShellEvent.ts`: subscribe to a shell event for a component's lifetime (used by the App and the orb).
  - `features/orb/OrbSection.tsx`: the Settings toggle.
  - `main.tsx` picks `OrbRoot` for the `orb` window. The main window applies the stored setting on start.

## Data model
None in the backend. Threads started in the quick chat are normal threads (they show in Chat's history).

## Edge cases
- The orb is turned off → closing / minimizing shows nothing new; the tray still works.
- Expanding near a screen edge → the panel opens toward the inside of the screen.
- The backend is not ready → the quick chat says so (the same status card as Chat).
- An approval is pending in the quick chat → the same approval card; nothing runs without it.
- Click versus double-click: a click is handled after a short delay (250 ms), unless a second click comes.
- Drag versus click: dragging starts from the orb's ring (`data-tauri-drag-region`), so dragging never expands it.

## Performance
One extra WebView, created on the first hide (not at start-up). It uses the CSS core only, with no WebGL. Unread
notifications are polled every 60 s, as in the main window. Collapsed, the orb shows no chat.

## Security and privacy
- **Capability:** the `orb` window may only use core functions and start a window drag: no dialogs, shortcut,
  autostart or updater.
- **Approvals:** the quick chat uses the same API client and the same approval flow.
- **Content:** no extension code runs in the orb.
- **Storage:** nothing is stored beyond the on/off setting.

## Tests
- Rust: `keep_inside` (inside, each edge, bigger than the area), `corner`; the existing `centered_at` tests move
  with it.
- Desktop:
  - Orb setting: default on, saved, read back.
  - `OrbButton`: a click expands, a double-click opens main and does not expand, the badge shows the unread count
    and is hidden at 0.
  - `QuickChat`: sends through the chat service, shows the approval card, "Open app" and "Collapse".
  - `OrbSection`: the toggle saves the setting and tells the shell.

## Acceptance criteria
- [x] With the main window hidden or minimized, the orb floats on top; showing the main window hides it.
- [x] Click expands into a working quick chat (streaming, approvals); collapse and "Open app" work.
- [x] Double-click opens the main window; the badge counts unread notifications.
- [x] Settings can turn the orb off; the `orb` window has only core functions plus dragging.
- [ ] Owner by-hand check: close the app window, drag the orb, ask something, approve something, double-click.

## Results
- Rust: `geometry.rs` 7 tests (moved `centered_at` tests + `keep_inside`, `corner`, `expanded_origin`), `orb.rs` 2
  (scale, state); `cargo test` 33 passed, clippy clean; `tauri_build` accepts `capabilities/orb.json`.
- Desktop: orb 8 tests (setting, Settings toggle, click / double-click / badge, quick chat send + approve, header
  buttons + Esc + new chat); `desktop check` 110 green; chat-ui 11; frontend 8; api-client 16.
- Found while building: in `chat-ui`'s `useChatSession`, a message sent before a new thread's (empty) history
  arrived was wiped when the history landed. The Chat panel had the same race. Fixed: a history load that ends after
  a send started is ignored. Test added.
- Not run on the owner's machine. Owner by-hand check:
  - Close the app window and see the orb bottom-right; drag it; minimize/restore the app.
  - Click → quick chat; ask something that needs approval and approve it; Esc; double-click → app.
  - Settings → Floating orb off → close the app → no orb.
  - Check the orb doesn't take focus from the app you switched to. If it does, `focused(false)` isn't enough on
    Windows and `show` needs a no-activate variant.
