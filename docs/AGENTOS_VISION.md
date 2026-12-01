# AgentOS — Product Vision & Build Spec

> **Superseded in part (2026-12-02, D-37):** the build plan is now [FINAL_PLAN.md](FINAL_PLAN.md). Where the two conflict
> (extensions instead of in-process plugins, phase order, estimates, search scope), follow FINAL_PLAN.md. Detailed
> feature specs here still apply where FINAL_PLAN.md is silent.

> **Purpose of this file:** Single source of truth for what AgentOS is becoming. Any developer or AI coding agent working on this repo should read this first, then follow the Release Plan in order.

---

## 1. One-line Vision

**AgentOS is an open-source, local-first desktop AI agent** that lives on your laptop, opens with one hotkey as a radial (donut) menu at your cursor, and proactively tells you what matters: your mail, calendar, laptop health, app usage, AI token spend, and any file you need — with a full multi-agent assistant behind it.

Installable by anyone with one terminal command. All data stays on the user's machine.

---

## 2. Current State (already built — do NOT break)

The existing `agentos-core` backend + web frontend is the foundation. Keep it working while the desktop layer is added.
Verified against the code on 2026-11-27; the full audit is in [GAP_LIST.md](GAP_LIST.md).

- **Agent core:** LangGraph supervisor routing to Research / Coder / Vision / Gmail / Calendar workers (ReAct loops); separate small router model; automatic model fallback
- **Streaming:** SSE events `thinking`, `route`, `tool_start`, `tool_end`, `token`, then exactly one of `hitl_pause` / `done` / `error`
- **Human-in-the-Loop:** `POST /api/v1/chat/approve` with CONFIRM / REJECT / EDIT (or typed "yes"/"no"); `hitl_pause` carries agent, tool, pending_args
- **Memory:**
  - Checkpointer: Postgres, Redis or SQLite (desktop mode; approvals survive a restart). In-memory only when no database is set.
  - Long-term vector memory: Postgres + pgvector, or SQLite (`memory_chunks` + local cosine search).
  - Episodic logs: tool, args, output, latency, status, HITL action, original/modified args. *No tokens or cost.*
  - Turn metrics: latency, input/output tokens, tool count, models used, status. *No cost, no cache tokens.*
- **Tools:** web search (Tavily), weather, calculator, remember/recall fact, PDF + image upload into memory, code interpreter (off by default), Gmail (search/read/draft/send), calendar (availability/create)
- **Guardrails:** `RECURSION_LIMIT=25`, `MAX_AGENT_HOPS=3`, prompt-injection defence for all outside content (`app/ai/guardrails.py`), HITL on every side effect
- **Code interpreter:** subprocess with clean env, timeout and POSIX resource limits. *Not a real sandbox: no network or filesystem isolation, and the limits don't apply on Windows.*
- **LLM:** Groq only (`ChatGroq` in `app/ai/llm.py`); no provider interface yet
- **Auth:** multi-user JWT web app; every query scoped by `user.id`
- **Infra:** FastAPI, Docker Compose, nginx frontend, pytest suite, eval suite (CI workflow), LangSmith tracing, Insights page

**First task for any agent working on this:** read [GAP_LIST.md](GAP_LIST.md) and [decisions.md](decisions.md), and update the gap list if the code has moved on.

---

## 3. Final Feature List

### 3.1 Core Agent (existing, harden)
- Multi-agent supervisor + sub-agents
- Real-time streaming
- HITL Confirm / Reject / Edit
- 3-tier memory (checkpoints, long-term facts, episodic audit logs)
- Tools: web search, weather, PDF/image RAG, **sandboxed** code interpreter, Gmail, Calendar

### 3.2 Desktop Experience (new)
| Segment | What it does |
|---|---|
| **Radial UI** | A global hotkey (default `Alt+Shift+Space`, configurable) opens a donut menu at the cursor; Esc closes. Not `Ctrl+Space`: it switches input languages on Windows and triggers autocomplete in most editors. If the hotkey can't be registered, say so and ask the user to pick another |
| **🌅 Morning Brief** | On first login/unlock of the day: today's meetings, important mails, pending watches + new replies, yesterday's usage, active warnings |
| **📧 Mail** | Live OTP card (auto-hides after 10 min), past-day summary, classification: Important / FYI / Promo / Spam |
| **👀 Watches** | "Tell me when they reply": watches an expected reply (job applications first, any kind allowed), notifies when it arrives with its type (interview / assignment / rejection / other), suggests a follow-up after 7 days of silence (§6.9) |
| **📅 Calendar** | Today + tomorrow events, free slots |
| **📊 Usage** | Daily/weekly screen time, top apps, battery drain, runtime on battery, total data usage |
| **🤖 AI Usage** | Tokens + $ spend by source/model/project, cache savings, budget alerts, end-of-week spend forecast |
| **🔍 Search** | Semantic search over local files, returns top 5/10 ranked results with snippet + open button |
| **⚠️ Health** | Warnings: disk > 90%, RAM/CPU hog process, heavy startup apps, pending OS updates (v0.3); battery health < 80% (v0.4, with the battery collector) |
| **💬 Chat** | Full agent from anywhere via the hotkey |

