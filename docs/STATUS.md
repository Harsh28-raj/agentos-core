# Status (live)

Update this file in the same commit as every step. Plan: [STEPS.md](STEPS.md) · rules: [RULEBOOK.md](RULEBOOK.md) ·
lessons: [GOTCHAS.md](GOTCHAS.md) · what we build: [FINAL_PLAN.md](FINAL_PLAN.md).

**Updated:** 2026-12-06 · **Integration branch:** `build/desktop-v1` (based on `feat/create-agent`, which is
`origin/main` + the unpushed `create_agent` migration a0a4f4a) · **Phase:** 0 → 1

## Now

| Session | Step | Branch / worktree | Started |
|---|---|---|---|
| main session (orchestrator) | P1.7/P1.5 ✅ → next P1.2b (frontend onto chat-ui/api-client) | `build/desktop-v1` in `e:\agentos-core` | 2026-12-02 |

## Claims (parallel sessions write a row here, commit + push, before starting)

| Step | Session name | Worktree | Claimed |
|---|---|---|---|

## Hand-off (next session starts here)

State on 2026-12-06: **27 of 50 steps done** (P1.9, P2.4, P2.5, P4.3, P2.6, P4.5, P3.2, P3.1 finished today). Pushed up to 4b92c45
(P3.2); later commits may be local only (pushes are batched) (pushes are batched to save CI minutes); check `git log origin/build/desktop-v1..` for unpushed commits. Codex and Claude both work on this repo: one agent per step, never two on the same worktree.

1. **P1.9 is done**: installer built, installed, tray → Quit stops shell + backend (after fixing a Quit deadlock,
   GOTCHAS), uninstall keeps `~\.agentos`. The NSIS license review (item 3) is still open before shipping.
   **P2.4 is done**: `extensions/ai-usage` is the first built-in; built-ins run on the core runtime (D-46: no `uv` in
   the installer), extensions start on first use (idle RAM 179 MB), desktop AI Usage panel.
   **P2.5 is done**: `app/health` rules + Windows startup apps / battery health + `health` built-in + Health panel.
   **P4.3 is done**: `app/search/rank` content index + Ollama embeddings + BM25/RRF hybrid; `content-index` job over
   `search_folders` (`app/core/content_search.py`, `app.state.content_search`). No search API/UI yet (P4.5).
   **P2.6 is done**: Extensions page (list, on/off saved in `config.toml`, restart, log tail, load problems).
   **P4.5 is done**: filename index wired (all drives, watcher, first scan, rescan job), `/api/v1/search/*`,
   `search` built-in, Search panel. Check Open / Show in folder once by hand in the installed app.
   **P3.1 is done**: permissions shown + `require()` check, declared secrets from the keychain, set on the page.
   **P3.2 is done**: release signing + `ext-keygen` / `ext-sign`. **Owner action:** create the real publisher key
   (`agentos ext-keygen`, keep it offline) and add its public key to `app/extensions/trusted_keys.json`.
2. **Next steps, in order** (each in its own worktree, claim first):
   - **P1.2b** web `frontend/` onto `api-client` + `chat-ui` + `shared/ui` (Vercel preview check).
   - **P0.6** non-LLM dependency refresh (any time, alone: touches `requirements.txt`).
   - **P4.4** plain-language filters (needs P0.5) and **P4.6** search eval set (30–50 queries, top-5 ≥ 80 %).
3. **Owner decisions pending** (see "Needs owner review" below): Groq quota for P0.2; licenses (PyInstaller,
   pywin32, NSIS, the `lxml` refusal); D-45 (only built-in extensions may skip approval for read-only tools; cost per
   extension = call accounting until extensions can use the model); CI test matrix 3.13 → 3.11 (D-43).
4. **Not wired yet (by design):** `uv` for user extensions and the registry install flow (P3.3; built-ins don't
   need it, D-46); P3.3 also needs the real publisher key (P3.2 owner action).
5. **Owner decided not to reuse Open Vetta** (Apache-2.0, Electron/TS): at most a design reference for P3.1/P3.3.

## Ready to start now (deps met)

P1.2b frontend on pnpm + api-client · P0.6 non-LLM dependency refresh (P1.8 pushed:
`requirements.txt` is free).

## Blocked

| Step | Why | Unblocks when |
|---|---|---|
| P0.2 `create_agent` "after" eval | Groq daily quota; 6/45 done, resume with `python -m evals.run_evals --run after --pin-primary` from `backend/` (state in untracked `evals/results/after.json`) | The owner allows quota use; same model per case as the baseline (44/45) |
| P0.5, P0.7 | Need P0.2 | — |

## Needs owner review before `build/desktop-v1` is merged into `main`

