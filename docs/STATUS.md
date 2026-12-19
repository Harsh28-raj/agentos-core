# Status (live)

Update this file in the same commit as every step. Plan: [STEPS.md](STEPS.md) · rules: [RULEBOOK.md](RULEBOOK.md) ·
lessons: [GOTCHAS.md](GOTCHAS.md) · what we build: [FINAL_PLAN.md](FINAL_PLAN.md).

**Updated:** 2026-12-18 · **Integration branch:** `build/desktop-v1` (based on `feat/create-agent`, which is
`origin/main` + the unpushed `create_agent` migration a0a4f4a) · **Phase:** 0 → 1

## Now

| Session | Step | Branch / worktree | Started |
|---|---|---|---|
| main session (orchestrator) | P1.7/P1.5 ✅ → next P1.2b (frontend onto chat-ui/api-client) | `build/desktop-v1` in `e:\agentos-core` | 2026-12-02 |

## Claims (parallel sessions write a row here, commit + push, before starting)

| Step | Session name | Worktree | Claimed |
|---|---|---|---|
| P0.2 rerun of the 8 (owner moved it to Chat B; runs after ~15:30 IST 2026-12-08, fresh Groq quota) | Claude Chat B | `e:\agentos-wt\P0.2` (`step/P0.2`) | 2026-12-07 |
| P0.5 → P0.7 (chain, waits for the P0.2 rerun) | Claude agentos-core-33 | `e:\agentos-wt\P0.5` (`step/P0.5`) | 2026-12-07 |

## Hand-off (next session starts here)

P1.10d: Every destination other than Home has its own animated scene (crossfades on navigation, still under reduced motion, paused while hidden), a shared hero header with live figures from the page's own queries, glass cards that arrive in a short stagger, and empty states with a next step (SPEC-P1.10d). Ctrl+Shift+Space opens the segmented glass shortcut wheel. Shared pieces are in `apps/desktop/src/components/` (DESKTOP.md). No icons on card titles or stat tiles (owner, 2026-12-18).

P1.10c: Processor flyover intro and a glass Home with live, configurable cards that scales with the window (SPEC-P1.10c). The app always opens on Home, where a card previews the Brief. Visuals run at the display's refresh rate on the dedicated GPU when there is one (`src-tauri/src/gpu.rs`). A concept for a second Home ("Orbital day", a 24-hour dial around the core; mockup with sample data: [image](concepts/orbital-day.png), [animated page](concepts/orbital-day.html)) waits for the owner's decision.

P1.10b: Skippable 2.5-second startup splash with a chime, and Settings → Appearance to turn either off. Autoplay policy may block the chime; reduced motion disables motion and sound.

State on 2026-12-07: **51 of 55 steps done** (P7.4a, P4.4, P6.2, P6.1, P0.6, P6.5, P7.1, P7.2b, P3.4, P3.5, P3.3, P5.3, P5.2b, P5.2a, P1.2b, P1.9, P2.4, P2.5, P4.3, P2.6, P4.5, P3.2, P3.1, P6.4, P7.3, P7.2, P4.6,
P5.1, P6.3, P5.1b finished today; P7.2b, P5.1b and P7.4a/b split off). Pushes are batched to save CI minutes; check
`git log origin/build/desktop-v1..` for unpushed commits. Codex and Claude both work on this repo: one agent per step,
never two on the same worktree. **Tests: run only the changed / related test files, never the full backend suite
(1.5-2 h here) for a step; CI runs everything on push (owner, 2026-12-06).**