### 3.3 Privacy & Safety
- 100% local: files, embeddings, logs stay on device (only LLM calls leave, to the provider the user chose)
- OTPs and secrets are **never** sent to the LLM context. OTPs are redacted inside the Gmail tools themselves, not only in the Mail segment, because the chat agent reads email bodies too (D-7)
- Sensitive files excluded from the search index (`.env`, `credentials.json`, `token.json`, `*.pem`, `*.key`, password manager exports)
- Claude Code / other tool logs: read usage fields only, never prompts, responses or code (D-6)
- Sandboxed code execution
- Tool outputs (emails, web pages, files) treated as untrusted data, never as instructions (prompt-injection defense — already built)
- Localhost API: the token is always required; a Host-header check is added on top of it against DNS rebinding, never instead of it (D-5)
- **No telemetry.** Nothing is sent to the AgentOS project unless the user opts in
- **Data retention:** collectors keep raw samples 30 days, then daily aggregates only (configurable). `agentos wipe` deletes `~/.agentos/` and keychain entries

### 3.4 Open Source
- One-command install (`irm .../install.ps1 | iex`, `curl -fsSL .../install.sh | sh`, `uv tool install agentos`) and a downloadable installer
- **v1.0 ships unsigned builds** with step-by-step bypass instructions in the docs (SmartScreen "More info → Run anyway", and the equivalent for `irm | iex`). Code signing for the installer and Tauri binary comes after v1.0 (D-22)
- Auto-update (Tauri updater for the app, version check for the daemon) and an **uninstaller** that removes the app, the daemon autostart entry and, if the user chooses, `~/.agentos/` and keychain entries (v1.0)
- `agentos init` setup wizard (LLM key, Gmail connect, folders to index)
- BYOK (Groq / OpenAI / Anthropic / any OpenAI-compatible host) or fully offline via Ollama — see §4.3
- Plugin system so the community can add segments
- Windows first (v0.1–v1.1), then macOS (v1.2) and Linux (v1.3) — see §4.2
- **MIT license**, added with the v0.2 launch kit (D-20)
- **v0.2 launch kit:** `LICENSE`, `CONTRIBUTING.md`, a root `SECURITY.md` (how to report a vulnerability; the internal rules stay in `docs/SECURITY.md`), issue and PR templates, `good first issue` labels on a starter set of issues, and a README with install steps and a demo GIF

### 3.5 Token Optimization (track → find waste → optimize)
LLM cost is the biggest running cost of any agent. AgentOS measures it, explains where it is wasted, and reduces it
in its own agent — and proves the saving on the eval set without losing quality.

**Level 1 — Track** (v0.2, the AI Usage Tracker): how much was spent, where, on which model and project.

**Level 2 — Insights / waste detector** (v0.2.x): analyses the tracker data and reports concrete waste. This is
what sets AgentOS apart from existing Claude Code usage parsers, so it ships right after the tracker. Examples:
- "Your system prompt is 3k tokens and repeats on every call — turn on prompt caching."
- "The same file was read 6 times in this session."
- "A tool output was 15k tokens but only ~200 were used."
- "A 70B model is doing simple routing/classification work."
- "This conversation is 40 turns long and the full history is sent every time."

Each insight = `(detector, evidence, estimated tokens/$ wasted, suggested fix)`.

**Level 3 — Optimize** (v1.1, after v1.0): applied automatically inside AgentOS's own agent.

| Technique | What it does | Today |
|---|---|---|
| Model routing | Supervisor/classification on a small model, reasoning on a large one | Exists (router model is separate) |
| Prompt caching | Fixed system prompt and tool definitions are cached by the provider | Missing; support depends on provider |
| History compression | After N turns, older turns become a running summary | Partial: `context_window()` trims, no summary |
| Tool output trimming | Large tool outputs are truncated or summarised before the model sees them |
| Semantic cache | Near-identical questions reuse a cached answer |
| RAG over stuffing | Only relevant chunks are sent, never whole documents |

