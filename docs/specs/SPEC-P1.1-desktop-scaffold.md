# SPEC-P1.1: Desktop app scaffold (`apps/desktop/`)

**Step:** P1.1 · **Status:** done · **FINAL_PLAN:** §3 (Tauri shell + React UI), §12 · **Decisions:** D-31, D-36, D-39 · **Arch:** SPEC-000

## Goal
A Tauri 2 + React desktop app that builds, lints, typechecks (TypeScript 7) and tests on Windows, with the folder
structure, design tokens and extension points every later desktop step plugs into.

## Non-goals
Starting the backend (P1.3), tray/hotkey (P1.5), settings (P1.6), chat (P1.7), the shared API client (P1.2),
installer (P1.9). The web `frontend/` is not changed (it moves to the shared package in P1.2).

## Reuse
- Scaffold: `create-tauri-app` 4.7.5, template `react-ts` (then trimmed).
- Design tokens and brand: taken from `frontend/src/index.css` and `frontend/src/brand.ts` into the new workspace
  package `packages/shared` (`shared/brand`, `shared/tokens.css`). Until P1.2 moves `frontend/` onto it, the web
  app keeps its own copy; P1.2 deletes that copy.
- OpenJarvis shell pieces are ported in P1.3/P1.5, not here.

## Layout

```
package.json                 npm workspaces: apps/desktop, packages/shared (frontend/ stays standalone until P1.2)
packages/shared/src/         brand.ts, tokens.css (TS source consumed directly by Vite; no build step)
apps/desktop/
  src/main.tsx               mount: QueryClientProvider → App
  src/app/App.tsx            layout: sidebar (brand + nav) + active panel
  src/app/panels.ts          panel registry: adding a feature = one entry (open/closed)
  src/features/<name>/       one folder per feature (home now; settings, chat, usage, health … later)
  src/lib/tauri.ts           the only place that calls `invoke`; typed wrappers, safe outside Tauri
  src/lib/queryClient.ts     TanStack Query defaults for a local backend
  src/theme/useSystemTheme.ts  follows the OS light/dark setting (`.dark` on <html>)
  src-tauri/src/lib.rs       wiring only; one module per concern (`commands.rs` now)
```

## Contract
- Tauri command `app_info() -> { version: string, os: string }` (from `CARGO_PKG_VERSION`, `std::env::consts::OS`).
  `getAppInfo()` returns `null` outside Tauri (browser dev, tests).
- Scripts (`apps/desktop`): `dev`, `build` (vite), `typecheck` (TypeScript 7, `tsc -b`), `lint` (eslint on
  TypeScript 6 via typescript-eslint), `test` (vitest), `check` = lint + typecheck + test + build, `tauri`.
- CSP: `default-src 'self'; connect-src 'self' ipc: http://ipc.localhost http://127.0.0.1:*; img-src 'self' data:
  blob:; style-src 'self' 'unsafe-inline'; font-src 'self' data:`.

## Rename touchpoints added (D-31)
`apps/desktop/src-tauri/tauri.conf.json` (`productName`, `identifier`, window title) and `Cargo.toml`
`description`. Everything in TS reads `BRAND` from `shared/brand`.

## Performance
Fonts are self-hosted variable fonts (one file each); Query defaults: `staleTime` 30 s, one retry, no refetch on
window focus (the backend is local); release profile keeps the template's LTO / strip / `panic = "abort"`.

## Tests
- `App` renders every registered panel in the nav and switches the active panel on click.
- `useSystemTheme` sets/removes `.dark` from the OS preference and follows changes.
- `getAppInfo()` returns `null` outside Tauri.
- Rust: `app_info` returns the crate version and a non-empty OS; `cargo clippy -D warnings` clean.

## Acceptance criteria
- [x] `npm run check` green in `apps/desktop` (TypeScript 7 typecheck).
- [x] `cargo clippy --all-targets -- -D warnings` and `cargo test` green in `src-tauri`.
- [x] CI runs the desktop checks (Node on Ubuntu, Rust on Windows) and runs on `build/**` and `step/**` pushes.