0. **START HERE: every step that needs no owner input is done.** Left: **P7.4b** (rename with the owner's name,
   final eval numbers, demo; checklist `python backend/scripts/brand_places.py`, SPEC-P7.4) and P0.2 rerun → P0.5 →
   P0.7 (P0.2 rerun: Chat B; P0.5 → P0.7: agentos-core-33; Groq quota). P7.4a (launch prep) is the commit after 8cf9c8c; P4.4 8e75347;
   P6.2 2fb6201; P6.1 c928edc. P6.1 / P6.2 need an owner by-hand check (SPEC-P6.1 / SPEC-P6.2 Results): never pop
   windows or automate the tray on the owner's machine. The Mail suite is done (P5.2a f68982d, P5.2b 709f402, P5.3
   6b5322b, P6.5 5ebd4c7); P0.6 4b31ebb (follow-ups: `motion` 15, TypeScript 7 once typescript-eslint allows it).
   - P7.4a: `backend/scripts/brand_places.py` (+ `tests/test_brand_places.py`): every tracked file outside
     `backend/app` holding the name, with what a rename does (brand / build / stored / repo / prose); a new unlisted
     one fails the test. Shell strings read `brand::DISPLAY_NAME`. README rewritten for the v1.0 desktop app (agent
     eval table between `<!-- eval-numbers -->` markers for P0.2 / P0.7); CONTRIBUTING has the pnpm / desktop setup.
   - P4.4: `app/search/nlq.py` (rules: type words, extensions, time phrases → `SearchIntent`; strict check of a
     model answer), `app/core/search_understanding.py` (model only on Enter via `llm.ask_json`, cached; failures
     keep the rules, D-55), `query.py` `modified_before` + filters-only newest-first listing, `GET /search/understand`,
     `/search/files` `exts` / `after` / `before` / empty `q`; desktop Search → Files chips, Enter → model ("AI"),
     "Search the exact text". When P0.5 lands, `ask_json`'s provider changes underneath; nothing here.
   - P6.2: `src-tauri/src/orb.rs` (window `orb`: 88 px orb shown when main hides / minimizes, grows into a 400 × 560
     quick chat toward the screen centre; `geometry.rs` shared with the radial menu), `capabilities/orb.json`,
     `features/orb/` (OrbButton, QuickChat with the shared `features/chat/ChatTranscript`, Settings → Floating
     orb), `lib/useShellEvent`; chat-ui fix: an early send is no longer wiped by a late history load.
   - P6.1: hotkey → `overlay::toggle_radial` (window `radial`, transparent, at the pointer inside the monitor, hides
     on focus loss); `radial_choose` → main window opens the panel (`radial://open`); `features/radial/` (8 slices,
     extensions with `ui.slot: "radial"` first as labels + chat draft, D-53); `capabilities/radial.json`
     `core:default` only; `/extensions` items carry `ui_slot`; `lib/chatDraft.onChatDraft`.
   - P6.5 Morning Brief: `core/morning_brief.py` (`MorningBrief.card`: sources in threads, 2 s budget, slow ones
     `pending` and finished in the background, ok sections cached per user and day, errors not cached; `summary`
     streams `llm.stream_text` over the ok sections only, cached per card fingerprint), `core/brief_sources.py`
     (calendar, mail, usage, health, watches adapters), `core/brief_jobs.py` (`brief-warm` 15 min),
     `GET /brief` + `GET /brief/summary` (SSE text / done / error), desktop Brief panel (opens first on the day's
     first app open, `features/brief/firstOfDay.ts`).
   - P5.3: Watches = core (`watches.py`, `watch_store.py`, `notification_store.py`, `watch_gmail.py`,
     `watch_service.py`, job `watch-poll` 5 min, migration 0005) + `/watches`, `/notifications` + `watches`
     built-in (chat tools; writes only inside an approved call, D-52) + desktop Watches panel and toasts.
   - P5.2b: `core/mail_triage.py`, `core/ttl_cache.py`, `llm.ask_json`, `/mail/triage`; eval 97.5 %.
   - Tests: run only the changed / related files (owner rule), never the full suite. Never commit
     `backend/evals/results/after.json` / `after.md`. A complete Python 3.11 env: `..\agentos-wt\P2.3\backend\.venv`.
   - Owner actions: create a Google Cloud "Desktop app" OAuth client (`google_client_id` in `config.toml`, secret in
     Settings → "Google client secret"), restart, Connect once, then open Brief / Mail / Watches / Calendar; install
     Ollama + `ollama pull nomic-embed-text`, then `python -m evals.search.run --ollama --out evals/results/search.md`;
     check Screen time / Search Open / Calendar / `agentosd doctor` in a rebuilt installer.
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
   **P6.3 is done**: Ctrl+K command palette + `app/fast` (math, Start Menu apps by id, panels, hand-off to Chat).
   **P5.1 is done**: Google tokens in the keychain on desktop (`app/core/google_tokens.py`), server unchanged.
   **P5.1b is done**: desktop OAuth flow (loopback + PKCE); P5.2 / P5.4 (Mail, Calendar extensions) can start.
   **P4.6 is done**: search eval, 98 % top-5 keyword-only (`evals/results/search.md`); the 5 meaning cases need
   Ollama (owner: install it, `ollama pull nomic-embed-text`, rerun with `--ollama`).
   **P7.3 is done**: `agentos doctor [--json]` (10 checks, no daemon needed, paste-safe output).
   **P7.2 is done**: `agentos wipe` (data folder, shell WebView data, keychain entries; refuses while the app runs).
   The uninstaller option that calls it is **P7.2b** (needs an installer build and a by-hand uninstall).
   **P6.4 is done**: App Usage collector (5 s, titles only as keyed hashes, idle excluded) + `app-usage` built-in +
   Screen time panel. Check it once in the installed app after rebuilding the sidecar.
   **P1.2b is done**: web `frontend/` is a pnpm workspace member on `api-client` / `chat-ui` / `shared` (its copies
   deleted); Vercel pins its install in `frontend/vercel.json`; Docker builds from the repo root. JS bundle trimming
   (gzip 101.7 → 112.5 kB) deferred by the owner.
   **P3.2 is done**: release signing + `ext-keygen` / `ext-sign`. **Owner action:** create the real publisher key
   (`agentos ext-keygen`, keep it offline) and add its public key to `app/extensions/trusted_keys.json`.
