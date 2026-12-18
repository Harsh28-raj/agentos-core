# SPEC-P1.10d: Glass destinations and shortcut wheel

**Step:** P1.10d · **Status:** adopted · **FINAL_PLAN:** §1, §5, §11

## Goal and flows
- The owner-approved Home remains the start view. Every other registered desktop panel gains a distinct animated scene themed to its work, plus glass surfaces and clear action groups. The shell crossfades scenes on navigation and carries a common color and motion language through the change.
- Ctrl+Shift+Space opens the existing overlay as a segmented glass wheel. A wedge opens a destination and the center opens Home. Hover, focus and the keyboard move the highlight. Extension slices, number keys, arrows, Enter and Escape retain their behavior.
- Narrow windows keep actions reachable. Themes retain readable contrast, support keyboard focus and honor reduced motion. Pointer-responsive artwork is decorative.

## Contract and budget
The shell selects a scene by existing panel ID. No servers, storage, dependencies, credentials, window permissions or API/IPC contracts change. Preserve data and action handlers and the existing Home composition. Keep animations to bounded opacity and transforms. Mount only the active and outgoing scenes and freeze decorative motion with reduced motion or while the main window is hidden.

## Acceptance
- Existing Home layout checks pass, and all eleven destinations render distinct scenes.
- Scene changes overlap and settle cleanly. Reduced motion does not animate the background.
- Wheel slices are clickable across the full wedge. Existing keyboard, extension and radial handoff tests pass.
- Desktop lint, typecheck, build, related tests and browser flows pass.

## Visual design
- **Shortcut wheel:** six spacious glass wedges in the default view, cyan on the selected wedge, darker blue and violet across the other wedges, a clear gap between slices, a lit central button and orbiting accents outside the hit area. Labels and icons remain upright. The wheel fits the existing monitor-aware window. The inner anchor opens Home. Additional destinations remain reachable in the app and the wheel reserves room for eligible extension slices in the numbered order.
- **Shared glass:** a readable header and softly lit glass surfaces with restrained depth. Lighter, interactive areas use the page color at their edge. Shared control behavior covers hover, focus, disabled states and reduced motion. At small widths, content stacks and keeps touch targets visible.
- **Distinct scenes:** Chat uses signal pulses, Brief a dawn horizon, Search a scanning field, Calendar an orbital track, Mail a packet trail, Health a waveform, Settings concentric controls, Watches a radar sweep, AI Usage flowing bands, Screen Time a clock field, and Extensions linked nodes. Every scene shares cyan, blue or violet accents and the same easing. Decorative pointer response never takes focus or blocks clicks. Backgrounds dissolve between destinations while controls stay readable.

## Parallel implementation
1. Shortcut wheel geometry, accessible hit targets, visual accents and isolated tests.
2. Chat, Brief, Search, Calendar, Mail and Health pane layouts with existing actions and statuses.
3. Settings, Watches, AI Usage, Screen Time and Extensions pane layouts with existing actions and statuses.
4. Shell background transitions, shared glass components, Home regression and whole-workspace verification.
