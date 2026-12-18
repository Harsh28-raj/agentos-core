# AgentOS — Project Overview and What Is Left

> One-page summary of the whole project as of **2026-12-08**, on branch `build/desktop-v1`.
> Sources (they win if this file is out of date): [FINAL_PLAN.md](FINAL_PLAN.md) (what we build),
> [STEPS.md](STEPS.md) (the plan), [STATUS.md](STATUS.md) (live progress), [decisions.md](decisions.md).

---

## 1. What the project is

**AgentOS** (working name; the final name is still to be chosen) is a **Windows-first, open-source, local-first
desktop AI companion for developers**. One hotkey opens a radial menu at the cursor that gives you your AI agent,
your files, your mail, your laptop's health and how much your AI use costs. It installs from one `setup.exe` and needs
**one AI key**, or none if you use Ollama.

Features ship as **extensions** (separate processes speaking MCP) that are installed one at a time; together they
form the full pack.

**Why this instead of the alternatives:** OpenJarvis, Atticus, Raycast and Copilot each cover part of this. Only
AgentOS combines a radial hotkey UI, an AI cost tracker and optimizer, laptop health and app usage, Gmail reply
"Watches", Windows-first support and open source with local data, plus human approval (Confirm / Reject / **Edit**)
before any risky action.

There are two modes:
- **Desktop mode (v1.0, the main product):** Tauri app with a local Python sidecar (`agentosd`), SQLite, OS keychain
  and a local token.
- **Server/web mode (demo):** `frontend/` on Vercel and `backend/` on Render, with Postgres (Neon) and JWT auth.

---

## 2. Architecture

```
┌──────────────────────────────────────────────────────────┐
│ Tauri 2 shell (Rust, thin ~2%)                            │
│ window · global shortcut · tray · single instance ·       │
│ keychain · starts/stops agentosd · updater                │
└─────────────────────────┬────────────────────────────────┘
                          │ hosts
┌─────────────────────────▼────────────────────────────────┐
│ Desktop UI (React 19 + TypeScript, apps/desktop/)         │
│ radial menu · orb/quick chat · chat · panels · Extensions │
└─────────────────────────┬────────────────────────────────┘
                          │ HTTP/SSE on 127.0.0.1 + token + Host check
┌─────────────────────────▼────────────────────────────────┐
│ agentosd (Python sidecar, PyInstaller one-dir)            │
│ agents (LangGraph) · HITL · memory · providers ·          │
│ scheduler · collectors · search · extension runner (MCP)  │
└──────┬──────────────────────────────┬────────────────────┘
       │ MCP (stdio)                  │
  ext: ai-usage · health · app-usage · search · mail · watches · calendar
       Storage: ~/.agentos/ (SQLite + local vectors), secrets in the OS keychain
```

**Language split:** Python ~60 % (backend, extensions), React/TS ~38 % (UI), Rust ~2 % (shell).

### Agent graph
`supervisor` routes each message to a worker: `research_agent` (web, weather, calculator, memory), `coder_agent`
(Python interpreter, sandboxed on Windows desktop), `vision_agent`, `gmail_agent`, `calendar_agent`, and
`extensions_agent` (desktop). The worker reports back and the supervisor decides `FINISH` or another hop.
Side-effecting tools call `interrupt()` with a full preview, and the user resumes with Confirm / Reject / Edit
(see [HITL.md](HITL.md)).

### Repository layout

| Path | What it is |
|---|---|
| `backend/app/ai/` | LangGraph agents, tools, checkpointer, LLM wiring |
| `backend/app/routers/` | FastAPI endpoints (chat, auth, settings, search, mail, calendar, watches, brief, extensions, …) |
| `backend/app/core/` | Services: settings, Google tokens/auth, mail digest/triage, watches, morning brief, file search, … |
| `backend/app/providers/` | Own LLM provider layer (Groq, OpenAI, Anthropic, OpenAI-compatible, Ollama; fallback, retry, circuit breaker); **not wired into the agents yet (P0.5)** |
| `backend/app/extensions/` | Manifest, loader, MCP runner, supervisor, gateway, permissions, signing, registry, installer, host API |
| `backend/app/search/` | Filename index (FTS5 trigram, all drives), content extraction, hybrid BM25 + embeddings + RRF, plain-language queries |
| `backend/app/scheduler/`, `collectors/` | One core scheduler; system + app-usage collectors (30-day retention) |
| `backend/app/health/`, `usage/`, `fast/` | Health rules, AI usage and cost tracking, fast commands (math, open app) |
| `backend/app/platform/` | OS-specific code (Windows implementations, code sandbox) |
| `backend/app/doctor.py`, `wipe.py`, `cli.py` | `agentos doctor`, `agentos wipe`, CLI (`serve`, `ext-keygen`, `ext-sign`, …) |
| `extensions/` | Built-in extensions: `ai-usage`, `health`, `app-usage`, `search`, `mail`, `watches`, `calendar` |
| `apps/desktop/` | Tauri 2 shell (`src-tauri/`: sidecar, tray, shortcut, overlay, orb, updater) + React UI (`src/features/*`) |
| `packages/` | Shared TS: `api-client`, `chat-ui`, `shared` (brand, tokens, UI) |
| `frontend/` | Web SPA (server mode), now on the shared packages |
| `docs/` | All documentation; one spec per step in `docs/specs/` |