2. **Next steps, in order** (each in its own worktree, claim first):
   - **P7.4b** rename + eval numbers + demo, once the owner picks the name; P0.2 → P0.5 / P0.7 when the quota allows.
3. **Owner decisions pending** (see "Needs owner review" below): Groq quota for P0.2; licenses (PyInstaller,
   pywin32, NSIS, the `lxml` refusal); D-45 (only built-in extensions may skip approval for read-only tools; cost per
   extension = call accounting until extensions can use the model); CI test matrix 3.13 → 3.11 (D-43).
4. **P3.4 is done** (Windows code sandbox, D-50). Owner notes: (a) while prototyping, the sandbox once granted
   `ALL APPLICATION PACKAGES` read on the owner's Python311 install; that was fully reverted (87,655 files) and the
   code now uses its own stdlib-only copy. (b) Try the coder agent once in a rebuilt installer (frozen path
   `agentosd code-run`).
   **P7.1 is done in code** (auto-update, D-51). **Owner:** create the signing key and publish releases exactly as in
   [DESKTOP.md "Releases and updates"](DESKTOP.md#releases-and-updates-spec-p71-d-51) (key generation, where to keep
   it, the build command with the two env vars, `latest.json`, `gh release create`). Until the public key is in
   `tauri.updater.conf.json`, no build can update. GitHub serves `releases/latest/download` without sign-in only for
   a public repo. By hand once: install a signed 0.1.x, publish 0.2.0, update from Settings → Updates.
   **P7.2b is done in code** (uninstall "Delete the application data" → `agentosd wipe --yes`, also deletes the
   code sandbox profile). **Owner: check it by hand** (nothing of value in the test data; the app pops windows):
   1. From the repo root: build the sidecar (`cd backend` then `.venv-sidecar\Scripts\python scripts/build_sidecar.py`,
      see DESKTOP.md), then `pnpm --filter desktop tauri build --bundles nsis --config src-tauri/tauri.sidecar.conf.json`.
   2. Run `apps/desktop/src-tauri/target/release/bundle/nsis/AgentOS_0.1.0_x64-setup.exe`, start the app, send one
      chat message, set any API key in Settings, ask the coder agent to run `print(6*7)` and approve it.
   3. Quit from the tray. Settings → Apps → AgentOS → Uninstall, leave "Delete the application data" **unticked**.
      Expect: `%USERPROFILE%\.agentos` still there; `cmdkey /list | findstr agentos` still lists entries.
   4. Install again, start the app and leave it **running**. Uninstall with the box **ticked**. Expect: it asks to
      close AgentOS first; the details list shows "Deleting AgentOS data (agentosd wipe)..." and `removed:` lines.
      Then: no `%USERPROFILE%\.agentos`, no `%LOCALAPPDATA%\dev.agentos.desktop` / `%APPDATA%\dev.agentos.desktop`,
      `cmdkey /list | findstr agentos` empty, no `%LOCALAPPDATA%\Packages\agentos.code-sandbox`.
   5. Report the result here (and any line the details list showed as "could not").
   **P3.3 is done** (registry install / update / uninstall API). Still open: the installer does not ship `uv.exe`
   (`envs.default_uv()` looks next to `agentosd`, then PATH; without it a Python extension install answers 503), the
   `<name>-extensions` registry repo does not exist yet, and nothing verifies until the owner adds the real publisher
   key (P3.2 owner action).
