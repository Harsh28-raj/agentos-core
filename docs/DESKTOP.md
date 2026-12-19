# Desktop app (`apps/desktop/`)

Tauri 2 shell (Rust, thin) + React 19 + TypeScript + Vite 8 + Tailwind 4 UI. Architecture: [specs/SPEC-000](specs/SPEC-000-desktop-architecture.md);
scaffold decisions: [specs/SPEC-P1.1](specs/SPEC-P1.1-desktop-scaffold.md). Part of the **pnpm workspace** at the repo
root (`pnpm-workspace.yaml`: `apps/*`, `packages/*`; `frontend/` joins in P1.2).

## Commands (from the repo root or `apps/desktop/`)

| Command | What it does |
|---|---|
| `pnpm install` | Installs the workspace (pnpm version pinned in the root `package.json` `packageManager`) |
| `pnpm --filter desktop tauri dev` | Runs the desktop app (Vite on port 1420 + the Rust shell); the shell starts the backend from `backend/` itself (debug builds), no `pip install` or PATH setup needed |
| `pnpm --filter desktop check` | lint + typecheck + tests + build (CI runs this) |
| `pnpm --filter desktop typecheck` | `tsc -b` on **TypeScript 7** (`typescript7` = `npm:typescript@7`); `typescript` 6 is kept only for typescript-eslint |
| `pnpm --filter desktop exec vitest related --run <files>` | Tests for the files you changed only (RULEBOOK §7) |
| `pnpm --filter desktop test:e2e` | Playwright against the production build (`e2e/`): home + 3D core, no console errors, no-lag budget (render p95, no long tasks, pause when hidden, still under reduced motion), keyboard nav. First time: `pnpm --filter desktop exec playwright install chromium` |
| `agentos doctor [--json]` | Diagnostics without the daemon (SPEC-P7.3): Python, data folder + free space, `config.toml`, keychain, AI keys (names only), databases, migrations, Ollama, extensions, OS features; exit 1 on a failure. In an installed app the bundled sidecar takes the same command (`agentosd doctor`) |
| `agentos wipe [--dry-run] [--yes]` | Deletes all local data (SPEC-P7.2): `~\.agentos`, the shell's WebView data (`%LOCALAPPDATA%\dev.agentos.desktop`) and every keychain entry the app wrote; shows the plan and asks for the word `wipe`; refuses while the app is running; also deletes the code sandbox profile (SPEC-P7.2b). Uninstalling keeps the data unless "Delete the application data" is ticked, which runs `agentosd wipe --yes` (`src-tauri/windows/hooks.nsh`) |
| `cargo clippy --all-targets -- -D warnings` / `cargo test` | Rust checks, in `apps/desktop/src-tauri` (needs `dist/` built first) |

## Startup and visual identity

The main window plays a skippable 2.5-second circuit board flyover with a synthesized chime (`features/splash/`). The
camera changes angle while the processor and six holograms light up, then Home appears. Settings → Appearance controls
the intro and the chime. Reduced motion keeps the scene still and silent. The chime depends on the platform's autoplay
policy.

Home (`features/home/`, SPEC-P1.10c):
- **Layout:** the welcome text and AI core, the Assistant card, live Brief, Calendar and Health cards and a Tools strip.
  Customize widgets hides and reorders the four cards. Sizes are in `em` and the font size follows the window, so the
  composition scales as a whole; it goes from three to two to one column as the window narrows (`theme/dashboard.css`).
- **Backdrop:** `DashboardAtmosphere` runs one canvas (`atmosphere.ts`: dotted terrain, light ribbons, particles) at the
  display's refresh rate, paused while the window is hidden, one still frame under reduced motion.
- **Core:** `CoreOrbits` draws each orbit behind and in front of the core. The core keeps its colours in every state;
  the status line reports the real one, and the status card appears above the cards when the backend failed or stopped.
