# Status (live)

Update this file in the same commit as every step. Plan: [STEPS.md](STEPS.md) · rules: [RULEBOOK.md](RULEBOOK.md) ·
lessons: [GOTCHAS.md](GOTCHAS.md) · what we build: [FINAL_PLAN.md](FINAL_PLAN.md).

**Updated:** 2026-12-02 · **Integration branch:** `build/desktop-v1` (based on `feat/create-agent`, which is
`origin/main` + the unpushed `create_agent` migration a0a4f4a) · **Phase:** 0 → 1

## Now

| Session | Step | Branch / worktree | Started |
|---|---|---|---|
| main session (orchestrator) | P1.7/P1.5 ✅ → next P1.2b (frontend onto chat-ui/api-client) | `build/desktop-v1` in `e:\agentos-core` | 2026-12-02 |

## Claims (parallel sessions write a row here, commit + push, before starting)

| Step | Session name | Worktree | Claimed |
|---|---|---|---|

## Hand-off (next session starts here)

1. **CI:** the first full run with the desktop jobs is for 8eb077b. Check `gh run list --branch build/desktop-v1` and
   fix anything red first (likely suspects: Playwright on Linux CI, `pnpm install --frozen-lockfile` with the
   `minimumReleaseAgeExclude` list).
2. **P1.7 done:** desktop chat on the shared `packages/chat-ui`. The web `frontend/` still has its own copies until
   P1.2b moves it onto `api-client` + `chat-ui` + `shared/ui`.
3. **Search:** P4.2 is done: `ContentExtractor` (chosen folders → isolated workers → cached text → chunks), not wired
   into the app yet. Next: P4.3 stores and ranks the chunks (embeddings + BM25 + RRF) and owns the wiring.
3b. **Extensions:** P2.3 is done: gateway + host + `extensions_agent` (desktop mode). Next: P2.4 / P2.5 build the first
   built-ins in `extensions/` (they also decide how the installer bundles `extensions/` and `uv`), P2.6 the page.
4. **After P1.7/P1.5:** P1.2b (frontend onto pnpm + api-client + chat-ui, with a Vercel preview check), P1.9 installer (P1.4 sidecar is done: build it with `backend/scripts/build_sidecar.py`, bundle with
   `tauri build --config src-tauri/tauri.sidecar.conf.json`, DESKTOP.md).
5. **P1.4 follow-ups (outside P1.4's owned paths):** (a) desktop mode leaves `UPLOAD_DIR` at its server default
   (`<code>/uploads`), which in the frozen app is inside `agentosd/_internal/` (read-only under Program Files):
   `app/core/desktop.apply()` should default it to `<data root>/uploads` (SPEC-000) before P1.9. (b) `pyproject.toml`
   package-data lists `pricing.json` under `app.core`, but the file is `app/usage/pricing.json`: a non-editable
   `pip install` misses it. (c) Owner call: move the CI test matrix from 3.13 to 3.11 (D-43).
6. The P0.2 eval still waits for Groq quota.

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

## Done log

| Date | Step | Commit | Note |
|---|---|---|---|
| 2026-12-05 | P2.3 | this commit | Extension gateway: approval with a full preview unless built-in + declared read-only (D-45), edit = `arguments_json` only, OTP-redacted output, per-extension call accounting; host in the lifespan (desktop only, `EXTENSIONS_ENABLED`), `extensions_agent` (router prompt unchanged without it); chat API pause → approve → one call verified; approval card support |
| 2026-12-05 | P4.2 | this commit | Content extraction: authorized bounded reads of chosen folders, text/PDF/DOCX/PPTX/XLSX in spawned workers with a hard 30 s timeout and a 768 MiB Job Object / `RLIMIT_AS` cap (1 GiB runaway stopped by a 256 MiB cap in tests), silenced parser diagnostics, content-hash SQLite cache, source-offset chunks; no new dependency (`lxml` refused: LGPL); 140 search tests passed, 2 skipped |
| 2026-12-05 | P4.1c | this commit | `app/search` CODING_RULES pass: `full_scan()` replaces `scan(full=)`, `IndexOptions`/`IndexEnvironment`/`SearchFilters`/`QueryOptions`, slotted value objects, `query_budget_s`; 53 search tests passed, 1 skipped; behaviour unchanged |
| 2026-12-02 | P1.5 | this commit | Global `Ctrl+Shift+Space`, status-aware tray, close-to-tray, native launch-at-login and typed IPC; 20 Rust tests + Clippy + desktop check green |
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