### Tech stack
FastAPI, LangGraph/LangChain, SQLAlchemy + Alembic, SQLite (desktop) / Postgres + pgvector (server), psutil,
watchdog, MCP SDK 2.3, PyInstaller · Tauri 2.13, React 19.3, Vite 8, Tailwind 4, TypeScript 7, three.js, Motion ·
pnpm workspace · Ollama (`nomic-embed-text`) for local embeddings · default LLM Groq `qwen/qwen3.8-27b`.

---

## 3. Key rules (do not break)

1. User identity only from `Depends(get_current_user)`; scope every query, key and path by `user.id`.
2. Never `update_state` on a paused thread, never delete stored messages; resume with `Command(resume=...)`.
3. Side-effecting tools call `interrupt()` with a full preview before acting.
4. Rust stays thin; OS code goes in `platform/`; LLM calls go through `providers/`; extensions are self-contained packages.
5. Secrets live only in the OS keychain. OTPs are redacted by the core and never reach the model, logs or traces.
6. The AI key never reaches an extension. Extension tool calls go through the core gateway (approval + redaction + cost).
7. Licenses allowed: MIT, Apache-2.0, BSD, MPL-2.0, ISC. Never GPL/AGPL/non-commercial.
8. Mandatory code standard: [CODING_RULES.md](CODING_RULES.md) (SOLID, clean, reusable). Workflow: [RULEBOOK.md](RULEBOOK.md).

---

## 4. Progress: 51 of 55 steps done

| Phase | Deliverable | Status |
|---|---|---|
| **0. Foundations** | Workflow docs, SQLite tuning, NOTICE/licenses, deps refresh (P0.1, P0.3, P0.4, P0.6) | ✅ · **P0.2, P0.5, P0.7 left** |
| **1. Desktop shell** | Tauri app, api-client, sidecar lifecycle, PyInstaller `agentosd`, hotkey/tray, settings + first-run wizard, chat, scheduler + collectors, NSIS installer, visual identity, web frontend on shared packages | ✅ all |
| **2. First extensions** | Manifest + loader, MCP runner, core gateway (approval/redaction/cost), AI Usage, Health, Extensions page | ✅ all |
| **3. Extension system** | Permissions, ed25519 signing, registry + install/update/uninstall, Windows code sandbox, install UI | ✅ all |
| **4. Search** | All-drive filename index, live updates, content extraction, hybrid search, plain-language queries, Search panel, eval (98 % top-5) | ✅ all |
| **5. Mail suite** | Google tokens in keychain, desktop OAuth, Mail digest + OTP card, triage (97.5 %), Watches, Calendar, host API | ✅ all |
| **6. Interface** | Radial menu, orb + quick chat, Ctrl+K palette + fast commands, App Usage, Morning Brief | ✅ all |
| **7. Release v1.0** | Auto-update, `wipe`, uninstaller wipe option, `doctor`, launch prep (P7.4a) | ✅ · **P7.4b left** |

Measured results so far: search right-file-in-top-5 **98 %** (keyword-only; target ≥ 80 %), mail classification
**97.5 %**, idle daemon RAM **179 MB** (budget < 200 MB), installer **65.5 MiB**, filename query p95 **~45 ms** on
1M rows, agent eval baseline **44/45**.

---

## 5. What is left to build for v1.0

### 5.1 Remaining steps (code)

| Step | What | Blocked by | Who |
|---|---|---|---|
| **P0.2** | Finish the `create_agent` "after" eval. The run gave **36/45** vs baseline 44/45; 8 cases failed because Groq rejected garbled tool calls (an A/B test suggests the migration is not the cause). **Rerun those 8** on fresh quota (after ~15:30 IST 2026-12-08). Then the owner decides whether to keep commit a0a4f4a (report the raw 36/45 plus the rerun, never a cleaned-up number). | Groq daily quota | Claimed: Chat B (`e:\agentos-wt\P0.2`) |
| **P0.5** | Wire `app/providers` into the agents: `llm.py` → `ResilientChat`, provider order in config, session-only demo key (D-30), plus an eval. Plain-language search and mail triage (`llm.ask_json`) move onto it underneath. | P0.2 | Claimed: agentos-core-33 (`e:\agentos-wt\P0.5`) |
| **P0.7** | Update the LangChain/LangGraph stack to the latest versions (and `pgvector` with it); the pinned before/after eval must not get worse; must support Python 3.11–3.13. | P0.2, P0.5 | agentos-core-33 (chained) |
| **P7.4b** | Rename the product to the owner's chosen name (checklist: `python backend/scripts/brand_places.py`, SPEC-P7.4), final eval numbers in the README (between the `<!-- eval-numbers -->` markers), demo video. | Owner picks the name + logo | Owner, then any session |

