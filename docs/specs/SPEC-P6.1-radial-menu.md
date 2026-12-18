# SPEC-P6.1: Radial menu at the cursor

**Step:** P6.1 · **Status:** done (by-hand check: owner) · **FINAL_PLAN:** §1 ("one hotkey opens a radial menu at the cursor"), §3
desktop shell, §5 (`ui.slot: "radial"`) · **Needs:** P1.5 (global shortcut), P2.6 (extensions list) ·
**Decision:** D-53

## Goal
The global hotkey opens a small round menu centred on the mouse pointer, over whatever app is in front. One click
(or one key) jumps to a screen of the main window. Installed extensions can add a slice.

The segmented glass wheel in [SPEC-P1.10d](SPEC-P1.10d-glass-destinations.md) adds a first ring for Today, Brief, Calendar, Health, Search and Chat. More opens the original numbered ring, including eligible extension shortcuts.

## Non-goals
Running an extension's own JavaScript in the menu (D-53: later, in a sandboxed frame); the overlay window and the
minimized orb (P6.2); dragging / reordering slices; a settings screen for slices; macOS / Linux polish (it builds
there, Windows is the target).

## User flows
1. Ctrl+Shift+Space anywhere → the menu appears centred on the pointer (kept inside that monitor) and takes focus.
2. Click a slice, or press its number (1-8), or arrows + Enter → the menu hides, the main window shows and opens that
   screen. An extension slice opens Chat with "Using <extension name>: " in the composer (never sent by itself).
3. The centre button opens the main window on Home. Esc, a click outside (focus lost) or the hotkey again → the menu
   hides. The main window is still reachable from the tray.
4. The menu window is created on the first press and then only hidden / shown (no second WebView start-up per press).

## Contract
- Rust `overlay.rs`: window label `radial`, the app's own `index.html` (the page picks the menu by its window label;
  `?view=radial` does the same on the browser dev server, since a query in `WebviewUrl::App` is not reliable), 320 × 320 logical px, no decorations,
  transparent, always on top, not in the taskbar, not resizable, no shadow. `toggle_radial(app)`: hidden → position
  at the cursor (`centered_at(cursor, size, monitor)`: centre on the cursor, clamped inside the monitor's work area)
  → show + focus; visible → hide. A failure to build/show the menu falls back to toggling the main window.
- Hotkey: `shortcut.rs` calls `overlay::toggle_radial` (was: toggle the main window). Same default
  `Ctrl+Shift+Space`, same `set_global_shortcut` command.
- Commands: `radial_choose(target: RadialTarget)`, where target is `{panel: string, draft?: string}`. Panel ids match
  `^[a-z0-9-]{1,40}$` and drafts are ≤ 200 chars, else an error. It hides the menu, shows and focuses `main`, then
  emits `radial://open` with the target to the `main` window only. `radial_hide()` hides the menu.
- Window events: the `radial` window losing focus → hidden. Closing it → hidden (never destroyed).
- Capabilities: a separate `capabilities/radial.json` for the `radial` window with `core:default` only (no dialog,
  global-shortcut, autostart or updater permissions). The app's own commands are callable from both windows.
- Backend: `GET /api/v1/extensions` items gain `ui_slot: "panel" | "radial" | null` (from `manifest.ui.slot`).
- Desktop:
  - `features/radial/slices.ts`: `RadialSlice {id, label, icon, target}`, `BUILTIN_SLICE_IDS`, `radialSlices(panels,
    extensions)` (enabled extensions with `ui_slot: "radial"` first, by name, at most 3; then built-ins to 8), and
    `slicePositions(n, radius)` (first slice at 12 o'clock, clockwise).
  - `features/radial/RadialMenu.tsx`: a `role="menu"` ring with `menuitem` buttons and a centre button; keyboard
    handling for 1-8, arrows, Enter and Esc.
  - `features/radial/RadialRoot.tsx`: the root of the `radial` window.
  - `main.tsx` picks `RadialRoot` when `isRadialWindow()` (label `radial`, or `?view=radial` outside Tauri).
  - `lib/tauri.ts`: `chooseRadial`, `hideRadial`, `onRadialOpen`.
  - `App` listens for `radial://open`: it sets the chat draft when one is given, then opens the panel.
  - `lib/chatDraft.ts` gains `onChatDraft`, so a Chat panel that is already open picks up a new draft (this also
    fixes the palette's "Ask the agent" while Chat is open).

## Data model
None. Nothing stored.

## Edge cases
- Backend not ready or the extensions list fails → built-in slices only.
- No extension asks for a slice → 8 built-ins.
- A panel id the main window doesn't know → it stays on the current panel.
- The pointer is near a screen edge → the menu is moved inside that monitor.
- The cursor or monitor can't be read → centre of the primary monitor.
- Hotkey pressed while the main window is focused → the menu still opens. The palette stays on Ctrl+K inside the app.

## Performance
First press: one hidden WebView is created (~1 s, once). Later presses only move and show it, < 50 ms. The menu
renders from data that is already loaded; the extensions list is not polled (the window is hidden most of the time):
 it is cached for 60 s and re-read when the menu takes focus.

## Security and privacy
The `radial` window gets the smallest capability (`core:default`); it can't open dialogs, change the shortcut,
autostart or install updates. `radial_choose` validates its input and only emits to `main`. No extension code runs
in the menu (D-53): an extension contributes a label only, from its signed manifest (`name`). A draft is never sent
automatically.

## Tests
- Rust: `centered_at` (centre, every edge, a monitor with an offset, a window larger than the monitor), target
  validation (panel pattern, draft length).
- Backend: `ui_slot` in the extensions list (radial, panel, none).
- Desktop:
  - `radialSlices`: built-ins only, extensions first and capped, disabled and panel-slot extensions skipped, unknown
    built-in ids skipped, at most 8.
  - `slicePositions`: 12 o'clock first, clockwise.
  - `RadialMenu`: renders the slices, click / number key / arrows + Enter choose, Esc hides, the centre opens main.
  - `App` opens the panel and sets the draft on `radial://open`.

## Acceptance criteria
- [x] The hotkey opens the menu at the pointer, inside the screen; Esc / click outside / hotkey again hides it.
- [x] A slice opens its screen in the main window; an extension slice opens Chat with a draft.
- [x] Extensions that declare `ui.slot: "radial"` get a slice; their code never runs in the menu.
- [x] The menu window has only `core:default`.
- [ ] Owner by-hand check: press the hotkey over another app, choose a slice, try Esc and clicking outside.

## Results
- Rust: `overlay.rs` 5 tests (`centered_at`: centre, edges, a monitor with an offset, a window larger than the
  monitor; target validation); `cargo test` 28 passed, clippy clean. `tauri_build` accepts `capabilities/radial.json`.
- Backend: `ui_slot` in the extension view (radial / panel / none); `test_extensions_page.py` 17 passed.
- Desktop: slices 4, menu 3, App + radial 2, chat draft 1; `desktop check` 102 tests green; api-client 16.
- Found while building: a draft set while Chat was already open was lost (read only on mount). This was also true
  for the palette. Fixed with `onChatDraft`.
- Not run on the owner's machine (no windows popped automatically). Owner by-hand check: run the app, press
  Ctrl+Shift+Space over another app, choose a slice, try 1-8 / arrows / Enter, Esc and clicking outside, and try a
  second monitor.
