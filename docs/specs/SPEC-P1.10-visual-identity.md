# SPEC-P1.10: Desktop visual identity (futuristic theme + AI-core orb)

**Step:** P1.10 · **Status:** done · **FINAL_PLAN:** §1 (radial/orb identity), §11 (budgets) · **Decisions:** D-41, D-42 · **Arch:** SPEC-000

## Goal
The desktop app looks like its own product: dark, precise, futuristic. The home screen centres on a living "AI core"
orb that shows what the assistant is doing, without ever making the app feel slow.

## Design direction (ui-ux-pro-max)
- Base style **AI-Native UI** (assistant products; low accessibility risk) with restrained **HUD/FUI accents**: 1 px
  cyan lines, corner brackets, monospace uppercase labels, a faint static grid. Full HUD styling is rated high
  accessibility risk, so it is accent only: body text stays high-contrast sans.
- **Dark only** on desktop (D-42): the skill rates light mode "not recommended" for this style.
- Palette (desktop layer over the shared tokens): canvas `#05070D`, surface `#0A1020`, subtle `#111A2E`, line
  `#1A2740`, fg `#E6F1FF`, fg-muted `#93A4BF` (≥ 7:1 on surface), accent cyan `#22D3EE` (core energy, focus),
  accent-2 violet `#8B5CF6` (orb depth), success green `#22C55E`, warning `#FBBF24`, danger `#F87171`.
- Type: Space Grotesk (display), Manrope (body), JetBrains Mono (HUD labels, data). No new font files.
- Motion: Motion (MIT) for panel transitions and the nav indicator, 150–250 ms, transform/opacity only;
  `MotionConfig reducedMotion="user"`. One animated hero per view (the orb).

## The AI core (`features/core/`)
- three.js, one `ShaderMaterial` on an icosphere (noise displacement + fresnel rim, two colours) and one additive
  glow plane: **2 draw calls**, geometry created once, no allocation per frame.
- State → look via a pure function `coreLook(state)`: offline (dim slate, still), starting (amber, slow pulse),
  ready (cyan/violet, calm breathing), restarting (amber, faster), failed (red, low energy). Uniforms tween toward the
  target, so state changes glide instead of jump.
- Lazy-loaded chunk (`React.lazy`) behind a CSS fallback orb with the same silhouette, so first paint never waits
  for WebGL; also the permanent fallback when WebGL is unavailable.

## No-lag budget (must hold; measured)
| Rule | How |
|---|---|
| UI paints before the orb | lazy chunk, CSS fallback first |
| ≤ 30 fps for the orb at rest (removed by the owner in SPEC-P1.10c) | frame skipping inside `setAnimationLoop` |
| Pixel ratio ≤ 1.5, `powerPreference: low-power` | renderer options |
| Zero GPU work when not visible | pause on `visibilitychange`, on `IntersectionObserver` out of view, and when the panel unmounts |
| Reduced motion | one static frame, no loop |
| Clean teardown | dispose geometry, materials, renderer; `forceContextLoss` |
| Measured | Playwright (Chromium, WebGL via SwiftShader): render time per frame p95 < 4 ms, no long tasks > 50 ms after load, no console errors |

## Layout
Sidebar keeps text labels (no icon-only nav), gains a HUD header and an animated active indicator. Home: orb centred
in a HUD frame, state line under it in mono ("CORE ONLINE · 127.0.0.1:51096"), backend status card when not ready,
quick links. Other panels keep their content and pick up the theme.

## Tests
Unit: `coreLook` for every state; fallback renders when WebGL is missing; Home shows the right state text.
E2E (Playwright, `pnpm --filter desktop test:e2e`): home renders, orb canvas present, frame-time budget, no console
errors, settings panel reachable by keyboard.

## Acceptance criteria
- [x] Theme + orb + HUD rings + transitions in place; 26 unit tests, lint + TS 7 green.
- [x] Playwright budget green here: render p95 1.4 ms (software WebGL), ≤ 30 fps, 0 long tasks, pauses when hidden, still under reduced motion. CI runs it with a 12 ms budget (software rendering on shared runners).