5. **Owner decided not to reuse Open Vetta** (Apache-2.0, Electron/TS): at most a design reference for P3.1/P3.3.

## Ready to start now (deps met)

Nothing without the owner: P7.4b needs the product name (and the final eval run, the demo video).

## Blocked

| Step | Why | Unblocks when |
|---|---|---|
| P0.2 `create_agent` "after" eval | **Run complete 2026-12-07: 36/45** vs baseline 44/45, same pinned `qwen/qwen3.8-27b`. `inject-doc` fails in both. The other 8 (`calc-percent`, `calc-expression`, `web-news`, `web-current`, `vision-describe`, `gmail-summary`, `gmail-newsletter`, `multi-recall-calc`) all failed the same way: Groq rejected the model's tool call (HTTP 400 `tool call validation failed`: a garbled tool name such as `calculator Kurd`, or a required argument missing). The baseline had 0 of these. An A/B of `create_react_agent` vs `create_agent` on 3 failing prompts the same day passed on both (old 5/5, new 4/4 before the per-minute limit), so the migration does not look like the cause. Rerun of the 8 as a separate run stopped at the daily token limit. Next on fresh quota, from `backend/` (state in untracked `evals/results/after*.json`): `for id in calc-percent calc-expression web-news web-current vision-describe gmail-summary gmail-newsletter multi-recall-calc; do python -m evals.run_evals --run after-rerun --pin-primary --only $id; done` | The rerun passes, then the owner decides on a0a4f4a (report 36/45 raw + the rerun, never a cleaned number) |
| P0.5, P0.7 | Need P0.2 | — |

## Needs owner review before `build/desktop-v1` is merged into `main`

- The product name and logo for P7.4b (D-31); then `python backend/scripts/brand_places.py` is the rename checklist.
- D-55 (plain-language search: rules always, the model only on Enter with a key; its answer checked).
- D-54 (orb + quick chat as one window, on by default) and a by-hand try of the orb (SPEC-P6.2 Results).
- D-53 (radial slices from extensions are labels only; extension UI modules still not loaded) and a by-hand try of
  the radial menu (SPEC-P6.1 Results).
