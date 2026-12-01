# Desktop app (`apps/desktop/`)

Tauri 2 shell (Rust, thin) + React 19 + TypeScript + Vite 8 + Tailwind 4 UI. Architecture: [specs/SPEC-000](specs/SPEC-000-desktop-architecture.md);
scaffold decisions: [specs/SPEC-P1.1](specs/SPEC-P1.1-desktop-scaffold.md). Part of the **pnpm workspace** at the repo
root (`pnpm-workspace.yaml`: `apps/*`, `packages/*`; `frontend/` joins in P1.2).

## Commands (from the repo root or `apps/desktop/`)

| Command | What it does |
|---|---|
| `pnpm install` | Installs the workspace (pnpm version pinned in the root `package.json` `packageManager`) |
| `pnpm --filter desktop tauri dev` | Runs the desktop app (Vite on port 1420 + the Rust shell) |
| `pnpm --filter desktop check` | lint + typecheck + tests + build (CI runs this) |
| `pnpm --filter desktop typecheck` | `tsc -b` on **TypeScript 7** (`typescript7` = `npm:typescript@7`); `typescript` 6 is kept only for typescript-eslint |
| `pnpm --filter desktop exec vitest related --run <files>` | Tests for the files you changed only (RULEBOOK §7) |
| `cargo clippy --all-targets -- -D warnings` / `cargo test` | Rust checks, in `apps/desktop/src-tauri` (needs `dist/` built first) |

## File map

| Path | Responsibility |
|---|---|
| `src/main.tsx` | Fonts, CSS, `QueryClientProvider` → `App` |
| `src/app/App.tsx` | Layout: sidebar (brand + one button per panel, `aria-current`) and the active panel; follows the OS theme |
| `src/app/panels.ts` | `Panel` (`id`, `title`, `icon`, `Component`) and the `PANELS` registry: a new feature is one entry |
| `src/features/<name>/` | One folder per feature, exporting its `Panel` from `panel.ts` (`home` now) |
| `src/lib/tauri.ts` | The only module that calls `invoke`; typed wrappers that return `null` outside Tauri (`getAppInfo`) |
| `src/lib/queryClient.ts` | TanStack Query defaults for the local backend (30 s stale, 1 retry, no refetch on focus) |
| `src/theme/useSystemTheme.ts` | Toggles `.dark` on `<html>` from `prefers-color-scheme`, follows changes |
| `src/index.css` | Tailwind + `shared/tokens.css`, `dark:` variant, desktop base styles (`user-select: none` except `.selectable`) |
| `src/test/` | `setup.ts` (jest-dom, cleanup, default `matchMedia`), `matchMedia.ts` mock, `render.tsx` (`renderWithQuery`) |
| `vite.config.ts` | React + Tailwind plugins, `%BRAND_NAME%` in `index.html` from `shared/brand`, port 1420, vitest (jsdom) |
| `src-tauri/src/lib.rs` | Wiring only: registers modules and commands |
| `src-tauri/src/commands.rs` | `app_info()` → `{version, os}` |
| `src-tauri/tauri.conf.json` | Window, CSP (`connect-src` only self, IPC and `http://127.0.0.1:*`), bundle. Rename touchpoint (D-31) |
| `src-tauri/capabilities/default.json` | Permissions of the main window (`core:default` only) |
| `packages/shared/src/brand.ts` | `BRAND` for every TS app (D-31) |
| `packages/shared/src/tokens.css` | Design tokens (light + dark), keyframes, reduced motion. Taken from `frontend/src/index.css` |

## Conventions
- Talk to Rust only through `src/lib/tauri.ts`; talk to the backend only through the shared client (P1.2).
- Server state through TanStack Query; mutations invalidate their keys. No `localStorage` except UI conveniences.
- Colours only from tokens (`bg-surface`, `text-fg-muted`, …); status never by colour alone; Lucide icons.
- Rust: one module per concern, `lib.rs` wires; `unwrap()` is denied by clippy.
