# Step-by-step build plan (to v1.0)

Derived from [FINAL_PLAN.md](FINAL_PLAN.md) §7 (phases are in its order; FINAL_PLAN wins if this file disagrees).
How to work a step: [RULEBOOK.md](RULEBOOK.md). Live progress and claims: [STATUS.md](STATUS.md).

**Columns.** *Deps*: steps that must be ✅ first. *Owns*: paths the step may change (other sessions stay out; docs
it must sync are implied). *∥*: can run in a parallel session once deps are met. *Status*: ⬜ todo · 🔵 claimed/in
progress · ✅ done (commit) · ⏸ blocked. *Mig*: adds an Alembic revision (one at a time).

## Phase 0: Foundations (left over)

| ID | Step | Deps | Owns | ∥ | Mig | Status |
|---|---|---|---|---|---|---|
| P0.1 | Workflow docs: RULEBOOK, STEPS, STATUS, GOTCHAS, spec chain + SPEC-000 architecture | — | `docs/` | — | | ✅ |
| P0.2 | Finish the `create_agent` "after" eval (39/45 left, pinned `qwen/qwen3.8-27b`, no fallback); record result | — | `backend/evals/results/` | ∥ (Groq quota) | | 🔵 |
| P0.3 | SQLite tuning for the app DB: WAL, `busy_timeout`, `synchronous=NORMAL`, `foreign_keys`; checkpoint DB same pragmas; `PRAGMA optimize` on shutdown; before/after timing | — | `backend/app/db/postgres.py`, `backend/app/ai/checkpointer.py`, tests | ∥ | | ✅ |
| P0.4 | `NOTICE` + `docs/REFERENCES.md` (OpenJarvis modules to port, licenses verified) | — | `NOTICE`, `docs/REFERENCES.md` | ∥ | | ✅ |
| P0.5 | Wire `app/providers` into the agents (`llm.py` → `ResilientChat`; provider order in config; session-only demo key D-30) + eval | P0.2 | `backend/app/ai/llm.py`, `backend/app/providers/`, config | | | ⬜ |
| P0.6 | Refresh non-LLM backend deps to latest stable (FastAPI, SQLAlchemy, Alembic, pydantic, uvicorn, …) + frontend deps; full tests | — | `backend/requirements*.txt`, `frontend/package*.json` | ∥ | | ✅ 4b31ebb |
| P0.7 | Refresh the LangChain/LangGraph stack to latest; pinned before/after eval must not regress | P0.2, P0.5 | `backend/requirements.txt`, agent code fixes | | | ⬜ |

## Phase 1: Desktop shell → installable `setup.exe`

