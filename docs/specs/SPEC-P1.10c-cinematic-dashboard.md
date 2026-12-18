# SPEC-P1.10c: Cinematic launch and glass dashboard

**Step:** P1.10c · **Status:** done · **FINAL_PLAN:** §1, §11

## Goal
Opening the main AgentOS window plays a 2.5-second processor flyover and reveals a usable glass Home dashboard. AgentOS also shows Home when the intro is disabled or skipped.

## Flows and contract
- The camera tilts and changes angle across a layered circuit board. Light travels from its central processor into raised holographic instruments. The final pose fades into Home. Reduced motion produces one still scene and no chime. Settings retains the intro and sound controls.
- Home shows the AI core, an Assistant card, live Brief / Calendar / Health cards through existing queries, and a row of tools. The Assistant greets with today's numbers from the Brief (a plain question when there are none) and hands prompts to the existing composer as unsent drafts. Widgets keep their saved visibility and order. Missing data gets a useful status or action. There are no new APIs, databases, dependencies, permissions, or network assets.
- The core keeps its colours in every backend state. The status line beside it reports the real state, and the status card with Retry sits above the cards when the backend failed or stopped.
- The Brief remains available from Home and navigation. Both the Home launch and direct navigation to Brief render without waiting for a backend.

## Design and performance
- **Intro:** CSS perspective with bounded transform and opacity effects.
- **Glass:** clear dark surfaces; the background stays sharp behind them (no `backdrop-filter`). The neon edge is a masked ring with a blurred copy as its glow, so the edge colours never tint the surface.
- **Backdrop:** one 2D canvas draws the dotted terrain, light ribbons with travelling pulses, and particles at the display's refresh rate. It pauses while the window is hidden and draws one still frame under reduced motion.
- **Core:** the existing WebGL core, without its 30 fps cap (owner, 2026-12-18; movement follows the clock, so speed is the same on every display). `CoreOrbits` draws the far half of each orbit behind it and the near half in front, with projector rings below.
- **Graphics card:** the shell asks WebView2 for the dedicated GPU when there is one (`src-tauri/src/gpu.rs`, one environment variable for all windows), and the core requests a high-performance context. This uses more battery on laptops with two GPUs.
- **Scaling:** Home is sized in `em` and its font size follows the window's width and height. Three columns become two at 970 px and one at 515 px; the native window goes down to 390 px.

## Acceptance checks
- The intro camera moves in Chromium, the scene ends, skip works, and reduced motion shows a still.
- The backdrop's pixels change over time, and stay the same under reduced motion.
- A fresh window lands on Home with visible widgets even if the backend is unavailable.
- The layout holds from 390 px to 2560 px wide, including portrait; the default 1100 × 720 window needs no scrolling.
- Existing widget layout persists, and a prompt is handed off without sending.
- Desktop lint, typecheck, focused tests and build pass.

## Results
- The first version's cards looked milky: the neon border gradient was painted under a semi-transparent surface and showed through it (GOTCHAS). The edge is now a masked ring.
- 36 unit tests in 9 related files pass, with lint and typecheck.
- All 14 Playwright checks pass against the production build: core render p95 1.5 ms, no long tasks after load, layout at seven sizes from 390 × 844 to 2560 × 1080 including portrait, and no scrolling at 1100 × 720.