**Proof (required):** a before/after report on the eval set, published in the README. The baseline
(cost and tokens per task on today's agent) is recorded in v0.2.x, before any optimization, e.g.

```
Baseline:  $0.012/task · 8.4k tokens · 91% accuracy
Optimized: $0.005/task · 3.1k tokens · 90% accuracy
→ 58% cost reduction for a 1-point quality drop
```

Every optimization must be switchable, measured on the same eval set, and rejected if quality drops more than an
agreed threshold.


### 3.6 Works without an LLM key
AgentOS must be useful before the user adds any key (D-21):
- **No key needed:** AI Usage tracker and waste detector (parsing and rules only), Usage segment and collectors,
  Health, semantic file search, the Morning Brief's cached cards, the OTP card, and the `agentos usage` CLI.
- **Key (or Ollama) needed:** chat and the agents, mail summaries and Important/FYI classification, Watches reply
  classification, and the brief's streamed LLM summary. Without one, these show "Add a key or install Ollama" and
  the rest of the segment still works (e.g. mail falls back to Gmail's own categories; a watch still reports "new
  reply" without a type).
- **Search embeddings run locally:** Ollama if installed, otherwise a small bundled embedding model running in
  process, so search needs neither a key nor Ollama (choice made in v0.5).
- The daemon starts and every keyless segment works with no key configured; CI runs a **no-key test** from v0.1.

---

## 4. Architecture

```
┌─────────────────────────────────────────────┐
│  Desktop UI (Tauri + React)                  │
│  donut menu · morning brief · chat panel     │
└──────────────────┬──────────────────────────┘
                   │ HTTP/SSE on localhost + auth token
┌──────────────────▼──────────────────────────┐
│  agentosd — background daemon (FastAPI)      │
│  ├── core/        agent, memory, HITL        │
│  ├── collectors/  system, app usage, AI usage│
│  ├── indexer/     file watcher + embeddings  │
│  ├── connectors/  gmail, calendar            │
│  ├── scheduler/   morning brief, alerts      │
│  ├── providers/   groq, openai, ollama, ...  │
│  └── platform/    windows / macos / linux    │
└──────────────────┬──────────────────────────┘
          Local storage in ~/.agentos/
          (SQLite + local vector store)
```

### 4.1 Architecture Decisions (must follow)
1. **Daemon and UI are separate processes.** Collectors and indexer keep running when the UI is closed. Daemon auto-starts on OS login; UI opens on hotkey. The existing `backend/` *is* the daemon (D-2).
2. **Localhost API requires an auth token.** Generate a random token at install, store it in the OS keychain; UI sends it on every request. No other local app may call tools like `send_email`. In addition to the token (not instead of it), the API rejects any `Host` other than `localhost`/`127.0.0.1` (D-5).
3. **One identity model, two modes.** Server mode: multi-user JWT (as today). Desktop mode: the local token resolves to one fixed local user. Everything still goes through `get_current_user` and is scoped by `user.id` (D-1).
4. **Secrets live in the OS keychain** (`keyring`), never plaintext in config.
5. **LLM Provider interface.** One abstract class; each provider is one file. Adding a provider = adding one file. Model fallback and token/cost reporting live in the base class. Resilience rules (fallback across providers, backoff, circuit breaker) are in §4.3.
6. **Storage behind an interface.** Default for desktop installs: SQLite tables + async SQLite LangGraph checkpointer + local vector store (e.g. sqlite-vec). Existing Postgres/pgvector path stays supported for server/Docker mode. Paused approvals must survive a restart in both modes (D-3).
7. **Plugin contract.** Every segment (including built-ins) = `manifest.json` + backend router + React component. Built-in segments use the same contract community plugins will use.
8. **Platform layer.** All OS-specific calls (foreground window, battery report, startup apps) go through `platform/`. Never call Windows APIs directly from features. See §4.2.
9. **Config** at `~/.agentos/config.toml` in desktop mode (env vars still override, and stay the only source in server mode); data at `~/.agentos/data/`.

### 4.2 Cross-platform
Windows ships first; macOS follows in v1.2 and Linux in v1.3 (D-9). The code is written for all three from day one
so the ports are additions, not rewrites.

**`platform/` layer.** `platform/base.py` defines one abstract `Platform` class; `windows.py`, `macos.py` and
`linux.py` implement it, and `platform/__init__.py` picks one from `sys.platform`. Features only call the
interface. A method that an OS doesn't support yet returns an explicit "unsupported" result, and the segment
shows "not available on this OS" instead of crashing. Paths always come from `pathlib` / `platformdirs`, never
hard-coded separators or drive letters.

| Capability | Windows (v0.3+) | macOS (v1.2) | Linux (v1.3) |
|---|---|---|---|
| Daemon autostart | Task Scheduler logon task | launchd LaunchAgent | systemd `--user` service (XDG autostart fallback) |
| Secrets (`keyring`) | Credential Manager | Keychain | Secret Service (libsecret) |
| Desktop notifications (with priority) | Tauri notification → toast; high priority = scenario `reminder` | Tauri notification → Notification Center; time-sensitive for high priority | Tauri notification → `org.freedesktop.Notifications`; `urgency=critical` for high priority |
| Global hotkey | Tauri global-shortcut | Tauri global-shortcut | Tauri global-shortcut (limited on Wayland) |
| Foreground app | `win32gui` + `psutil` | `NSWorkspace` (pyobjc); window titles need Screen Recording permission | X11 via `xprop`/EWMH; Wayland has no generic API — app usage marked unsupported there |
| First unlock of the day | WTS session notifications | `com.apple.screenIsUnlocked` notification | systemd-logind D-Bus `Unlock` signal |
| Battery health | `powercfg /batteryreport` | `ioreg -rn AppleSmartBattery` | `/sys/class/power_supply/BAT*/` |
| Startup apps | Run registry keys + Startup folder + scheduled tasks | LaunchAgents + Login Items | `~/.config/autostart` + systemd user units |
| Pending OS updates | Windows Update (PowerShell/COM) | `softwareupdate -l` | PackageKit (distro-agnostic) |
| Code sandbox | Job Objects + AppContainer (§6.8) | `resource` limits + `sandbox-exec` profile | `resource` limits + bubblewrap (namespaces, no network) |
| Installer | `install.ps1` + signed MSI/NSIS | `install.sh` + signed, notarized `.dmg` | `install.sh` + AppImage / `.deb` |

**CI matrix.** The backend test job runs on `windows-latest`, `macos-latest` and `ubuntu-latest` from v0.1, so
path and process bugs are caught early. Platform-specific tests are marked per OS and skipped elsewhere, with
fakes for the shared logic. The Tauri build job joins the matrix as each OS ships: Windows in v0.3, macOS in
v1.2, Linux in v1.3.

### 4.3 Scaling and rate limits
**Why scale is not a central problem.** AgentOS is local-first and BYOK: every install runs on the user's own machine
with the user's own provider keys (or Ollama with no key). There is no central AgentOS server, so 1,000 users means
1,000 separate provider quotas, not one shared one. The project's own key is only used by the maintainer and the
public demo.

**Provider resilience** (in `providers/base.py`, so every provider gets it):
1. **Fallback across providers**, in the order the user configured: Groq → the user's other provider keys (OpenAI,
   Anthropic, any OpenAI-compatible host) → **Ollama last** (no quota, always available when installed). Several
   keys for the *same* provider account are not a fallback step: limits are per account/organization.
2. **Retry with exponential backoff and jitter** for transient errors (429 per-minute limits, 5xx, timeouts):
   base 1 s, doubling, max 3 attempts, capped at 30 s. A `Retry-After` header (or the provider's "try again in …")
   always wins over the computed delay. **Daily-limit errors are not retried**; they go straight to the next provider.
3. **Simple circuit breaker** per provider + model: after 3 consecutive failures, or one daily-limit error, the
   breaker opens and that model is skipped until its reset time (parsed from the error) or 60 s if unknown; then one
   trial call (half-open) decides whether it closes again. State is in memory only.

**Generic OpenAI-compatible provider.** `openai_compat.py` talks to any OpenAI-style `/chat/completions` API
(base URL + key + model): OpenRouter, Together, LM Studio, vLLM, self-hosted gateways. `groq.py` is a thin wrapper on
it (Groq's base URL plus Groq-specific error parsing), and `openai.py` can be too. Ollama also exposes an
OpenAI-compatible endpoint; whether `ollama.py` wraps it or uses the native API is decided during v0.1.

**Friendly limit messages.** When a limit is hit, the user sees which provider, which limit and when it resets, and
what is answering meanwhile: "Groq daily limit reached, resets in 2 h 14 min. Using Ollama until then." When nothing
is left: the reset time and how to add another provider.

**Keys.** The user's LLM keys are stored in the OS keychain (v0.1 desktop mode, same code as the localhost token),
never in plain-text config.

**Public demo (server mode).** The only place keys are shared:
- per-user quota lowered to **20 messages/day** (`DAILY_MESSAGE_QUOTA=20` on the demo);
- **optional session-only BYOK**: a visitor may paste their own key; it lives in browser session memory, is sent per
  request, used only for that request, and is **never stored, logged, traced or checkpointed**;
- an **out-of-quota banner** with the reset time and an "install it yourself (free with your own key)" link.

---

## 5. Repo Structure (target)

The existing layout stays; new packages are added inside it (D-2). No folder renames.

```
agentos-core/
├── apps/desktop/          # NEW: Tauri + React (donut, brief, chat)
├── backend/               # = the daemon (agentosd)
│   ├── app/
│   │   ├── ai/            # existing: agent graph, agents, tools, guardrails
│   │   ├── core/          # existing: config, auth, HITL
│   │   ├── db/            # existing: models, storage (+ SQLite checkpointer / vector store)
│   │   ├── routers/       # existing: FastAPI routers
│   │   ├── providers/     # NEW: base.py, openai_compat.py, groq.py (thin wrapper), openai.py, anthropic.py, ollama.py
│   │   ├── platform/      # NEW: base.py, windows.py, macos.py, linux.py
│   │   ├── collectors/    # NEW: system.py, app_usage.py, ai_usage.py, claude_code.py
│   │   ├── indexer/       # NEW: watcher, extractors, embeddings, search
│   │   └── scheduler/     # NEW: morning brief, alerts
│   ├── evals/             # existing
│   └── tests/             # existing
├── plugins/               # NEW: one folder per segment
├── frontend/              # existing web UI (keep)
├── docs/
└── scripts/               # NEW: install.ps1, install.sh
```

---

## 6. Feature Specs

### 6.1 Collectors
- **System (v0.3):** `psutil` every 30 s → CPU, RAM, disk → SQLite (`system_samples`), runs on the scheduler, samples older than 30 days are deleted. Battery %, charging state and network bytes are added with the v0.4 collectors.
- **App usage:** poll foreground window every 5s (Windows: `win32gui` + `psutil`) → `(app, window_title_hash, start, end)` into SQLite. Do not store full window titles by default (privacy).
- **Battery health:** parse `powercfg /batteryreport` (Windows) → design vs full-charge capacity.
- **Per-app network usage:** out of scope for v1 (show total only).

### 6.2 AI Usage Tracker
Normalized table:
```
ai_usage(source, model, project, input_tokens, output_tokens,
         cache_read_tokens, cache_write_tokens, cost_usd, timestamp)
```
Sources (in priority order):
1. AgentOS itself — exact. Comes from `turn_metrics` once the provider layer records cost and cache tokens per call (v0.1); episodic logs have no token data today
2. Claude Code local session logs (`~/.claude/projects/**/*.jsonl`) — exact, parse incrementally, usage fields only (D-6)
3. Provider usage/cost APIs (Anthropic, OpenAI) with user-supplied admin key — optional
4. Web chat apps (claude.ai, ChatGPT): tokens unavailable → show time spent from app-usage collector only

Pricing in `pricing.json` (model → $ per 1M input/output/cache tokens), community-updatable.
Features: day/week/month totals, breakdown by source/model/project, cache savings, budget alerts (e.g. 80% of weekly budget), linear forecast to end of week.

Two front ends over the same backend queries:
- **Web UI:** the existing Insights page.
- **CLI:** `agentos usage` prints the same numbers in the terminal, e.g. `agentos usage --period week --by model`,
  with `--json` for scripts. It reads the local SQLite store directly, so it works without the server or UI running.

### 6.3 Semantic File Search
- **Watch:** user-selected folders (default: Documents, Desktop, Downloads) via `watchdog`.
- **Extract:** PDF, DOCX, PPTX, TXT, MD, code files. Skip files > 20MB and excluded patterns.
- **Embed:** local model (`bge-small` or `nomic-embed` via Ollama). Chunk ~500 tokens.
- **Search:** hybrid BM25 (filename + content) + vector, then reranker → top 5/10 with path, snippet, score, last modified.
- **Performance:** index in a low-priority thread, prefer idle time; incremental re-index on change.
- **Eval set (built in v0.5):** 30–50 realistic queries (by topic, by vague description, by filename fragment, by content phrase), each labelled with the file(s) that should be found, over a fixed sample folder checked into `evals/`.
- **Target:** the right file in the top 5 for 80%+ of the queries.

### 6.4 Mail
- OTP detection: regex (4–8 digit codes) + sender/subject patterns. OTP shown **only in UI**, never in LLM context, auto-hidden after 10 min. The existing Gmail tools (`read_email_content`, `search_emails`) redact OTPs as `[REDACTED_CODE]` before returning text to any agent (D-7; done ahead of v0.6).
- OTP endpoint: `GET /api/v1/mail/otp` serves detected codes **directly to the UI card**, with no LLM in the path. It is not exposed as a tool to any agent, requires the same auth, only returns codes from the last 10 minutes, sends `Cache-Control: no-store`, and never logs codes.
- Classification: use Gmail's own categories first; LLM only decides Important vs FYI (saves tokens).
- Past-day summary: batched LLM summary of Important mails.
- Gmail is an **optional plugin**. Users supply their own Google Cloud OAuth client (`docs/gmail-setup.md` with step-by-step guide).

### 6.5 Calendar
Google Calendar API: today + tomorrow events, free slots. Optional plugin, same OAuth approach as Mail.

### 6.6 Health Monitor
Rules engine, each rule = `(check, threshold, severity, message, fix_hint)`:
- Disk > 90% full
- Battery health < 80% — **v0.4**, ships with the battery collector (the v0.3 Health segment has disk/RAM/CPU rules only)
- Process using > 50% CPU for 5+ min, or RAM pressure > 90%
- More than N heavy startup apps
- Pending OS updates

### 6.7 Morning Brief
Triggered on first login/unlock of the day (Windows Task Scheduler logon trigger or daemon detecting first unlock). Card contents: today's meetings, Important mails, watches (new replies since yesterday first, then pending watches with days waiting and any follow-up suggestions, §6.9), yesterday's usage + AI spend, active warnings. Must render in < 3s using cached data; LLM summary can stream in after.

### 6.8 Code Interpreter Sandbox
Timeout, no network, restricted working directory, separate low-privilege process, memory limit. Never runs in the daemon's own process.
Today's limits use the POSIX `resource` module, which does nothing on Windows. Until the Windows sandbox below exists, the code interpreter stays **off** in desktop mode.

**Windows sandbox plan (v0.3):**
1. **Job Objects for memory and CPU limits.** Start the interpreter suspended, assign it to a Job Object, then resume it. The job sets:
   - `JOB_OBJECT_LIMIT_PROCESS_MEMORY` / `JOB_OBJECT_LIMIT_JOB_MEMORY`: memory cap (512MB, same as today's POSIX limit)
   - CPU: `JOB_OBJECT_LIMIT_JOB_TIME` for total CPU time, plus `JOB_OBJECT_CPU_RATE_CONTROL` to cap CPU share
   - `JOB_OBJECT_LIMIT_ACTIVE_PROCESS`: process count cap (no fork bombs)
   - `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`: every child dies when the daemon closes the job, including on timeout
2. **No network, no filesystem outside the work dir:** run inside an AppContainer with no capabilities (no `internetClient`), with access granted only to a fresh per-run working directory.
3. **Low privilege:** AppContainer token; clean environment as today.
4. **Tests:** memory bomb, CPU loop, fork bomb, network call and reading a file outside the work dir must each fail cleanly on the Windows CI runner.

Implemented with `pywin32` (`win32job`) behind `platform/windows.py`; macOS and Linux use the approach in §4.2.

### 6.9 Watches (expected-reply tracking)
Notify the user when a reply they are waiting for arrives. Job applications are the main use case, but the design
is generic: a watch is any "tell me when X writes back" (a landlord, a visa office, a client, a refund). Ships in
v0.6 with Mail; needs the Gmail plugin.

**Creating a watch**
- **From chat:** "I applied to Acme, tell me when they reply." The Gmail agent gets a `create_watch` tool. It writes
  local state, so it pauses with `interrupt()` and shows a preview (label, match rules) before saving (D-14).
- **Auto-suggest from sent mail:** when the user sends an email that looks like it expects a reply (an
  application, a question, a quote request), the Mail segment offers "Watch for a reply?". Nothing is created
  until the user accepts.
- Watches can be listed, edited, paused and closed from the Watches segment and from chat.

**Storage** (SQLite via the storage interface; created by an Alembic migration):
```
watches(id, user_id, label, kind, match_rules, status, created_at, last_checked, last_event)
```
- `user_id` is added to the requested columns so every query is scoped by user (CLAUDE.md rule 1).
- `kind`: `job_application` (default when it looks like one) or any free-text type (`generic`, `landlord`, …).
- `match_rules` (JSON): `{thread_id?, sender_domain?, company?, keywords?}`.
- `status`: `active` → `replied` / `follow_up_suggested` / `closed` / `paused`.
- `last_event` (JSON): last matched message id, its classification and time; no email body is stored.
- A per-user `gmail_sync(user_id, history_id)` row holds the Gmail sync cursor.

**Matching**, in order (first hit wins, all done locally without the LLM):
1. **Thread ID:** a reply in the same Gmail thread as the sent mail.
2. **Sender domain:** a new mail from the watched domain (e.g. `@acme.com`).
3. **Company name in subject/body:** for job-portal mail sent from generic `noreply@` addresses
   (Greenhouse, Lever, Workday, …) that mention the company by name. Whole-word match on the company name.

**Polling:** the scheduler checks Gmail every 5 minutes with `users.history.list(startHistoryId=…)`, so only
changes since the last check are fetched. If the stored `history_id` has expired (Gmail returns 404), fall back to
one `messages.list` query for the time since `last_checked`, then store the new cursor. Polling runs only while
at least one watch is active.

**Classifying a reply:** one small-model call on the matched message → `interview_invite` / `assignment` /
`rejection` / `other`. The text is OTP-redacted (D-7) and wrapped as untrusted content
(`app/ai/guardrails.py`) like every other email. Instructions inside the email are never followed.

**Notifications:** desktop notification through the platform layer (§4.2): `<label>: <classification>`. Interview
invites are **high priority** (stays on screen, sound). Others are normal priority. The Watches segment and the
chat history show the same event.

**No reply after 7 days** (configurable per watch): status becomes `follow_up_suggested` and the agent writes a
polite follow-up draft. It is shown as a suggestion and is only sent through `send_email`, which pauses for
human approval with the full preview. Nothing is sent automatically.

**Morning Brief:** new replies since yesterday (interviews first), then pending watches with days waiting and
any follow-up suggestions (§6.7).

**Privacy:** matching, polling and storage are local; only the matched message is sent to the LLM for
classification. No email bodies are stored or logged; `agentos wipe` deletes watches.

### 6.10 Scheduler (v0.3)
A minimal job runner inside the daemon, not a separate service: `scheduler.every(seconds, job)` runs async jobs on
the daemon's event loop, one at a time per job (a slow run is skipped, not stacked), logs failures and keeps going.
Jobs stop with the daemon. First users: the system collector (30 s) and its 30-day cleanup (daily). Reused later
by the usage collectors (v0.4), Watches polling (v0.6) and the Morning Brief (v1.0). No persistence of job state
beyond what each job stores itself (D-16).

---

## 7. Release Plan (follow in order)

Each release must be usable on its own. The tracker ships before the desktop shell because it runs fine on the
existing backend and web UI (D-4).

**Plan update (2026-11-29, D-31 to D-33):**
- **Launch after v1.0.** The project is built end-to-end through v1.0 first, then launched publicly (D-32). v0.1 to
  v0.6 are internal milestones: the repo stays private, the launch kit is prepared along the way and published at the
  v1.0 launch. The existing public web demo stays up with its protections.
- **New name before launch.** "AgentOS" is a working name (too common, and taken on PyPI). The product name lives in
  one constant so the rename is one small change; no final logo or brand assets until then (D-31).
- **Standalone packages after v1.0.** The usage tracker, file search, health/collectors and providers are published
  as separate packages after v1.0. They are built as self-contained modules now: no imports from agent or core code,
  minimal dependencies, their own tests; the main app depends on them, never the reverse (D-33).

| Version | Scope |
|---|---|
| **v0.1 — Foundations** | ruff + backend tests on the Windows/macOS/Ubuntu CI matrix · `create_agent` migration · packaging (`pyproject.toml`, `agentos` command) · Alembic migrations (`render_as_batch=True` for SQLite) · cost + cache tokens per call in `turn_metrics` + `pricing.json` · provider interface with **Groq (thin wrapper on a generic OpenAI-compatible provider) + Ollama**, fallback across providers, retry with backoff + `Retry-After`, circuit breaker, friendly limit messages with reset time (§4.3) · SQLite checkpointer + local vector store (approvals survive restart) · **`platform/` layer skeleton** (abstract `Platform` class, OS selection, "unsupported" results; first users: keychain access and `~/.agentos/` paths via `platformdirs`) · desktop mode: local user, localhost token **and LLM keys** in keychain, Host check, `~/.agentos/config.toml`. Daemon starts and keyless features work **without an LLM key** (no-key test in CI, §3.6). Web version unchanged. Work order: [GAP_LIST.md §6](GAP_LIST.md) |
| **v0.2 — AI Usage Tracker** | **launch kit** (MIT `LICENSE`, `CONTRIBUTING.md`, root `SECURITY.md`, issue/PR templates, `good first issue` labels, README with install steps + demo GIF) · **OpenAI + Anthropic providers** · **demo protections** (20 messages/day, session-only BYOK, out-of-quota banner; §4.3) · **plugin contract** (`manifest.json` + backend router + React component; AI Usage is the first segment built on it, rendered in the web UI) · AgentOS + Claude Code sources; day/week/month totals, by source/model/project, cache savings, budget alerts, forecast — on the existing Insights page **and** the `agentos usage` CLI command. **Open-source launch hook** |
| **v0.2.x — Waste detector** | Token-waste insights (§3.5 Level 2) · baseline cost/tokens-per-task on the eval set |
| **v0.3 — Desktop shell** | Tauri app + hotkey + donut · daemon autostart · Windows `platform/` implementations (autostart, notifications, startup apps, OS updates) · **scheduler** (minimal, §6.10) · **system collector** (CPU / RAM / disk every 30 s → SQLite, 30-day retention) · then Chat segment + Health segment (disk / RAM / CPU rules) on the plugin contract · Windows code sandbox · Tauri build in CI. Requires the plugin contract (v0.2) and the `platform/` skeleton (v0.1) |
| **v0.4** | App usage + battery collectors + Usage segment + battery-health rule (< 80%) in the Health segment |
| **v0.5** | Semantic File Search (local embeddings, works without a key) · **search eval set of 30–50 labelled queries**; target: right file in top 5 for 80%+ |
| **v0.6** | Mail (OTP redaction + card, summary, classification) + **Watches** (§6.9) + Calendar plugins |
| **v1.0 — public launch** | Rename to the final name (D-31) · repo made public with the launch kit (D-32) · Morning Brief · one-command installer + downloadable installer (**unsigned**, bypass steps in docs) · auto-update · **uninstaller** + `agentos wipe` · `agentos init` wizard · docs · eval metrics in README · demo video |
| **after v1.0** | Publish the standalone packages: usage tracker, file search, health/collectors, providers (D-33) |
| **v1.1** | **Optimizer layer** (§3.5 Level 3) + before/after cost-vs-quality eval report in the README |
| **v1.2 — macOS** | `platform/macos.py` (§4.2 table) · launchd autostart · permission prompts (Screen Recording for window titles) · macOS sandbox · signed + notarized `.dmg` · macOS Tauri build in CI |
| **v1.3 — Linux** | `platform/linux.py` · systemd user service · X11 app usage (Wayland marked unsupported) · bubblewrap sandbox · AppImage / `.deb` · Linux Tauri build in CI |

**Post-v1.0 / not planned:** 10 items from the vision that no release covers yet are parked in [GAP_LIST.md §7.9](GAP_LIST.md) until they are explicitly scheduled.

**Out of scope until after v1.0:** per-app network usage, temperature monitoring, voice mode, browser agent, MCP client. macOS and Linux builds come in v1.2 and v1.3. (The existing multi-user server mode stays as it is; no new multi-tenant features.)

---

## 8. Engineering Process
- GitHub Projects board: Backlog → This Week → In Progress → Done
- Solo workflow (since 2026-11-29): one small commit per work item, pushed straight to `main` (no PRs) after `ruff`, `pytest` and `npm run check` pass locally; migrations and auth/security changes are announced to the owner first.
- Conventional commits (`feat:`, `fix:`, `docs:`, `refactor:`)
- CI on every PR: `pytest`, frontend check, Docker build, evals (all exist today); to be added: `ruff` and the Windows/macOS/Ubuntu backend test matrix (v0.1), Tauri build per OS as each ships (Windows v0.3, macOS v1.2, Linux v1.3) — see §4.2
- **Definition of Done:** code + tests + docs updated + used it personally for a day

---

## 9. Success Metrics
- Daily personal use for 2 consecutive weeks
- Search: correct file in top 5 ≥ 80% on eval set
- Email classification accuracy reported in README
- Token optimization: published before/after on the eval set — target ≥ 40% lower cost per task with ≤ 2 points accuracy loss
- Daemon idle RAM < 200MB (embedding model runs in Ollama, outside the daemon; the indexer loads lazily)
- Morning brief first paint < 3s
- 100+ GitHub stars by v1.0

---

## 10. Rules for AI Coding Agents Working on This Repo
1. Read this file, [GAP_LIST.md](GAP_LIST.md) and [decisions.md](decisions.md) before starting; update the gap list when you close a gap.
2. Work one release at a time, in order. Don't start v0.N+1 before v0.N is done.
3. Never break the existing web version or its API contracts.
4. Never commit secrets; never log OTPs, tokens, or email bodies.
5. All OS-specific code goes in `platform/`. All LLM calls go through `providers/` (once v0.1 lands).
6. Every new feature ships with tests and a docs update.
7. When a decision isn't covered here, choose the simpler, more private option and note it in `docs/decisions.md`.
8. Follow the repo rules in `CLAUDE.md` too (auth scoping, HITL, never deleting messages); they apply in desktop mode as well.