| ID | Step | Deps | Owns | ∥ | Mig | Status |
|---|---|---|---|---|---|---|
| P1.1 | Scaffold `apps/desktop/`: Tauri 2 + React + TS + Vite + Tailwind 4 (latest), design tokens, lint/typecheck/test, `npm run check`, CI job (check + `cargo clippy`) | P0.1 | `apps/desktop/`, `.github/workflows/` | ∥ | | ✅ |
| P1.2 | Shared TS client package `packages/api-client` (types, http with injected URL/token, errors, SSE parser, chat/auth/system/integrations services) + desktop `ApiProvider`/`useApi` | P1.1 | `packages/api-client/`, `apps/desktop/src/lib/api/` | | | ✅ |
| P1.2b | `frontend/` joins the pnpm workspace and uses `api-client` + `chat-ui` + `shared/ui` (delete its `services/`, `types/`, dashboard chat components and `common/ui.ts` copies, then `brand`/tokens from `shared`); Vercel preview build must pass | P1.2 | `frontend/`, `pnpm-workspace.yaml`, root `package.json`, CI frontend job | ∥ | 21f150a | ✅ |
| P1.3 | Sidecar lifecycle (Rust `sidecar.rs`, port of OpenJarvis backend manager): free port, start `agentosd`, wait `/health`, pass token, restart with back-off, kill the process tree on exit; single instance. Backend: unauthenticated `GET /health` (liveness only) | P1.1 | `apps/desktop/src-tauri/src/`, `backend/app/main.py`, `backend/app/cli.py` | | | ✅ |
| P1.4 | Freeze the backend as `agentosd` with PyInstaller (one-dir), build script + smoke test, bundled as a Tauri resource folder (`tauri.sidecar.conf.json`), CI build job; idle 135 MB < 200 MB budget | P1.3 | `backend/packaging/`, `backend/scripts/build_sidecar.py`, `apps/desktop/src-tauri/tauri.sidecar.conf.json` | | | ✅ bad79f6 |
| P1.5 | Global shortcut, tray menu, close-to-tray, autostart toggle (`shortcut.rs`, `tray.rs`) | P1.3 | `apps/desktop/src-tauri/src/` | ∥ with P1.6 | | ✅ 0a9d456 |
| P1.6 | Settings + first-run wizard (CRUD): provider + key → keychain, search folders, telemetry; backend `/settings` (desktop only) writing `config.toml`; secrets never returned | P1.2 | `backend/app/routers/settings.py`, `backend/app/core/settings_store.py`, `apps/desktop/src/features/settings/` | ∥ with P1.5 | | ✅ |
| P1.7 | Desktop chat: thread list CRUD (create/rename/delete), streaming, approval card (Confirm / Reject / Edit), via the shared client | P1.2, P1.3 | `apps/desktop/src/features/chat/` | ∥ with P1.8 | | ✅ |
| P1.8 | Core scheduler (asyncio, job registry, jitter, overlap guard, lifespan start/stop) + `collectors/system` self-contained package (psutil every 30 s, batched writes, 30-day retention) + boundary test | P0.3 | `backend/app/scheduler/`, `backend/app/collectors/`, `backend/app/main.py` (lifespan, minimal), `requirements.txt` (psutil), tests | ∥ with P1.7 | | ✅ |
| P1.9 | Installer: `tauri build` NSIS `setup.exe` with the sidecar; local smoke-test checklist (CI artifact deferred at owner's request) | P1.4, P1.5, P1.6, P1.7 | `apps/desktop/src-tauri/`, `.github/workflows/` | | | ✅ 53be0c3 + ef23ef6 |
| P1.10 | Desktop visual identity (owner request 2026-12-02): ui-ux-pro-max design pass, futuristic theme, animated AI-core orb at the centre of Home (three.js / React Three Fiber, lazy-loaded, paused when hidden, reduced-motion fallback), Motion transitions; restyle existing panels | P1.6 | `apps/desktop/src/`, `packages/shared/src/tokens.css` (desktop layer) | | | ✅ |
| P1.10b | Glass desktop styling, Home shortcuts and startup splash with synthesized chime | P1.10 | `apps/desktop/src/`, `docs/` | | | ✅ 9eafc83 |
| P1.10c | Animated circuit board flyover, glass Home with live widgets and responsive layout | P1.10b | `apps/desktop/`, `docs/` | | | ✅ 1917349 |
| P1.10d | Glass destinations: an animated scene and a live hero header per page, glass cards, empty states, segmented shortcut wheel | P1.10c | `apps/desktop/`, `docs/` | | | ✅ 548fd11 |

## Phase 2: First extensions (built-ins only)

| ID | Step | Deps | Owns | ∥ | Mig | Status |
|---|---|---|---|---|---|---|
| P2.1 | Extension manifest schema (`manifest.json`, pydantic) + loader for `~/.<name>/extensions/<id>/` (pure backend code: needs no shell, so it starts early) | P0.1 | `backend/app/extensions/` (`__init__.py`, `manifest.py`, `loader.py`), `backend/tests/test_extension_manifest.py`, `docs/EXTENSIONS.md` | ∥ | | ✅ |
| P2.2 | MCP runner: stdio MCP client, process supervisor (start/stop/restart, crash isolation), one `uv` env per extension | P2.1 | `backend/app/extensions/runner.py`, `supervisor.py`, `envs.py`, tests, `requirements.txt` (mcp) | ∥ | | ✅ |
| P2.3 | Core gateway for extension tools: `interrupt()` with full preview before any non-read-only call, OTP redaction on all output, per-extension cost recording | P2.2 | `backend/app/extensions/gateway.py` | | | ✅ f0fa905 |
| P2.4 | AI Usage → first extension (same package, MCP server entry, desktop panel) | P2.3 | `extensions/ai-usage/`, `apps/desktop/src/features/usage/` | ∥ with P2.5 | | ✅ 3d1a678 |
| P2.5 | Health extension: rules over collector data (disk/RAM > 90 %, CPU hog, startup apps, battery < 80 %) + Windows platform impls + panel | P2.3, P1.8 | `extensions/health/`, `backend/app/platform/windows.py`, `apps/desktop/src/features/health/` | ∥ with P2.4 | | ✅ 7d43e50 |
| P2.6 | Extensions page (list, enable/disable built-ins, status, logs) | P2.2 | `apps/desktop/src/features/extensions/`, `backend/app/routers/extensions.py` | ∥ | | ✅ 7d43e50 |

## Phase 3: Extension system

| ID | Step | Deps | Owns | ∥ | Mig | Status |
|---|---|---|---|---|---|---|
| P3.1 | Permissions: declared, shown, enforced on core-mediated APIs; secrets only as declared | P2.6 | `backend/app/extensions/permissions.py` | | | ✅ e0012ed |
| P3.2 | Signing: ed25519 publisher signature + sha256, public key shipped with the app | P2.6 | `backend/app/extensions/signing.py` | ∥ | | ✅ 4b92c45 |
| P3.3 | Registry `index.json` + install / uninstall / update (download → verify → unpack → uv env → start) | P3.1, P3.2 | `backend/app/extensions/registry.py` | | | ✅ 7ae5519 |
| P3.4 | Windows code sandbox (Job Objects, low privilege, no network, timeout) → re-enable coder agent on desktop | P1.9 | `backend/app/platform/windows.py`, `backend/app/ai/tools/code_interpreter.py` | ∥ | | ✅ 42398ee |
| P3.5 | Extensions page: install / uninstall flow with permission prompt | P3.3 | `apps/desktop/src/features/extensions/` | | | ✅ e5302e8 |

## Phase 4: Search

| ID | Step | Deps | Owns | ∥ | Mig | Status |
|---|---|---|---|---|---|---|
| P4.1 | Filename index core, all drives: self-contained package, own `search.db`, FTS5 trigram, parallel scan (one worker per drive/root, batched inserts), incremental rescan by mtime, deny-list, query API. No new deps (starts early) | P0.3 | `backend/app/search/`, `backend/tests/test_search_index.py`, `docs/SEARCH.md` | ∥ | | ✅ |
| P4.1b | Live updates (`watchdog`) + scheduled rescan job | P4.1, P1.8 | `backend/app/search/watch.py`, scheduler job | | | ✅ f5ae5c6 |
| P4.1c | CODING_RULES pass on `app/search` (after P4.1b, same files): `scan(full=)` flag → `full_scan()`, options dataclasses for > 4 params, `slots=True` value objects, units in names (`query_budget_s`) | P4.1b | `backend/app/search/`, its tests, SEARCH.md | | | ✅ 77b78bd |
| P4.2 | Content extraction + chunking for chosen folders (PDF, DOCX, PPTX, XLSX, TXT, MD, code) in worker processes, content-hash cache | P4.1 | `backend/app/search/extract/` | | | ✅ 21b4962 |
| P4.3 | Local embeddings + hybrid BM25 + vector + RRF (+ reranker), embedding cache | P4.2 | `backend/search/rank/` | | | ✅ 7d43e50 |
| P4.4 | Plain-language query → filters (LLM via core; plain search without a key) | P4.3, P0.5 | `backend/app/search/nlq.py` (rules), `app/core/search_understanding.py` (model on Enter via `llm.ask_json` until P0.5, D-55) | | | ✅ |
| P4.5 | Search extension + instant results UI (debounced, virtualized, open/reveal file) | P4.3, P2.3 | `extensions/search/`, `apps/desktop/src/features/search/` | | | ✅ 33d1485 |
| P4.6 | Search eval set (30–50 queries), target top-5 ≥ 80 % | P4.5 | `backend/evals/search/` | ∥ | | ✅ 4ca2e8a |

## Phase 5: Mail suite

| ID | Step | Deps | Owns | ∥ | Mig | Status |
|---|---|---|---|---|---|---|
| P5.1 | Google tokens → keychain in desktop mode (server mode unchanged) | P2.3 | `backend/app/ai/tools/google_auth.py` | | ✔ | ✅ 4ca2e8a |
| P5.1b | Desktop Google sign-in: installed-app OAuth (PKCE, loopback callback), Settings → Google Connect / Disconnect | P5.1 | `backend/app/core/google_desktop_auth.py`, `backend/app/routers/google_desktop.py`, `apps/desktop/src/features/settings/GoogleSection.tsx` | | | ✅ 4ca2e8a |
| P5.2a | Mail digest by Gmail labels (codes redacted), OTP card (`/mail/codes`, desktop UI only, auto-hide), host API `gmail/digest`, `mail` built-in, Mail panel | P5.1b, P5.4b | `backend/app/core/mail_digest.py`, `backend/app/routers/mail.py`, `extensions/mail/`, `apps/desktop/src/features/mail/` | | | ✅ f68982d |
| P5.2b | Mail LLM part: Important vs FYI for uncategorised mail, written past-day summary, classification accuracy in README | P5.2a | `backend/app/core/mail_digest.py`, `extensions/mail/` | | | ✅ 709f402 |
| P5.3 | Watches: table, create via chat / suggested, `history.list` polling job, classify, notify, 7-day follow-up draft via HITL | P5.2 | `extensions/watches/` | | ✔ | ✅ |
| P5.4a | Calendar agenda in the core: today / tomorrow, free slots; `GET /calendar/agenda`; desktop Calendar panel | P5.1b | `backend/app/core/calendar_agenda.py`, `backend/app/routers/calendar.py`, `apps/desktop/src/features/calendar/` | | | ✅ 4c8e707 |
| P5.4b | Extension → core host API with `require(ext, permission)` (Gmail, Calendar); `calendar` built-in extension over it | P5.4a | `backend/app/extensions/`, `extensions/calendar/` | | | ✅ cc3345f |

## Phase 6: Interface + daily use

| ID | Step | Deps | Owns | ∥ | Mig | Status |
|---|---|---|---|---|---|---|
| P6.1 | Radial menu at the cursor (hotkey), slices registered by extensions | P2.6 | `apps/desktop/src/features/radial/`, `src-tauri/src/overlay.rs` | ∥ | ✔ | ✅ |
| P6.2 | Overlay window + minimized orb | P6.1 | `apps/desktop/src/features/orb/`, `src-tauri/src/orb.rs` (one window: orb ⇄ quick chat, D-54) | | ✔ | ✅ |
| P6.3 | Command palette + fast commands without AI (open app, math); in-app Ctrl+K first, P6.1 adds the global hotkey | P1.4 | `apps/desktop/src/features/palette/`, `backend/app/fast/` | ∥ | | ✅ 4ca2e8a |
| P6.4 | App Usage: foreground-window collector (5 s, title hashed) + extension + panel | P1.8, P2.3 | `backend/app/collectors/app_usage.py`, `extensions/app-usage/` | ∥ | | ✅ 4ca2e8a |
| P6.5 | Morning Brief: cached card < 3 s, LLM summary streams after | P2.5, P5.2 | `core/morning_brief.py` + `features/brief/` (core, not an extension: it reads core services) | | ✔ | ✅ 5ebd4c7 |

## Phase 7: Release v1.0

| ID | Step | Deps | Owns | ∥ | Mig | Status |
|---|---|---|---|---|---|---|
| P7.1 | Auto-update (Tauri updater, signed `latest.json`) | P1.9 | `src-tauri/` | ∥ | | ✅ 27413a1 (key + by-hand update: owner) |
| P7.2 | `wipe` (data + shell WebView data + keychain entries) | P1.9 | `backend/app/wipe.py`, `backend/app/cli.py` | ∥ | | ✅ 4ca2e8a |
| P7.2b | Uninstaller "delete my data" option runs `agentosd wipe --yes` (NSIS `installerHooks`); checked by hand with an installer build | P7.2 | `apps/desktop/src-tauri/windows/hooks.nsh`, `tauri.conf.json` | ∥ | | ✅ 15f9132 (by-hand uninstall: owner) |
| P7.3 | `doctor` diagnostics | P1.9 | `backend/app/doctor.py` | ∥ | | ✅ 4ca2e8a |
| P7.4a | Launch prep: rename inventory (`scripts/brand_places.py` + test), shell `DISPLAY_NAME`, v1.0 README + CONTRIBUTING | P7.3 | `backend/scripts/brand_places.py`, `README.md` | | | ✅ |
| P7.4b | Rename (D-31) with the owner's name + README eval numbers + demo | all, owner's name | repo-wide (checklist: `python scripts/brand_places.py`) | | | ⬜ owner |