### 5.2 Owner actions (setup/keys; no code needed)

- **Product name and logo** (D-31) → unblocks P7.4b.
- **Updater signing key:** generate it, put the public key in `tauri.updater.conf.json`, and publish releases as
  described in [DESKTOP.md "Releases and updates"](DESKTOP.md). Until then no build can update itself.
- **Extension publisher key:** `agentos ext-keygen` (keep it offline), then add the public key to
  `app/extensions/trusted_keys.json`. Until then no registry extension verifies, because the check fails closed.
- **Extension registry repo:** create the `<name>-extensions` repo with `index.json`.
- **Google OAuth:** create a Google Cloud "Desktop app" client (`google_client_id` in `config.toml`, secret in
  Settings), then Connect once and check the Brief / Mail / Watches / Calendar panels.
- **Ollama:** install it, run `ollama pull nomic-embed-text`, then rerun the search eval with `--ollama` (the 5 meaning cases).

### 5.3 Checks to do by hand (in a rebuilt installer)

- **Radial menu (P6.1) and orb + quick chat (P6.2):** see the Results sections of SPEC-P6.1 and SPEC-P6.2.
- **Uninstaller "Delete the application data" (P7.2b):** the 5-step checklist in STATUS.md Hand-off item 4.
- **Auto-update:** install a signed 0.1.x, publish 0.2.0, update from Settings → Updates.
- **Coder agent in the frozen app** (`agentosd code-run` sandbox), Screen time, Search Open / Show in folder, Calendar,
  and `agentosd doctor`.

### 5.4 Owner decisions pending (before merging `build/desktop-v1` into `main`)

- Keep or drop the `create_agent` migration a0a4f4a (D-38), based on the P0.2 rerun.
- D-45: only built-in extensions may skip approval for read-only tools.
- D-52: the host API writes only inside an approved gateway call (a change to the extension security model), plus migration `0005`.
- D-53 (radial slices from extensions are labels only), D-54 (orb on by default), D-55 (plain-language search rules).
- **Licenses:** PyInstaller (GPL with bootloader exception, build-only), pywin32, NSIS (zlib/libpng, CPL LZMA);
  `lxml`/`et-xmlfile` were refused, so Office files are parsed with a standard-library reader instead. Confirm or allow one of them.
- CI test matrix: Python 3.13 → 3.11 (D-43).

### 5.5 Known gaps and debt (not blocking v1.0)

- The installer does not ship `uv.exe`, so installing a Python registry extension returns 503 without `uv` on PATH.
- Installer and binary are **unsigned** (D-22); bypass steps go in the docs.
- Extension UI modules are not loaded yet (radial slices from extensions are labels only).
- Web/server mode: JWT in `localStorage`, no refresh or revocation, no email verification, `CORS_ORIGINS=*` by
  default, the one-run-per-thread lock works only within one process, uploads are lost on Render redeploys
  ([SECURITY.md](SECURITY.md), [BUG_AUDIT.md](BUG_AUDIT.md)).
- Code interpreter in server mode is not isolated (desktop Windows is sandboxed).
- Follow-ups: `motion` 15, TypeScript 7 for typescript-eslint, trimming the web JS bundle (deferred).
- Success metric still to meet: **2 weeks of daily personal use** before v1.0.

---

## 6. After v1.0 (roadmap)

| Release | Content |
|---|---|
| **v1.1** | Optimizer (caching, model routing, history compression, tool-output trimming, semantic cache, before/after report; the waste detector already exists) · Voice extension · learned shortcuts |
| **v1.2 / v1.3** | macOS / Linux (`platform/` implementations) |
| Later | Community extensions via the public registry (Notion, Obsidian, Drive, Outlook, Slack, WhatsApp, GitHub, Spotify) once a real sandbox exists · standalone PyPI packages (`<name>-usage`, `-search`, `-health`, `-providers`) · code signing · daily aggregates for collectors · provider usage APIs as an AI Usage source |

---

## 7. How to work on it

- Commands: backend `cd backend && pytest` (run only the changed test files; the full suite takes 1.5–2 h, CI runs
  it) · `ruff check .` · desktop `pnpm --filter desktop check` / `pnpm --filter desktop tauri dev` · frontend `npm run check`.
- Workflow: all work goes on `build/desktop-v1`, no PRs, one step per commit, pushes batched to save CI minutes;
  claim a step in STATUS.md before starting; parallel sessions use their own worktrees in `e:\agentos-wt\`.
- Read first: [RULEBOOK.md](RULEBOOK.md) → [CODING_RULES.md](CODING_RULES.md) → [STATUS.md](STATUS.md) → the step in
  [STEPS.md](STEPS.md) → [GOTCHAS.md](GOTCHAS.md) → its spec in [specs/](specs/README.md).