- a0a4f4a `create_agent` migration (D-38): merge only if the P0.2 eval shows no regression vs baseline 44/45.
- P4.2: `lxml` (LGPL iconv) and `et-xmlfile` (Python license) were refused for Office parsing; a standard-library
  reader is used instead. Confirm, or allow one of them, if richer Word/PowerPoint extraction is wanted.
- Licenses (P0.4, [REFERENCES.md](REFERENCES.md) red flags 4–5): confirm PyInstaller (GPL-2.0+ with Bootloader
  Exception, build tool only) and pywin32 (BSD-3-style file, "PSF" on PyPI) as allowed; log as a decision.
- NSIS 3.13 uses zlib/libpng and an LZMA module under CPL 1.0 with a linking exception; neither appears on the
  explicit dependency allow-list. Review before shipping the P1.9 installer (REFERENCES.md).

## Done log

| Date | Step | Commit | Note |
|---|---|---|---|
| 2026-12-06 | P3.1 | HASH | Extension permissions and secrets: plain-language permissions + Full trust on the Extensions page, `require()` for core-mediated APIs, declared secrets from per-extension keychain entries (`ext.<id>.<NAME>`) set from the page (`PUT/DELETE /extensions/{id}/secrets/{name}`, restart to apply) |
| 2026-12-06 | P3.2 | 4b92c45 | Extension signing: ed25519 over the canonical `{format, id, version, publisher, sha256}` statement, verified only against shipped `trusted_keys.json` (empty: fail closed until the owner adds the real key), then the zip's sha256; `agentos ext-keygen` / `ext-sign`; D-47 |
| 2026-12-06 | P4.5 | 33d1485 | Search in the app: `app/core/file_search.py` (all fixed drives, watcher, first scan, `search.rescan` job), `routers/search.py` (files, content with `keyword_only`, status, open/reveal that never runs programs or opens deny-listed paths), `Platform.open_path/reveal_path` (Windows), `search` core-runtime built-in (`search_files`, `search_content`), api-client `search` service, desktop Search panel (debounced, Files/Contents) |
| 2026-12-06 | P2.6 | 7d43e50 | Extensions page: `disabled_extensions` setting, `ExtensionHost.overview/set_enabled/restart/logs` (`views.ExtensionView`), `routers/extensions.py` (list, PUT enabled, POST restart, GET logs; desktop only), api-client `extensions` service, desktop Extensions panel; verified with the real built-ins. Same commit as P2.5 + P4.3 |
| 2026-12-06 | P4.3 | 7d43e50 | Content search: `app/search/rank` (`content.db` with FTS5 BM25 + embedding cache by text hash + model, Ollama `nomic-embed-text` embedder that degrades to keyword-only, RRF k = 60 ported from OpenJarvis, bounded indexer 500 files / 600 s), `content-index` job every 30 min over `search_folders`, env `OLLAMA_BASE_URL` / `EMBEDDING_MODEL`; hybrid search 152 ms over 20k chunks × 768-d. Same commit as P2.5 (shared `main.py`) |
| 2026-12-06 | P2.5 | 7d43e50 | Health: self-contained `app/health` rules (disk/RAM ≥ 90 %, CPU hog ≥ 25 % for 5 min, > 8 startup apps, battery < 80 %), `HealthSources` glue (30 min of collector data, OS facts cached 10 min, no config import), Windows `startup_apps()` + `battery_health()` (powercfg), `GET /api/v1/health/report`, `health` core-runtime built-in (`health_report`), desktop Health panel |
| 2026-12-06 | P2.4 | 3d1a678 | AI Usage = first built-in extension: `runtime: core` built-ins (D-46: core interpreter, `agentosd ext-run` when frozen, non-secret JSON context, no `uv`), MCP tools `usage_summary`/`usage_waste` (read-only, same JSON as the API), `usage-refresh` job (10 min), extensions start on first use (tree idle RAM 281 → 179 MB), bundle ships `extensions/`, desktop AI Usage panel; full suite 675 passed on 3.11 |
| 2026-12-06 | P1.9 | 53be0c3 + ef23ef6 | NSIS installer 65.53 MiB with the one-dir sidecar; installed app: `/health` 200 (39.6 s first start, loaded machine), close-to-tray, tray menu; tray → Quit deadlock fixed (tray label update queued on the main thread), then Quit stops both processes in < 3 s; silent uninstall keeps `~\.agentos`; no installer CI job (owner) |
| 2026-12-05 | P2.3 | f0fa905 | Extension gateway: approval with a full preview unless built-in + declared read-only (D-45), edit = `arguments_json` only, OTP-redacted output, per-extension call accounting; host in the lifespan (desktop only, `EXTENSIONS_ENABLED`), `extensions_agent` (router prompt unchanged without it); chat API pause → approve → one call verified; approval card support |
| 2026-12-05 | P4.2 | 21b4962 | Content extraction: authorized bounded reads of chosen folders, text/PDF/DOCX/PPTX/XLSX in spawned workers with a hard 30 s timeout and a 768 MiB Job Object / `RLIMIT_AS` cap (1 GiB runaway stopped by a 256 MiB cap in tests), silenced parser diagnostics, content-hash SQLite cache, source-offset chunks; no new dependency (`lxml` refused: LGPL); 140 search tests passed, 2 skipped |
| 2026-12-05 | P4.1c | 77b78bd | `app/search` CODING_RULES pass: `full_scan()` replaces `scan(full=)`, `IndexOptions`/`IndexEnvironment`/`SearchFilters`/`QueryOptions`, slotted value objects, `query_budget_s`; 53 search tests passed, 1 skipped; behaviour unchanged |
| 2026-12-02 | P1.5 | 0a9d456 | Global `Ctrl+Shift+Space`, status-aware tray, close-to-tray, native launch-at-login and typed IPC; 20 Rust tests + Clippy + desktop check green |
| 2026-12-02 | P1.4 | bad79f6 | `agentosd` PyInstaller one-dir on Python 3.11 (numpy → 2.4.6): 140 MB / 966 files (262 MB before dropping 110 MB of Google discovery docs + Postgres/Redis), `/health` 2.0 s warm / 2.9 s first run on a quiet machine, idle 135 MB private; one-file rejected (slower under the same load, leaves `%TEMP%` orphans when killed); shell → bundled sidecar → kill verified; CI `sidecar` job |
| 2026-12-02 | P1.7 | e113642 | Desktop chat: `packages/chat-ui` (model, `useChatSession`, ApprovalCard/Markdown/ThreadSidebar/Composer) + `features/chat`; 9 + 28 tests |
| 2026-12-02 | P4.1b | f5ae5c6 | watchdog 7.1.1 live updates + `RescanJob` (6 h incremental, weekly full); event→row p50 1.5 s → 0.74 s (emitter timeout 0.2 s); 13 tests |
| 2026-12-02 | P1.10 | 8eb077b | Futuristic dark identity, three.js AI core + HUD rings, Motion transitions; Playwright no-lag budget (render p95 0.6 ms) |
| 2026-12-02 | P4.1 | 04f9d76 | `app/search` filename index: own `search.db`, FTS5 trigram on names, thread per root + one batched writer, incremental rescan (unchanged 2,481-folder tree: 1.0 s, 0 writes), deny-list, tiered ranking with a 40 ms budget; query p95 44.9 ms on 1M realistic rows, 41.7 ms on a real drive (343k rows, scan 11.8k entries/s); worst case 54 ms budget-bounded |
| 2026-12-02 | P1.6b | 870f491 | Desktop settings panel + first-run wizard + gate; native folder picker (tauri-plugin-dialog 2.9.0); 18 UI tests |
| 2026-12-02 | P2.2 | 244e12f | MCP runner (`mcp==2.3.0` SDK, MIT) + supervisor + per-extension `uv` envs; spec SPEC-P2.2; 34 tests (real stdio round-trips) |
| 2026-12-02 | P1.6a | 3f55fd2 | Settings API (config.toml + keychain), desktop only; api-client settings service; full suite 433 passed |
| 2026-12-02 | P1.2 | 8a53a0d | `packages/api-client` (8 tests) + desktop `ApiProvider`/`useApi`; frontend switch split out as P1.2b |
| 2026-12-02 | P1.3 | 2963e7e | Sidecar supervisor: handshake + /health, back-off restarts, Job Object; shell kill → backend gone < 1 s |
| 2026-12-02 | P1.8 | 31b1952 | Core scheduler + collectors (`collectors.db`): system every 30 s, top processes every 5 min (D-40), 30-day retention; `SCHEDULER_ENABLED` (desktop on, server off); psutil 7.2.2 |
| 2026-12-02 | P0.4 | e9814f3 | NOTICE + REFERENCES.md: OpenJarvis reuse map by step, 40+ deps license-verified; red flags: PyMuPDF AGPL, libjob LGPL, keyring v4 API |
| 2026-12-02 | P2.1 | 5ae606a | Extension manifest schema + loader, docs/EXTENSIONS.md; 73 tests |
| 2026-12-02 | P1.1 | eec64d8 | `apps/desktop` Tauri 2.13 + React 19.3 + Vite 8.4 + Tailwind 4.3, pnpm workspace, TS 7 typecheck, CI jobs |
| 2026-12-02 | P0.3 | eaf72d7 | SQLite pragmas on every connection; 500 commits + reader 5.1 s → 0.24 s |
| 2026-12-02 | P0.1 | 2452a3b | RULEBOOK, STEPS, STATUS, GOTCHAS, specs chain, SPEC-000 |