- P5.3 migration `0005` (`watches`, `mail_cursors`, `notifications`) and D-52 (host API writes only inside an
  approved gateway call: a change to the extension security model).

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
| 2026-12-19 | launch prep | (next commit) | Open-source legal pass: `PRIVACY.md` (local-first, every outbound service and what it gets, how to delete), README "Disclaimer" (AI can be wrong, approvals, Health fixes are suggestions, own keys, as is), Health page note under findings, `scripts/third_party_licenses.py` (Python closure + runtime, pnpm prod, cargo metadata → `THIRD_PARTY_LICENSES.txt`, bundled by `tauri.sidecar.conf.json`, release.yml step; ~640 packages) + tests |
| 2026-12-18 | P1.10d | 485ecb6, 548fd11 | Glass destinations: a scene per page (signal, horizon, scan, orbit, packets, wave, controls, radar, bands, clock, network) with travelling dashes and pulses, the shortcut wheel, `PageHeader` with live StatTiles on all 11 pages, `WorkspacePage` / `GlassCard` / `StatTile` / `ProgressRing` / `EmptyState`, themed thin scrollbars; checked at 1072×720, 1340×900 and 390 px; e2e: long titles never spill out of the history or a header |
| 2026-12-18 | P1.10c | 1917349, c2de703 | Processor flyover intro; Home with crisp glass (masked neon edge, no blur), one animated canvas (terrain, ribbons, particles), orbits passing behind and in front of the core, live cards with a saved layout; browser checks from 390 to 2560 px wide, 14 pass; dedicated GPU preferred, no frame cap |
| 2026-12-07 | P7.4a | (next commit) | Launch prep: `scripts/brand_places.py` rename inventory + test (every file outside `backend/app` with the name, categorised; unlisted → test fails), shell `DISPLAY_NAME` (tray, window errors), v1.0 README (desktop first, eval markers), CONTRIBUTING desktop setup, SPEC-P7.4 (P7.4b = rename with the owner's name) |
| 2026-12-07 | P4.4 | 8e75347 | Plain-language file search: `app/search/nlq.py` (rules → types / extensions / one time range / name words; `from_model` strict check), `app/core/search_understanding.py` (model on Enter only, `llm.ask_json`, 10 min cache, failure → rules), `query.py` `modified_before` + filters-only listing (covering name index, 0.25 s), `GET /search/understand`, `/search/files` `exts` / `after` / `before` / empty `q`; api-client `search.understand`, `search.files(text, options)`; Search panel chips, "AI", "Search the exact text" (D-55) |
| 2026-12-07 | P6.2 | 2fb6201 | Orb + quick chat: `src-tauri/src/orb.rs` (one `orb` window: 88 px orb when main hides / minimizes, 400 × 560 quick chat growing toward the screen centre, remembers its dragged place, not focused when shown, built on first need), `geometry.rs` (shared placement maths), `orb_expand` / `orb_open_main` / `set_orb_enabled`, `capabilities/orb.json` (+ start-dragging only), `features/orb/` (CSS core + unread badge, click / double-click, QuickChat on `ChatTranscript`, Settings → Floating orb), `lib/useShellEvent`, chat-ui: late history load no longer wipes an early send (D-54). By-hand check: owner |
| 2026-12-07 | P6.1 | c928edc | Radial menu: `src-tauri/src/overlay.rs` (window `radial` built on first press, shown centred on the pointer inside the monitor work area, DPI-aware; hides on focus loss / close / Esc; `radial_choose` validates `{panel, draft}`, shows main, emits `radial://open`), shortcut now opens the menu (fallback: main window), `capabilities/radial.json` `core:default` only, `features/radial/` (slices, ring with 1-8 / arrows / Enter / Esc, centre = Home), extensions list `ui_slot`, extension slices are labels + chat draft (D-53), `onChatDraft` (an open Chat panel gets new drafts). By-hand check: owner |
| 2026-12-07 | P0.6 | 4b31ebb | Non-LLM deps refreshed (newest that installs on Python 3.11): fastapi 0.165.2, uvicorn 0.55.0, pydantic 2.14.4, email-validator 2.4.0, python-multipart 0.0.34, pypdf 7.3.0, httpx 0.29.0, sqlalchemy 2.1.10, psycopg 3.3.9, redis 8.2.0, google-api-python-client 2.203.0, google-auth 2.63.3, cryptography 51.0.1, bcrypt 5.1.0, platformdirs 4.14.9; kept: numpy 2.4.6 (2.5 needs 3.12), pgvector 0.3.6 (langchain-postgres needs <0.4, moves with P0.7). JS: react-query 5.108.5, plugin-react 6.3.1, react-router-dom 7.18.7, vite 8.4.1, lucide-react 1.88.0 (its release-age exception dropped); not taken: motion 15 (major, desktop UI), TypeScript 7 (typescript-eslint), pnpm 12.26. Checks: fresh 3.11 venv `pip check` clean, 26 related backend test files 626 passed / 4 skipped, ruff; frontend 8, desktop 92, chat-ui 16, api-client 10 tests + builds |
| 2026-12-07 | P6.5 | 5ebd4c7 | Morning Brief: `core/morning_brief.py` (card within a 2 s budget, slow sources `pending` then filled in the background, per-user/day cache, errors retried; summary streamed with `llm.stream_text` from ok sections only, cached per card), `core/brief_sources.py` (calendar, mail (redacted), usage, health, watches), job `brief-warm` (15 min), `GET /brief`, `GET /brief/summary` (SSE, plain error frame), api-client `brief`, desktop Brief panel (first panel on the day's first open) |
| 2026-12-07 | P7.1 | 27413a1 | Auto-update (D-51): `tauri-plugin-updater` =2.14.1 registered only with a key (`updater::is_configured`), `src-tauri/src/updater.rs` (check, install with HTTPS check + backend stopped first, background 60 s / 6 h → `update://available`), commands `update_check` / `update_install`, `tauri.updater.conf.json` (release-only, `requireSignedVersion`, passive), Settings → Updates; owner key + release steps in DESKTOP.md "Releases and updates"; Rust + vitest + `test_release_config.py` |
| 2026-12-07 | P7.2b | 15f9132 | Uninstaller "Delete the application data" (Tauri's checkbox / `/DELETEAPPDATA`) runs `agentosd wipe --yes` via `src-tauri/windows/hooks.nsh` (`NSIS_HOOK_PREUNINSTALL`, not on updates, after `CheckIfAppIsRunning`); `wipe` also deletes the code sandbox AppContainer profile (`Platform.remove_code_sandbox`); hook compiled with makensis -WX; by-hand uninstall: owner (steps in Hand-off 4) |
| 2026-12-07 | P3.4 | 42398ee | Windows code sandbox (D-50): `platform/sandbox.py` + `win_sandbox.py` (AppContainer without capabilities, Job Object 512 MiB / 4 processes / UI limits, timeout + 10 MB disk cap → terminate job, two inherited handles, env from scratch), `Platform.run_sandboxed`, `ai/tools/sandbox_runtime.py` (frozen `agentosd code-run`; checkout: stdlib-only Python copy in the data folder), desktop interpreter sandbox-only (`NO_SANDBOX` elsewhere), `ENABLE_CODE_INTERPRETER` default on for desktop Windows; 10 tests |
| 2026-12-07 | P5.3 | 6b5322b | Watches: migration 0005 (`watches`, `mail_cursors`, `notifications`), `core/watches.py` (thread → domain → company match, reply classifier interview / assignment / rejection / other on redacted text, suggestions thread-only), `watch_store`, `notification_store`, `watch_gmail` (`history.list`), `watch_service` (poll, 7-day follow-up due, draft), job `watch-poll` (5 min), `/watches/*`, `/notifications/*`, host API list + writes only inside an approved gateway call (D-50, `HostTokens.approved_call`), `watches` built-in (4 tools), desktop Watches panel + notification toasts + `lib/navigation` |
| 2026-12-06 | P5.2b | 709f402 | Mail triage: `core/mail_triage.py` (one JSON-mode call per digest: Important / FYI only for uncategorised, unstarred mail, `source: model`; 2-5 sentence summary capped + re-redacted; failure → label digest, `triaged: false`; 15 min cache), `core/ttl_cache.py`, `mail_digest` `is_uncategorised` + `source` + 60 s cache, `llm.get_json_llm/ask_json`, `GET /mail/triage`, `GET /ext-host/gmail/triage`, `mail_summary` tool, desktop Summary + "AI" mark; eval `evals/mail` 97.5 % (40 cases) in the README |
| 2026-12-06 | P5.2a | f68982d | Mail digest + OTP card: `redaction.find_codes`, `core/mail_digest.py` (classes from Gmail labels, newest 50, spam only counted, codes redacted; `.codes()` last 15 min, keyword needed, 10 min expiry), `GET /mail/digest`, desktop-only `GET /mail/codes` (`no-store`), `GET /ext-host/gmail/digest` (permission `gmail`), `mail` built-in, api-client `mail`, desktop Mail panel (OTP card polls 15 s, Copy, hides at expiry, `gcTime 0`) |
| 2026-12-06 | P3.5 | e5302e8 | Extensions page install flow: api-client `registry/install/update/uninstall` + `PermissionView` / `RegistryEntry` / `InstallApproval`; desktop `Available` section, `InstallPrompt` (plain-language permissions, full trust needs a tick, sends exactly what it showed), shared `PermissionList` (high risk also in text), Uninstall with confirm for user extensions; 6 new panel tests + 1 client test |
| 2026-12-06 | P3.3 | 7ae5519 | Registry + install / update / uninstall: `registry.py` (index format 1, bad entries skipped, 10 min cache, https-only capped `HttpxFetcher`), `archive.py` (safe unzip), `installer.py` (stage → shipped-key signature + sha256 → unzip → loader checks → signed manifest within the approved permissions, D-49 → swap → `uv` env → start; update rollback; uninstall deletes folder + secrets), `ExtensionHost.reload/load/unload`, `GET /extensions/registry`, `POST /extensions/install`, `POST /extensions/{id}/update`, `DELETE /extensions/{id}`, `EXTENSIONS_REGISTRY_URL`; 63 tests. Also fixes the red CI of cc3345f (`host_client.py` httpx in the boundary test) |
| 2026-12-06 | P5.4b | cc3345f | Extension → core host API (D-48): `extensions/host_api.py` (per-start tokens, only for mediated permissions, revoked on stop/crash), `host_client.py`, `deps.get_extension_caller`, `routers/ext_host.py` (`/ext-host/calendar/agenda` after `require`), `config.PORT` set by `serve`, `calendar` built-in |
| 2026-12-06 | P5.4a | 4c8e707 | Calendar agenda: `core/calendar_agenda.py` (parse, free slots 09-18 ≥ 30 min, today from now), `GET /api/v1/calendar/agenda`, api-client `calendar.agenda`, desktop Calendar panel; P5.4 split (extension over a permission-checked host API = P5.4b, which Mail P5.2 needs too) |
| 2026-12-06 | P1.2b | 21f150a | Web `frontend/` on the pnpm workspace: `src/lib/api.ts` (one `createApiClient`, 401 → `agentos:logout` except sign-in), ChatPanel = chat-ui `useChatSession` + components (web-only suggestions / quota banner), `shared` brand/tokens/ui + Tailwind `@source`, strict + TS 7 typecheck + vitest (8 tests), `package-lock.json` gone, CI on pnpm, `vercel.json` pinned install, Docker from repo root; Vercel install + build rehearsed in a clean clone |
| 2026-12-06 | P5.1b | 4ca2e8a | Desktop Google sign-in: `core/google_desktop_auth.py` (`DesktopSignIn`: 32-byte single-use state, PKCE S256, 10 min, 5 pending), `routers/google_desktop.py` (`/desktop/start` opens only Google's URL via `Platform.open_url`, loopback `/desktop/callback` saves to the keychain, fixed pages), `google` provider (`google_client_secret`), desktop-aware `/status`, api-client `googleDesktopStart`, desktop `GoogleSection` |
| 2026-12-06 | P6.3 | 4ca2e8a | Command palette + fast commands: `app/fast/` (safe `ast` math, Start Menu `AppCatalog`, `parse`), `core/fast_commands.py`, `routers/fast.py` (`/fast/parse`, `/fast/open-app` by id), `Platform.start_menu_shortcuts` (Windows), api-client `fast`, desktop `features/palette/` (Ctrl+K) + `lib/chatDraft.ts`; P6.1 dependency dropped (in-app palette first) |
| 2026-12-06 | P5.1 | 4ca2e8a | Google tokens: `core/google_tokens.py` (`DatabaseTokenStore` for servers, `KeychainTokenStore` for desktop: `google_token.<user id>`, user fields only, Windows length cap, old rows migrate then are deleted), `google_auth` + `/integrations/google/complete|DELETE` through `token_store()`, `wipe` deletes the Google entries |
| 2026-12-06 | P4.6 | 4ca2e8a | Search eval: `evals/search/` (generated 705-file corpus with look-alikes, 47 cases + 5 meaning cases, real FileIndex + content pipeline), hit@5 files 97 % / content 100 % / overall 98 % keyword-only; CI gates the filename part |
| 2026-12-06 | P7.2 | 4ca2e8a | `agentos wipe [--yes] [--dry-run]`: `app/wipe.py` (plan computed first incl. extension secret names; `~/.agentos` moved aside first so a running app stops it with nothing changed; keychain entries by name; WebView data via `Platform.shell_data_dirs`), `brand.APP_IDENTIFIER` (= Tauri identifier, test-enforced); uninstaller hook split off as P7.2b |
| 2026-12-06 | P7.3 | 4ca2e8a | `agentos doctor [--json]`: `app/doctor.py` (10 checks: python, data folder, config, keychain, AI keys, databases, migrations, Ollama on loopback only, extensions, OS features; parallel; home shown as `~`; never imports config) |
| 2026-12-06 | P6.4 | 4ca2e8a | App Usage: `Platform.foreground_window/idle_seconds` (Windows ctypes), `collectors/app_usage.py` (`AppUsageCollector`, intervals, keyed title hash, `summarize`), `app_usage` table, job `app.usage` (5 s), `core/app_usage_sources.py`, `GET /api/v1/app-usage/summary`, `app-usage` core-runtime built-in, desktop Screen time panel |
| 2026-12-06 | P3.1 | e0012ed | Extension permissions and secrets: plain-language permissions + Full trust on the Extensions page, `require()` for core-mediated APIs, declared secrets from per-extension keychain entries (`ext.<id>.<NAME>`) set from the page (`PUT/DELETE /extensions/{id}/secrets/{name}`, restart to apply) |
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