- **Assistant:** the greeting is built from the Brief's data; prompts go to Chat as unsent drafts.
- **Glass (`theme/desktop.css`):** clear dark surfaces with a masked neon edge and no backdrop blur.

## Navigation and page scenes

Ctrl+Shift+Space opens the segmented glass wheel at the cursor. The first ring opens Today (Home), Brief, Calendar, Health, Search and Chat. More opens the original numbered destinations and eligible extension shortcuts. Pointer hover and keyboard focus highlight a slice. Press a visible slice's number or use the arrows and Enter to choose it. The center opens Home and Escape dismisses the wheel.

The eleven destinations beyond Home have animated backgrounds with different motifs and a shared color palette. Backgrounds dissolve as you switch pages. Moving the mouse gently shifts the lighting and artwork. Reduced motion keeps the scenes still, and hidden documents pause their background animations. The pages use responsive glass layouts and keep their existing data and actions.

## File map

| Path | Responsibility |
|---|---|
| `src/main.tsx` | Fonts, CSS, `QueryClientProvider` → `App` |
| `src/app/App.tsx` | Layout: sidebar (brand + one button per panel, `aria-current`) and the active panel; follows the OS theme |
| `src/app/scenes/` | Page scene themes and line art keyed by panel ID, animated behind the main scroll surface by `WorkspaceStage`. Home has its own artwork and skips this scene layer. |
| `src/app/panels.ts` | `Panel` (`id`, `title`, `icon`, `Component`) and the `PANELS` registry: a new feature is one entry |
| `src/features/<name>/` | One folder per feature, exporting its `Panel` from `panel.ts` (`home` now) |
| `src/lib/tauri.ts` | The only module that calls Tauri; typed wrappers that return `null` outside Tauri (`getAppInfo`, backend status/restart/events, `pickFolder`, `checkForUpdate` / `installUpdate` / `onUpdateAvailable`, `windowView` (main / radial / orb by window label), `chooseRadial` / `hideRadial` / `onRadialOpen`, `expandOrb` / `openMainFromOrb` / `setOrbEnabled` / `onOrbCollapsed`) |
| `src/lib/useShellEvent.ts` | Subscribes to a shell event (an `on…` wrapper) for a component's lifetime; always calls the latest handler; safe on unmount before the subscription resolves |
| `src/lib/queryClient.ts` | TanStack Query defaults for the local backend (30 s stale, 1 retry, no refetch on focus) |
| `src/theme/` | `useDarkTheme` (desktop is dark-only, D-42) and `desktop.css`: the identity layer over the shared tokens (palette, `--accent-2` violet, `--success`), `.hud-backdrop` (static grid + vignette), `.hud-label` (mono tracked caps), `core-breathe` keyframes, `.glass-panel`, thin scrollbars in the accent colour. `dashboard.css` (Home), `workspace.css` (destination scenes, header, page tint; a base rule gives every `.grid` without `grid-cols-*` a `minmax(0, 1fr)` column), `workspace-parts.css` (hero band, stat tiles, rings, empty states, glass hover), `scene-motion.css` (scene artwork motion and the hidden-window pause). A new CSS `@import` in `src/index.css` needs a dev-server check: `curl http://localhost:1420/src/index.css` |
| `src/index.css` | Tailwind + `shared/tokens.css`, `dark:` variant, desktop base styles (`user-select: none` except `.selectable`) |
| `src/test/` | `setup.ts` (jest-dom, cleanup, default `matchMedia`), `matchMedia.ts` mock, `render.tsx` (`renderWithQuery`), `api.tsx` (`fakeClient`, `settingsView`, `renderWithApi`) |
| `vite.config.ts` | React + Tailwind plugins, `%BRAND_NAME%` in `index.html` from `shared/brand`, port 1420, vitest (jsdom) |
| `src/lib/api/` | `ApiProvider` (owns the backend-status subscription), `useApi()` → `{status, client}` (`client` only when ready), `connection.ts` (latest URL + token for the one client), `requireClient()` (clear error while the backend starts) |
| `src/features/chat/` | Chat (SPEC-P1.7): `ChatPanel` (conversations sidebar + `ChatTranscript` + composer from `chat-ui`, suggestions when empty, backend status until ready), `threads.ts` (`useThreads`: list query, rename/delete, active thread in localStorage), `ChatTranscript` (messages + approval card + typing, shared with the orb's quick chat) |
| `packages/chat-ui/` | Chat shared with the web app: `useChatSession` (history, streaming send, approvals with 409 reload, clear, upload; a history load that ends after a send started never overwrites that turn), pure `model.ts`, `ApprovalCard`, `Markdown`, `ThreadSidebar`, `ChatMessage`, `Typing`, `Composer`. `pnpm --filter chat-ui check` |
| `src/features/settings/` | Settings panel (SPEC-P1.6): `KeysSection` (keychain keys: set / replace / remove, status by icon + text), `PreferencesForm` (model, timezone, budgets, search folders, background collection; sends only changed values), `FolderList` (native picker + path field), `RestartBanner`, `GoogleSection` (SPEC-P5.1b: setup hint when no client, Connect → backend opens the browser → polls `/integrations/google/status` every 2 s for up to 10 min, Disconnect; `googleQueries.ts`), `queries.ts` (`useSettings`, `useUpdateSettings`, `useProviderKey`, `useCompleteFirstRun`; key factory `settingsKeys`), `providers.ts`, `UpdatesSection` (SPEC-P7.1: version, Check for updates, Install and restart after a confirm, background `update://available`) |
| `src/features/onboarding/` | `OnboardingGate` (wizard until `first_run_complete`) and `FirstRunWizard` (Groq key → search folders → done; restarts the backend only if a key was saved) |
| `src/components/` | Shared UI: `ui.ts` (class recipes: button / primary / secondary / danger / input / label / hint / error, `cx`), `Section` (a titled `GlassCard`). Destination pages (SPEC-P1.10d): `WorkspacePage` (page frame; staggers its cards in, none under reduced motion), `PageHeader` (icon, title, description, actions, and a `stats` band; every destination uses it), `StatTile` (label, value, hint, optional tone and visual; `announce` makes the value a named live status), `ProgressRing` (circular reading, value always written; a meter only when given a `label`), `GlassCard`, `EmptyState` (small lit illustration, why it is empty, next-step buttons), `cardMotion.ts` (the shared entrance variants). No icons on card titles or tiles |
| `src/app/scenes/` | Destination backgrounds (SPEC-P1.10d): `themes.ts` (panel id → motif and hues), `SceneArtwork` (line art per motif; `scene-trace` / `scene-pulse` / `scene-spin` / `scene-sweep` marks animated in `theme/scene-motion.css`), `WorkspaceStage` (crossfades the outgoing and incoming scene, pointer parallax, `data-paused` while the window is hidden pauses every loop on the page) |
| `src/features/core/` | The AI core (SPEC-P1.10): `AiCore` (3D when WebGL works, CSS `CoreFallback` while the lazy chunk loads or without WebGL, `CoreRings` HUD rings), `AiCoreCanvas` (three.js, lazy chunk: icosphere `ShaderMaterial` + additive glow plane = 2 draw calls; runs at the display refresh rate; pauses on `visibilitychange` / off-screen; one still frame under reduced motion; uniforms glide to the target look; disposes everything; `?perf` collects render times in `window.__coreStats`), `look.ts` (`coreLook(state)`: colours, energy, speed, label per backend state), `shaders.ts` (GLSL, simplex noise MIT), `webgl.ts` |
| `src/components/HudFrame.tsx` | Decorative 1 px corner brackets around content |
| `src/features/radial/` | Shortcut wheel (SPEC-P6.1, SPEC-P1.10d). `RadialMenu` and `wheelGeometry` share the geometry for each visible wedge and its hit area. `slices.ts` provides the primary six and an alternate ring with up to three eligible extensions. `RadialRoot` uses the transparent `radial` window. The shell opens the chosen panel via `radial://open` and passes extension drafts to Chat. |
| `src/features/orb/` | Floating orb (SPEC-P6.2): `OrbRoot` (the `orb` window: orb ⇄ quick chat, resized by the shell first, `orb://collapsed` resets it), `OrbButton` (CSS core, no WebGL; click → quick chat after 250 ms, double-click → app; drag from the ring; unread badge, 9+), `QuickChat` (`useChatSession` on a fresh thread, `ChatTranscript`, New chat / Open app / Collapse / Esc), `orbSetting.ts` + `OrbSection` (Settings → Floating orb, localStorage, sent to the shell by the main window on start) |
| `src/features/palette/` | Command palette (SPEC-P6.3): Ctrl+K / Cmd+K toggles, ↑/↓ + Enter, Esc; rows: math answer (Enter copies), Start Menu apps (Enter opens via `fast.openApp`), matching panels, "Ask the agent" (fills the Chat composer through `lib/chatDraft.ts`, never sends); `useFastAnswer(text)` debounced 80 ms |
| `src/features/calendar/` | Calendar panel (SPEC-P5.4a): Today / Tomorrow tabs, events (time range or "All day", title, location) and free slots from `/calendar/agenda`; times shown as sent (the backend's timezone); `useAgenda(day)` refetches every 5 min; points to Settings → Google when not connected |
| `src/features/mail/` | Mail panel (SPEC-P5.2a): `OtpCard` on top (`useMailCodes` polls `/mail/codes` every 15 s while open, `gcTime 0`; Copy per code; each code hidden at `expires_at` by a timer to the next expiry), then a Summary section and the past day's counts and Important / FYI / Promotions lists: `/mail/digest` first, replaced by `/mail/triage` when the model answers ("Summarising…" meanwhile, "Summary unavailable" when no model answered; mail the model classed carries an "AI" mark) (spam only counted); points to Settings → Google when not connected |
| `src/features/watches/` | Watches panel (SPEC-P5.3): Watching (status, last reply with its category, Stop, "Draft follow-up" when 7 days passed → `setChatDraft(followupRequest)` + open Chat), Suggested (Watch = thread-only watch from the sent date, Dismiss), Done; `useWatches` every 60 s, suggestions every 10 min |
| `src/features/brief/` | Brief panel (SPEC-P6.5): Summary on top (streams in once the card is `complete`; "Writing your summary…", plain error hint) then Today / Mail / Watches / AI spend / Computer cards, each saying why when not ok. Home reuses `useBrief`, which re-polls every 3 s while sections are `pending`, else every 5 min |
| `src/features/notifications/` | `NotificationToasts` in the shell: unread `/notifications` every 60 s, up to 3 toasts, high priority first and marked (a newer routine notice never hides it); Open = mark read + open `link` panel, × = mark read (in-app only; OS toasts need `tauri-plugin-notification`, later) |
| `src/lib/navigation/` | `NavigationContext` (shell provides `setActiveId`) + `useNavigate()`: a panel opens another panel |
| `src/features/app-usage/` | Screen time panel (SPEC-P6.4): Today / This week toggle, total screen time, top apps with a share bar and sessions, per-day totals for the week; `useAppUsage(period)` refetches every 60 s (key `appUsageKeys.summary`); explains when collection is off |
| `src/features/search/` | Search panel (SPEC-P4.5): search box (150 ms debounce via `lib/useDebouncedValue`, Esc clears), Files / Contents tabs (one typed query hook each, previous results kept while loading), rows with Open and Show in folder (`search.open`), status line (files indexed, first scan running, chosen folders, keyword-only without Ollama). Files mode (SPEC-P4.4): `useSearchIntent` (rules per settled text, Enter → `model: true`), chips "Understood as" (+ "AI" for a model answer), "Search the exact text" (resets when the text changes), `intent.ts` `fileRequest` (query + exts + local-midnight epochs); understanding failure → the text as typed |
| `src/features/extensions/` | Extensions panel (SPEC-P2.6): a card per extension (name, version, Built-in badge, state, tools, calls / failures / busy time, last error), permissions in plain language (high risk and Full trust in danger colour), declared secrets with a password field (Save / Remove; SPEC-P3.1), on/off switch, Restart when failed or crashed, "Show log" (loaded on demand); load problems; `useExtensions()` refetches every 10 s, mutations invalidate `extensionKeys.all`. SPEC-P3.5: "Available" section (`Available.tsx`, `useRegistry()`: registry entries not installed or with an update), `InstallPrompt` (permissions via the shared `PermissionList`, full trust needs a tick, sends `approvalFor(entry)`), Uninstall with a confirm for user extensions |
| `src/features/health/` | Health panel (SPEC-P2.5): status line (icon + text), meters for CPU, memory, each drive and the battery (danger colour at the 90 % rule), findings with evidence and fix, top processes; `useHealthReport()` refetches every 30 s (key `healthKeys.report`) |
| `src/features/usage/` | AI Usage panel (SPEC-P2.4): period choice, tiles (spent, tokens, cache savings, forecast), budget meter, breakdown by source/model/project/day, top waste insights; `queries.ts` (`useUsageSummary`, `useUsageWaste`, key factory `usageKeys`, 60 s stale), `Choice` (segmented radio group) |
| `src/features/backend/` | `useBackendStatus()` (current state + `backend://status` events) and `BackendStatusCard` (icon + text, reason, technical details, Retry) |
| `src-tauri/src/lib.rs` | Wiring only: modules, commands, starts the `Supervisor` in `setup`, stops it on `RunEvent::Exit`; registers the updater plugin only when `updater::is_configured` |
| `src-tauri/src/updater.rs` | SPEC-P7.1: `is_configured` (non-empty `pubkey` + an endpoint), `Updates` state (pending update), `check`, `install` (HTTPS download only, signature verified by the plugin, **stops the `Supervisor` first**, restarts it if the installer can't start), background checks (60 s, then 6 h) → `update://available` |
| `src-tauri/src/brand.rs` | `ENV_PREFIX`, `CLI_NAME`, `SIDECAR_NAME` (rename touchpoint, D-31) |
| `src-tauri/src/commands.rs` | `app_info()`, `backend_status()`, `restart_backend()`, `update_check()`, `update_install()` |
| `src-tauri/src/shortcut.rs` | Global `Ctrl+Shift+Space` registration and replacement (SPEC-P1.5); the shortcut opens the radial menu (SPEC-P6.1); show/hide/focus helpers for the main window |
| `src-tauri/src/geometry.rs` | Pure placement maths (SPEC-P6.1/6.2): `Area` (`Area::of(monitor)` = work area), `keep_inside`, `centered_at`, `corner`, `expanded_origin` (grow toward the screen centre) |
| `src-tauri/src/gpu.rs` | Asks WebView2 for the dedicated graphics card (any brand) before the first window is created; no effect with a single GPU (SPEC-P1.10c) |
| `src-tauri/src/orb.rs` | The orb window (SPEC-P6.2): label `orb`, 88 px orb / 400 × 560 quick chat, transparent, always on top, not in the taskbar, not focused when shown; built on first need; `on_main_hidden` (hide or minimize) / `on_main_shown`, `expand`, `set_enabled`; remembers where it was dragged (per session); emits `orb://collapsed` |
| `src-tauri/src/overlay.rs` | Radial menu window (SPEC-P6.1): label `radial`, transparent, always on top, not in the taskbar; built on the first press, then shown at the pointer (`centered_at`, inside the monitor's work area, DPI-aware) or hidden; hides on focus loss / close; `choose` validates a `RadialTarget`, shows `main` and emits `radial://open` to it; failure → toggles the main window |
| `src-tauri/src/tray.rs` | System tray: Show, backend state, launch-at-login, Quit; native autostart state (SPEC-P1.5) |
| `src-tauri/src/sidecar/mod.rs` | `Supervisor` (SPEC-P1.3): launch → handshake → `/health` → `ready`; crash → back-off restart; 5 failures in 2 min → `failed` with reason + stderr tail; `stop()` closes stdin, waits 4 s, then ends the process tree. Status goes to an injected sink (Tauri event in the app, a recorder in tests) |
| `src-tauri/src/sidecar/command.rs` | `Launcher`: `AGENTOS_SIDECAR` override → bundled `agentosd/agentosd.exe` next to the exe (one-dir, SPEC-P1.4) → (debug builds) `python -m app.cli` in the repo's `backend/` → `agentos` on PATH; piped stdio, kill-on-drop, no console window |
| `src-tauri/src/sidecar/job.rs` | Windows Job Object with `KILL_ON_JOB_CLOSE` (shell crash ⇒ backend tree dies); no-op elsewhere (`--exit-with-parent` covers it) |
| `src-tauri/src/sidecar/{backoff,handshake,net,stderr}.rs` | Restart policy · handshake line parser · `free_port()` + raw-TCP `health_ok()` (no HTTP crate) · rolling 16 KB stderr tail (ported from OpenJarvis) |
| `src-tauri/tauri.conf.json` | Window, CSP (`connect-src` only self, IPC and `http://127.0.0.1:*`), bundle. Rename touchpoint (D-31) |
| `src-tauri/capabilities/default.json` | Permissions of the main window: `core:default`, `dialog:allow-open` (folder picker) |
| `src-tauri/capabilities/radial.json` | The radial menu window: `core:default` only (D-53) |
| `src-tauri/capabilities/orb.json` | The orb window: `core:default` + `core:window:allow-start-dragging` (D-54) |
| `packages/api-client/` | Typed backend client shared with the web app (SPEC-P1.2): `createApiClient({baseUrl, token, onUnauthorized})`, services, `ApiError`, `readSse`, all API types. `pnpm --filter api-client check` |
| `packages/shared/src/brand.ts` | `BRAND` for every TS app (D-31) |
| `packages/shared/src/tokens.css` | Design tokens (light + dark), keyframes, reduced motion. Taken from `frontend/src/index.css` |

## Packaging the backend sidecar (`agentosd`)

For an NSIS installer, build the sidecar as below, write the licence notices with
`backend\.venv-sidecar\Scripts\python scripts/third_party_licenses.py` (the same Python, so the list matches what
ships; it needs pnpm and cargo), then run
`pnpm --filter desktop tauri build --bundles nsis --config src-tauri/tauri.sidecar.conf.json` from the repository
root. The resulting installer is under `apps/desktop/src-tauri/target/release/bundle/nsis/`.

Installer smoke checklist: install for the current user; launch and confirm the backend becomes ready; check chat,
uploads and settings; close to the tray, restore and quit; relaunch and check settings persist. Uninstall and verify
program files are removed while the user data directory is retained; uninstall again with "Delete the application
data" ticked and verify the data is gone (SPEC-P7.2b). Do not use valuable data for a smoke test.

The release build ships the backend frozen with PyInstaller as a **one-dir** build (SPEC-P1.4, D-44): the folder
`agentosd/` (`agentosd.exe` + `_internal/`) is installed next to the shell, and `bundled_sidecar()` finds
`<shell folder>/agentosd/agentosd.exe`. Debug builds keep running the repo's backend.

```
cd backend
py -3.11 -m venv .venv-sidecar                       # Python 3.11 (D-43); gitignored
.venv-sidecar\Scripts\python -m pip install -r packaging/requirements-build.txt
.venv-sidecar\Scripts\python -m pip install --no-deps -e .   # package metadata for `agentosd --version`
.venv-sidecar\Scripts\python scripts/build_sidecar.py         # freeze (~3-5 min) + copy + smoke test
.venv-sidecar\Scripts\python scripts/build_sidecar.py --no-build   # smoke-test the last build again
.venv-sidecar\Scripts\python ../scripts/third_party_licenses.py  # THIRD_PARTY_LICENSES.txt for the bundle (~2 min)
pnpm --filter desktop tauri build --config src-tauri/tauri.sidecar.conf.json   # release bundle with the sidecar
```

The smoke test starts it like the shell does (handshake, `/health`, 10 s idle, memory, close stdin, clean exit) with
a temporary data root (on macOS CI the runner's real home, so the keychain is found), and checks idle memory
against 200 MB: private memory on Windows, USS on macOS/Linux; over budget fails on Windows and only warns on macOS
(~210 MB) and Linux until their memory is trimmed. A hung sidecar prints every thread's stack on `SIGUSR1`, which the
smoke test sends before giving up. CI job `sidecar` (windows-latest) builds it and uploads
`binaries/` as the artifact `agentosd-windows`. Output in `backend/build/` and `src-tauri/binaries/` is never
committed. Numbers (one-dir vs one-file): [specs/SPEC-P1.4](specs/SPEC-P1.4-sidecar-freeze.md).

| Path | Responsibility |
|---|---|
| `backend/packaging/agentosd.py` | Frozen entry point (`freeze_support()` → `app.cli.main`) |
| `backend/packaging/agentosd.spec` | What goes in: all `app.*` modules, migrations as source, `pricing.json`, dist metadata; what stays out: dev tools, pywin32 LGPL parts, Postgres/Redis, unused Google discovery documents |
| `backend/packaging/requirements-build.txt` | Runtime pins + PyInstaller (build tool only) |
| `src-tauri/tauri.sidecar.conf.json` | `bundle.resources`: `binaries/agentosd` → `agentosd` and `binaries/THIRD_PARTY_LICENSES.txt` (written by `scripts/third_party_licenses.py`: every bundled Python, npm and Rust dependency with its licence text), merged with `--config` for release builds only |
| `src-tauri/tauri.updater.conf.json` | SPEC-P7.1: `createUpdaterArtifacts`, `plugins.updater` (`pubkey`: the owner's public key, empty in the repo; GitHub Releases endpoint; `requireSignedVersion`; passive install), merged with `--config` for releases only |
| `src-tauri/windows/hooks.nsh` | NSIS `installerHooks` (SPEC-P7.2b): `NSIS_HOOK_PREUNINSTALL` runs `agentosd wipe --yes` when "Delete the application data" is ticked and it is not an update, after `CheckIfAppIsRunning` |

## Releases and updates (SPEC-P7.1, D-51)

Release builds merge `src-tauri/tauri.updater.conf.json`: the bundler signs the NSIS installer (`.sig` next to it) and
the app checks `latest.json` on GitHub Releases 60 s after start, then every 6 h; Settings → Updates checks on demand
and installs after asking. Builds without the owner's public key (dev builds, the repo as it is) never update.

**Owner, once: the signing key** (never commit it; `tests/test_release_config.py` fails if a private key is tracked)
1. PowerShell, repo root: `pnpm --filter desktop tauri signer generate -w "$env:USERPROFILE\.tauri\agentos-updater.key"`.
   Choose a strong password when asked. It writes `agentos-updater.key` (private) and `agentos-updater.key.pub`.
2. Keep the private key **and** its password in your password manager, plus an offline copy (USB). Losing either means
   installed apps can never update again (users reinstall by hand once); a leak lets someone ship "updates".
3. Paste the whole content of `agentos-updater.key.pub` into `"pubkey"` in `src-tauri/tauri.updater.conf.json`, commit.
   Only builds made after this can update.
4. The endpoint is `https://github.com/Harsh28-raj/agentos-core/releases/latest/download/latest.json`: GitHub serves it
   without sign-in only for a **public** repository. Change it there if the repo or its name changes (rename plan).

**Owner, every release**
1. Bump the version in `src-tauri/tauri.conf.json` (`version`; also `Cargo.toml` and `apps/desktop/package.json`).
2. Build the sidecar (above), then, in the same PowerShell window:
   ```powershell
   $env:TAURI_SIGNING_PRIVATE_KEY = "$env:USERPROFILE\.tauri\agentos-updater.key"   # a path or the key text
   $env:TAURI_SIGNING_PRIVATE_KEY_PASSWORD = "<password>"     # type it here; never into a file or the repo
   pnpm --filter desktop tauri build --bundles nsis --config src-tauri/tauri.sidecar.conf.json --config src-tauri/tauri.updater.conf.json
   Remove-Item Env:TAURI_SIGNING_PRIVATE_KEY_PASSWORD
   ```
   Output in `apps/desktop/src-tauri/target/release/bundle/nsis/`: `AgentOS_<v>_x64-setup.exe` and
   `AgentOS_<v>_x64-setup.exe.sig`.
3. Write `latest.json` (the `signature` is the whole text of the `.sig` file; `version` must equal the built version,
   the app refuses a mismatch because `requireSignedVersion` is on):
   ```json
   {
     "version": "0.2.0",
     "notes": "What changed, in one or two lines.",
     "pub_date": "2026-12-20T10:00:00Z",
     "platforms": {
       "windows-x86_64": {
         "signature": "<content of AgentOS_0.2.0_x64-setup.exe.sig>",
         "url": "https://github.com/Harsh28-raj/agentos-core/releases/download/v0.2.0/AgentOS_0.2.0_x64-setup.exe"
       }
     }
   }
   ```
4. Publish a normal (not draft, not pre-release) release `v0.2.0` with both files:
   `gh release create v0.2.0 "<path>\AgentOS_0.2.0_x64-setup.exe" latest.json --title "v0.2.0" --notes "..."`.
5. Check: on a machine with the previous signed version, Settings → Updates → Check for updates → Install and restart.

**Automated release (all three OSes)**: full guide in [RELEASING.md](RELEASING.md). In short:
`python scripts/bump_version.py <version>`, commit, then `git tag v<version>` and `git push origin HEAD v<version>`. `.github/workflows/release.yml` checks the tag against `tauri.conf.json`, builds the
sidecar and the installers on Windows (NSIS `.exe`), macOS (`.dmg`, Apple silicon) and Ubuntu 22.04 (`.deb`,
`.AppImage`), publishes the release, and **deletes every release and tag but the newest two** (current + previous).
With the repository secrets `TAURI_SIGNING_PRIVATE_KEY` and `TAURI_SIGNING_PRIVATE_KEY_PASSWORD` set it also adds
the signed updater files and `latest.json`. macOS and Windows builds are not code-signed, so first launch warns.
The shell finds the bundled sidecar next to its exe, in `Contents/Resources` (macOS) or `../lib/AgentOS` (Linux).

**Download site**: `site/` (static, same look as the app) deploys to GitHub Pages via `.github/workflows/pages.yml`
on a push that changes it. It reads the newest two releases live from the GitHub API, so releases need no redeploy.

## Conventions
- Look: dark-only identity (D-42). Tokens only; HUD accents (`hud-label`, `HudFrame`, 1 px cyan lines) sparingly; one animated hero per view; Motion for transitions (transform/opacity, 120–250 ms), `MotionConfig reducedMotion="user"`.
- No lag (SPEC-P1.10): heavy visuals in lazy chunks, render loops paused when hidden, nothing allocated per frame; the e2e budget test must stay green.
- Talk to Rust only through `src/lib/tauri.ts`; talk to the backend only through `useApi().client` (`api-client`).
- Server state through TanStack Query; mutations invalidate their keys. No `localStorage` except UI conveniences.
- Colours only from tokens (`bg-surface`, `text-fg-muted`, …); status never by colour alone; Lucide icons.
- Rust: one module per concern, `lib.rs` wires; `unwrap()` is denied by clippy.
