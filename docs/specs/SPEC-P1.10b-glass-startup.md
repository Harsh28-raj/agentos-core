# SPEC-P1.10b: Glass desktop and startup

**Step:** P1.10b · **Status:** done · **FINAL_PLAN:** §1, §11

The cinematic intro and live Home widget layout supersede this initial implementation in [SPEC-P1.10c](SPEC-P1.10c-cinematic-dashboard.md).

## Goal and flows
The main desktop window opens with a 2.5 second animated AI startup screen and a short synthesized chime, then presents a luminous glass interface. Audio failures or autoplay restrictions never prevent startup. Reduced-motion users see a still splash without sound. The radial and orb windows do not show it.

## Scope and contract
Presentation only; no HTTP, IPC, migration, or identity changes. Appearance and shortcut preferences are stored locally as UI conveniences. Home reuses the existing AI core and navigation to real panels; shortcuts can be reordered and hidden, with preferences stored locally. Settings lets users disable the intro and sound independently. Existing screens retain their data and functions. The splash can be skipped and its timer is cleaned up on unmount.

## Design and performance
Use existing Motion, React, CSS, and Web Audio; no new dependencies. Restrict animated effects to transforms and opacity, preserve the existing core performance limits, and respect reduced motion. Glass surfaces use bounded blur and retain readable contrast.

## Tests and acceptance
- Startup appears in the main window, can be skipped, and finishes after 2.5 seconds.
- Reduced motion disables decorative movement and sound.
- Home navigation opens real existing panels; existing navigation and core tests remain valid.
- Desktop lint, typecheck, relevant tests and build pass.
