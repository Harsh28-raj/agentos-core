# Gap List — current code vs AGENTOS_VISION.md

> **Plan change (2026-12-02, D-37):** [FINAL_PLAN.md](FINAL_PLAN.md) is the build plan. Statuses below are still
> accurate; the work order (§6), release grouping (§7) and estimates (§8) follow the older release plan and are
> replaced by FINAL_PLAN.md §7 (phases) until this file is regrouped.

Audit of `agentos-core` (commit `12c0900`, 2026-11-27) against [AGENTOS_VISION.md](AGENTOS_VISION.md).
Use it to see what exists, what is partial, and what is missing before starting a release.
Decisions referenced as **D-n** are in [decisions.md](decisions.md).

Legend: ✅ done · 🟡 partial · ❌ missing

## 1. Corrections to what the vision said was "already built"

| Vision claim | Reality | Status |
|---|---|---|
| Token/cost tracking | `turn_metrics` stores input/output tokens per turn and `usage_daily` stores token totals. No `cost_usd`, no cache-read/write tokens, no pricing table. | 🟡 |
| Episodic logs hold tokens and cost | `episodic_logs` holds tool, args, output, latency, status, HITL action, original/modified args. **No tokens or cost.** | 🟡 |
| Max-10-step loop limit | `RECURSION_LIMIT=25` LangGraph steps and `MAX_AGENT_HOPS=3` worker runs per message. | ✅ (different numbers) |
| `POST /api/chat/approve` | Real path is `POST /api/v1/chat/approve`. | ✅ (wrong path in doc) |
| SSE event `complete` | Real final event is `done` (or `hitl_pause` / `error`). | ✅ (wrong name in doc) |
| Sandboxed code interpreter | Off by default (`ENABLE_CODE_INTERPRETER`). Subprocess with clean env, timeout and POSIX `resource` limits (CPU, 512MB memory, file size, processes). **No network or filesystem isolation, and the `resource` limits do nothing on Windows.** | 🟡 |
| Long-term vector memory | Postgres + pgvector, and SQLite via `memory_chunks` + local cosine search (v0.1 #6). | ✅ |
| Persistent checkpointer | Postgres, Redis, or SQLite (`<name>.checkpoints.db`, v0.1 #6): approvals survive a restart. | ✅ |
| Tools: web search, weather, remember/recall, PDF+image RAG, Gmail, Calendar | Present (`web_search` via Tavily, weather, calculator, memory tools, PDF/image upload into memory, Gmail search/read/draft/send, calendar availability/create). | ✅ |
| Prompt-injection defence | `app/ai/guardrails.py`: untrusted-content wrapping, unforgeable delimiters, injection flagging, plus HITL on every side effect. | ✅ |
| Infra | FastAPI, Docker Compose, nginx frontend, pytest suite, eval suite with CI workflow (`evals.yml`), LangSmith tracing, model fallback. | ✅ |

## 2. Architecture decisions (vision §4.1)

| # | Requirement | Current state | Status | Release |
|---|---|---|---|---|
| 1 | Daemon and UI are separate processes, daemon autostarts | Backend is already a separate process; no autostart, no desktop UI | 🟡 | v0.3 |
| 2 | Localhost API needs an auth token from the keychain | Desktop mode: local token in the keychain, checked in `get_current_user`; Host check on top | ✅ | v0.1 (D-1, D-5) |
| 3 | Secrets in the OS keychain | Desktop mode: LLM keys, `JWT_SECRET_KEY`, `ENCRYPTION_KEY`, local token in the keychain. Server mode: env vars (unchanged); Google tokens encrypted in the DB | ✅ | v0.1 |
| 4 | LLM provider interface, one file per provider | `app/providers/` built (Groq, Ollama, generic OpenAI-compatible; fallback, backoff, breaker) in #20; agents still call `ChatGroq` in `app/ai/llm.py` until it is wired | 🟡 | v0.1: Groq + Ollama · v0.2: OpenAI + Anthropic |
| 5 | Storage behind an interface; SQLite + local vectors for desktop | SQL tables, checkpoints (`AsyncSqliteSaver`) and long-term memory (`memory_chunks`) all work on SQLite and Postgres | ✅ | v0.1 (D-3) |
| 6 | Plugin contract (manifest + router + component) | None | ❌ | v0.2 (D-15) |
| 7 | Platform layer for OS calls | `app/platform/` skeleton: per-OS classes, `~/.orbavel` folders, keychain, `Unsupported` results; guard test for OS imports | 🟡 | v0.1 skeleton ✅, Windows impls v0.3 (D-15) |
| 8 | Config in `~/.orbavel/config.toml`, data in `~/.orbavel/data/` | Desktop mode: `config.toml` defaults (env wins, secrets refused), SQLite in `~/.orbavel/data/`; `backend/.env` ignored (D-26) | ✅ | v0.1 |

## 3. Features (vision §3, §6)

| Feature | Status | Notes | Release |
|---|---|---|---|
| Multi-agent supervisor, streaming, HITL | ✅ | Keep API contracts stable | — |
| Model routing (small router model) | ✅ | `get_router_llm()` already separate from the worker model | — |
| History trimming | ✅ | `context_window()` trims what the model sees without deleting history | — |
| Per-turn cost + cache tokens | ✅ | Migration `0002`: `turn_metrics.cost_usd`, cache-read/write tokens; priced per model call in `iter_events`; shown by `/system/metrics` | v0.1 |
| Python packaging (`pyproject.toml`, `orbavel` console command) | ✅ | `pip install -e backend` → `orbavel --version` / `orbavel serve`; deps read from `requirements.txt`; ruff config in `pyproject.toml`. Import package is still `app` (D-24) | v0.1 |
| Database migrations (Alembic) | ✅ | `init_db()` runs `alembic upgrade head`; baseline `0001`; pre-Alembic databases adopted on first start; `render_as_batch=True` (D-12) | v0.1 |
| `pricing.json` | ✅ | `app/usage/pricing.json`: Groq list prices from console.groq.com (checked 2026-11-28); unknown models → no cost | v0.1 |
| AI Usage Tracker — Orbavel source | ✅ | `ai_usage` + `/usage/summary` + Insights page "AI spending": $ (API-equivalent), breakdown by source/model/project/day, cache savings, budget meter, forecast (#26, #28, Insights view) | v0.2 |
| AI Usage Tracker — Claude Code logs | ✅ | `app/usage/claude_code.py`: usage fields only, desktop mode only (D-6, D-28; #26) | v0.2 |
| `orbavel usage` CLI command | ✅ | Same queries as the Insights page; `--period`, `--by`, `--json` | v0.2 |
| Waste detector | ✅ | `app/usage/waste.py`: bloated context, low cache, unused cache writes, big model on small jobs (D-35) | v0.2.x |
| Baseline cost-per-task eval report | ❌ | Eval suite exists; add cost/tokens per task to its output | v0.2.x |
| Desktop shell (Tauri, hotkey, donut) | ❌ | | v0.3 |
| Health segment | ❌ | | v0.3 |
| Windows code sandbox | ❌ | Job Objects for memory/CPU/process limits + AppContainer with no network (D-10); keep the interpreter off on desktop until done | v0.3 |
| App usage + battery collectors | ❌ | | v0.4 |
| Semantic file search | ❌ | PDF extraction exists (`pypdf`) and can be reused | v0.5 |
| Mail: OTP card, classification, summary | 🟡 | Gmail tools exist; no OTP redaction in the tools, no `GET /api/v1/mail/otp` endpoint (D-7), no classification | v0.6 |
| Calendar: today/tomorrow, free slots | 🟡 | Availability tool exists | v0.6 |
| Watches (expected-reply tracking, vision §6.9) | ❌ | Needs: `watches` + `gmail_sync` tables (Alembic), `create_watch` tool with `interrupt()` preview (D-14), auto-suggest from sent mail, local matcher (thread → domain → company name), 5-min `history.list` poller in the scheduler, reply classifier, desktop notifications via `platform/`, 7-day follow-up draft sent only via `send_email` approval, Morning Brief section. Reuses Gmail tools, guardrails and OTP redaction | v0.6 |
| Morning Brief | ❌ | | v1.0 |
| Installer (unsigned first), uninstaller, `orbavel init`, auto-update | ❌ | signing after v1.0 (D-22) | v1.0 |
| Optimizer layer + before/after report | 🟡 | Routing and trimming exist; caching, compression, output trimming, semantic cache missing | v1.1 |
| macOS support | ❌ | `platform/macos.py`, launchd, notarized `.dmg` (vision §4.2) | v1.2 |
| Linux support | ❌ | `platform/linux.py`, systemd user service, AppImage/`.deb` (vision §4.2) | v1.3 |

## 4. Engineering process (vision §8)

| Item | Status | Notes |
|---|---|---|
| CI: pytest | ✅ | `ci.yml` |
| CI: frontend check + Docker build | ✅ | `ci.yml` |
| CI: evals | ✅ | `evals.yml` |
| CI: ruff | ✅ | `[tool.ruff]` in `backend/pyproject.toml` (E, F, W, I, B, UP; E501 and B008 ignored), lint job in `ci.yml` |
| CI: OS matrix (windows / macos / ubuntu) | ✅ | Backend tests on all three (D-9) |
| CI: Tauri build | ❌ | Windows in v0.3, macOS in v1.2, Linux in v1.3 |
| `docs/decisions.md` | ✅ | Created with this audit |

## 5. Code to reuse from the old team repo

| Task | Status | Release |
|---|---|---|
| Check the old team repo `sarthakkaushik927/AgentOS` (branch `backend-dev`) for the earlier token/cost tracking code (per-call token counts, cost calculation, pricing data). Reuse it in the v0.1 provider layer if it fits the current models and tests; otherwise note in [decisions.md](decisions.md) why it wasn't used. | ✅ Checked 2026-11-27: nothing to reuse (D-11) | v0.1 |

**Finding:** the old code (`api-1/app/main.py`, stream handler) only adds up `usage_metadata["input_tokens"]` and
`["output_tokens"]` per streamed run and returns the totals in the final SSE event. There is no cost calculation,
no pricing data, no cache-token handling and no storage. The current repo already does the same and more
(`turn_metrics`), so cost tracking is built fresh in the provider layer.

## 6. Work order (agreed 2026-11-27)

One small commit per item, in this order. Workflow (since 2026-11-29): every change is pushed straight to `main` (no PRs) after `ruff`, `pytest` and, for frontend changes, `npm run check` pass locally; database migrations and auth/security changes are announced first and pushed once the owner says ok. Render and Vercel deploy on push, so local checks are the gate. Order:

| # | Item | Notes |
|---|---|---|
| 1 | Step 0: old-repo check | ✅ Done (§5) |
| 2 | Fix the `gmail-send` eval failure | ✅ Done (#3; 3/3 on gpt-oss-120b and gpt-oss-20b) |
| 3 | v0.1 #1: ruff + CI on Windows / macOS / Ubuntu | ✅ Done (#6) |
| 4 | Migrate `create_react_agent` → `langchain.agents.create_agent` | Run the full eval set before and after (`--pin-primary`); HITL pause / approve / edit tests must pass; no merge on any regression. Baseline not started yet (Groq quota) |
| 5 | v0.1 #2: packaging (`pyproject.toml`, `orbavel` command) | ✅ Done |
| 6 | v0.1 #3: Alembic migrations | ✅ Done (`render_as_batch=True`) |
| 7 | v0.1 #5: cost + cache-token columns on `turn_metrics`, `pricing.json` | ✅ Done (migration `0002`) |
| 8 | v0.1 #4: provider interface | Generic OpenAI-compatible provider, `groq.py` as a thin wrapper, Ollama; fallback across providers, backoff + `Retry-After`, circuit breaker, friendly limit messages (vision §4.3, D-17). OpenAI + Anthropic in v0.2. 🟡 Part 1 done (#20, not wired); part 2 (wiring, settings, messages in chat, eval) after #4 |
| 9 | v0.1 #6: SQLite checkpointer + local vector store | ✅ Done (migration `0003`) |
| 10 | v0.1 #7: `platform/` skeleton + desktop mode (local user, keychain for the localhost token **and LLM keys**, Host check, `config.toml`) | ✅ Done (platform skeleton + desktop mode PRs) |
| next | v0.2 starts with the plugin contract | Must land before v0.3 (D-15) |
| — | README: "Known limitations (demo instance)" for the Render deployment | ✅ Done (#5 via #8) |

## 7. Traceability: vision → release → status

Every feature and rule in [AGENTOS_VISION.md](AGENTOS_VISION.md), mapped to its release.
Status: ✅ done · 🟡 partial · ❌ not started · 🔄 in an open PR · 🔁 standing rule (applies to every release).
**Post-v1.0 / not planned** = no release in the vision's §7 plan; parked until explicitly scheduled (decided 2026-11-27). Listed together in §7.9; "Proposed" notes are suggestions only.

### 7.1 Core agent (§2, §3.1)
| Item | § | Release | Status | Notes |
|---|---|---|---|---|
| Multi-agent supervisor + 5 workers | 3.1 | existing | ✅ | |
| Real-time SSE streaming | 3.1 | existing | ✅ | |
| HITL confirm / reject / edit | 3.1 | existing | ✅ | |
| Checkpoints survive restart — Postgres/Redis | 3.1 | existing | ✅ | |
| Checkpoints survive restart — SQLite | 3.1, 4.1.6 | v0.1 | ✅ | `AsyncSqliteSaver` in `<name>.checkpoints.db`; restart test |
| Long-term memory — Postgres/pgvector | 3.1 | existing | ✅ | |
| Long-term memory — SQLite / local vectors | 3.1, 4.1.6 | v0.1 | ✅ | `memory_chunks` (rev `0003`), numpy cosine, per user |
| Episodic audit logs | 3.1 | existing | ✅ | no tokens/cost (by design; cost goes in `turn_metrics`) |
| Tools: web, weather, calculator, PDF/image, Gmail, Calendar | 3.1 | existing | ✅ | |
| Model fallback chain | 2 | existing | ✅ | |
| Tracing: LangSmith | 2 | existing | ✅ | opt-in via env |
| Tracing: Langfuse | — | **Post-v1.0 / not planned** | ❌ | D-23 |
| Follow-up replies routed to the asking worker (`gmail-send` eval) | — | v0.1 step 2 | ✅ #3 | 3/3 on gpt-oss-120b; 3/3 on gpt-oss-20b (primary only, 2026-11-27) |
| `create_agent` migration (LangGraph 2.0 readiness) | — | v0.1 | ❌ | full evals before/after; blocked on Groq daily quota |
| Sandboxed code interpreter — POSIX limits | 3.1, 6.8 | existing | 🟡 | macOS crash fixed in #6; limit kills reported as errors (#10) |
| Sandboxed code interpreter — Windows (Job Objects + AppContainer) | 6.8 | v0.3 | ❌ | interpreter stays off in desktop mode until then |
| Sandboxed code interpreter — macOS / Linux | 4.2 | v1.2 / v1.3 | ❌ | |

### 7.2 Desktop segments (§3.2, §6)
| Item | § | Release | Status | Notes |
|---|---|---|---|---|
| Radial UI + global hotkey (default `Alt+Shift+Space`, failure prompt) | 3.2 | v0.3 | ❌ | |
| 💬 Chat segment | 3.2 | v0.3 | ❌ | web chat ✅ |
| ⚠️ Health segment + rules engine (disk / RAM / CPU rules) | 3.2, 6.6 | v0.3 | ❌ | built after the scheduler and system collector (same release) |
| Health battery-health rule (< 80%) | 6.6 | v0.4 | ❌ | ships with the battery collector |
| 🤖 AI Usage segment | 3.2, 6.2 | v0.2 | ✅ | Insights page "AI spending" section (web UI); the desktop segment comes with the v0.3 shell |
| 📊 Usage segment | 3.2 | v0.4 | ❌ | |
| 🔍 Search segment | 3.2, 6.3 | v0.5 | ❌ | |
| 📧 Mail segment: OTP card, summary, classification | 3.2, 6.4 | v0.6 | ❌ | Gmail tools exist |
| 👀 Watches | 3.2, 6.9 | v0.6 | ❌ | spec in §6.9, D-14 |
| 📅 Calendar segment | 3.2, 6.5 | v0.6 | 🟡 | availability tool exists |
| 🌅 Morning Brief (< 3 s first paint, watches section) | 3.2, 6.7 | v1.0 | ❌ | |

### 7.3 Privacy & safety (§3.3)
| Item | § | Release | Status | Notes |
|---|---|---|---|---|
| 100% local storage (desktop mode) | 3.3 | v0.1 → | ✅ | desktop mode: SQLite tables, checkpoints and memory in `~/.orbavel/data/`; only LLM / Google / web calls leave the machine |
| OTPs never sent to the LLM; redaction inside Gmail tools | 3.3, 6.4 | ahead of v0.6 | ✅ #9 | `redact_codes()` → `[REDACTED_CODE]` in `search_emails` / `read_email_content` |
| `GET /api/v1/mail/otp` non-LLM endpoint | 6.4 | v0.6 | ❌ | D-7 |
| Sensitive files excluded from the search index | 3.3 | v0.5 | ❌ | |
| Claude Code logs: usage fields only | 3.3 | v0.2 | ✅ | `app/usage/claude_code.py`; test checks no content is stored (D-6, D-28) |
| Untrusted tool output (prompt-injection defence) | 3.3 | existing | ✅ | `guardrails.py` |
| Localhost token + Host-header check (in addition, not instead) | 3.3, 4.1.2 | v0.1 | ✅ | D-5; tested: right token + wrong host → 403, right host + no token → 401 |
| No telemetry | 3.3 | 🔁 | ✅ | none sent today |
| Data retention: 30-day delete for system samples | 3.3, 6.1 | v0.3 | ❌ | daily cleanup job on the scheduler |
| Data retention: daily aggregates for all collectors | 3.3 | **Post-v1.0 / not planned** | ❌ | Proposed: v0.4 with the collectors |
| `orbavel wipe` | 3.3 | v1.0 | ❌ | |

### 7.4 Open source & distribution (§3.4)
| Item | § | Release | Status | Notes |
|---|---|---|---|---|
| Packaging (`pyproject.toml`, `orbavel` command) | — | v0.1 | ✅ | `orbavel serve`; CI installs it and runs `orbavel --version` (D-24) |
| One-command install (ps1 / sh / `uv tool install`) | 3.4 | v1.0 | ❌ | needs packaging (v0.1) + PyPI publish |
| Downloadable installer, unsigned, with bypass steps in docs | 3.4 | v1.0 | ❌ | D-22 |
| Code signing (installer + Tauri binary) | 3.4 | **Post-v1.0 / not planned** | ❌ | after v1.0 (D-22) |
| Auto-update | 3.4 | v1.0 | ❌ | |
| Uninstaller (app, autostart entry, optional data + keychain removal) | 3.4 | v1.0 | ❌ | |
| `orbavel init` wizard | 3.4 | v1.0 | ❌ | |
| BYOK — Groq + Ollama | 3.4 | v0.1 | 🟡 | Groq key in the keychain (desktop mode); Ollama provider built, not wired (D-13, D-27) |
| Generic OpenAI-compatible provider (`groq.py` wraps it) | 3.4, 4.3 | v0.1 | 🟡 | built in `app/providers/` (#20), not wired yet (D-17, D-27) |
| Fallback across providers (Groq → other keys → Ollama last) | 4.3 | v0.1 | 🟡 | built (#20), not wired; live app still falls back only between Groq models |
| Retry with exponential backoff, `Retry-After` respected | 4.3 | v0.1 | 🟡 | daily limits not retried; built (#20), not wired yet |
| Circuit breaker per provider/model | 4.3 | v0.1 | 🟡 | built (#20), not wired yet |
| Friendly limit messages with reset time | 4.3 | v0.1 | 🟡 | texts built (`providers/messages.py`, #20); chat still shows a generic "rate limit reached" until wired |
| BYOK — OpenAI + Anthropic | 3.4 | v0.2 | 🟡 | `OpenAIProvider`, `AnthropicProvider` built and tested, not wired yet (D-34) |
| Plugin contract (built-ins use it) | 3.4, 4.1.7 | **v0.2** | ❌ | moved from v0.3 (D-15) |
| Community plugin loading + plugin author docs | 3.4 | **Post-v1.0 / not planned** | ❌ | contract is v0.2, but loading third-party plugins and documenting it are not planned. Proposed: v1.0 docs |
| Windows first, macOS v1.2, Linux v1.3 | 3.4, 4.2 | v0.1–v1.3 | 🟡 | D-9 |
| MIT license | 3.4 | v0.2 | ✅ | `LICENSE` (D-20) |
| Launch kit: `CONTRIBUTING.md`, root `SECURITY.md`, issue/PR templates | 3.4 | v0.2 | ✅ | D-20. Turn on private vulnerability reporting when the repo goes public (SECURITY.md points to it) |
| Launch kit: `good first issue` labels on starter issues | 3.4 | v0.2 | ✅ | #21–#25 |
| Launch kit: README with install steps + demo GIF | 3.4 | v0.2 | 🟡 | install steps, license and contributing links ✅; demo GIF needs recording; demo video stays in v1.0 |
| Works without an LLM key (usage, health, search, OTP card, CLI) | 3.6 | v0.1 → | 🟡 | no-key CI test ✅ (`tests/test_no_key.py`): app starts, keyless endpoints work, chat 503; extend per release as keyless segments ship (D-21) |
| Local embeddings for search without a key or Ollama | 3.6, 6.3 | v0.5 | ❌ | Ollama if present, else a bundled in-process model (D-21) |
| Product name in one constant (rename-ready: CLI, `~/.<name>/`, keychain, env prefix, UI) | — | v0.2 | ✅ | `app/core/brand.py`, `frontend/src/brand.ts`, `tests/test_brand.py` (D-31); stored ids stay fixed; agent prompt renamed after the evals |
| Rename to the final name + public launch (repo public, launch kit, demo video) | — | v1.0 | ❌ | D-31, D-32 |
| Standalone packages: providers | — | after v1.0 | 🟡 | self-contained, relative imports, enforced by `tests/test_package_boundaries.py` (D-33); own `pyproject` when published |
| Standalone packages: usage tracker | — | after v1.0 | 🟡 | self-contained: own tables, pricing, settings as arguments; Orbavel glue in `app/core/usage_sources.py`; enforced by the boundary test (D-33); own `pyproject` when published |
| Standalone packages: file search, health/collectors | — | after v1.0 | ❌ | built self-contained from the start in v0.3 / v0.5 (D-33) |

### 7.5 Token optimization (§3.5)
| Item | § | Release | Status | Notes |
|---|---|---|---|---|
| Level 1 — track (cost + cache tokens, `pricing.json`) | 3.5, 6.2 | v0.1 data, v0.2 UI | ✅ | data (migrations `0002`, `0004`) and the Insights "AI spending" view |
| Level 2 — waste detector | 3.5 | v0.2.x | ✅ | 4 usage-based detectors (D-35): API `/usage/waste`, `orbavel usage --waste`, Insights card; content-based checks are out of scope (D-6) |
| Baseline cost/tokens per task on the eval set | 3.5 | v0.2.x | ❌ | |
| Level 3 — model routing | 3.5 | existing | ✅ | |
| Level 3 — history compression | 3.5 | v1.1 | 🟡 | trimming exists, no summary |
| Level 3 — prompt caching, output trimming, semantic cache, RAG over stuffing | 3.5 | v1.1 | ❌ | |
| Before/after report in README (≥ 40% cost, ≤ 2 pts accuracy) | 3.5, 9 | v1.1 | ❌ | |

### 7.6 Architecture decisions (§4.1, §4.2, §5)
| Item | § | Release | Status | Notes |
|---|---|---|---|---|
| 1. Daemon / UI separate, autostart | 4.1.1 | v0.3 | 🟡 | backend is already a separate process |
| 2. Localhost auth token in keychain | 4.1.2 | v0.1 | ✅ | `orbavel token` |
| 3. One identity model, two modes | 4.1.3 | v0.1 | ✅ | D-1: local token → fixed local user via `get_current_user` |
| 4. Secrets in OS keychain — localhost token | 4.1.4 | v0.1 | ✅ | |
| 4. Secrets in OS keychain — LLM API keys | 4.1.4, 4.3 | v0.1 | ✅ | `orbavel keys set groq`; read at startup in desktop mode (D-18) |
| 4. Secrets in OS keychain — Google tokens | 4.1.4 | **Post-v1.0 / not planned** | ❌ | only the localhost token is planned. Proposed: v0.1 #7 for desktop mode, `orbavel init` writes them (v1.0) |
| 5. Provider interface | 4.1.5 | v0.1 | 🟡 | Groq + Ollama built in `app/providers/`; wiring after the `create_agent` migration |
| 6. Storage interface | 4.1.6 | v0.1 | ✅ | tables, checkpoints and memory all dual-DB (SQLite / Postgres) |
| 7. Plugin contract | 4.1.7 | **v0.2** | ❌ | **before v0.3 ✔** (D-15) |
| 8. `platform/` layer — skeleton | 4.1.8, 4.2 | **v0.1** | ✅ | **before v0.3 ✔** (D-15): folders, keychain, per-OS stubs |
| 8. `platform/` — Windows implementations | 4.2 | v0.3 (autostart, notifications, startup apps, updates), v0.4 (foreground app, battery) | ❌ | |
| 8. `platform/` — macOS / Linux | 4.2 | v1.2 / v1.3 | ❌ | |
| 9. `~/.orbavel/config.toml` + data dir | 4.1.9 | v0.1 | ✅ | D-26 |
| Alembic migrations (`render_as_batch=True`) | — | v0.1 | ✅ | tested on fresh + legacy SQLite and Postgres (D-12) |
| Desktop notifications (with priority) | 4.2 | v0.3 | ❌ | assigned via the v0.3 Windows platform row |
| First-unlock detection | 4.2, 6.7 | v1.0 | ❌ | for the Morning Brief |
| Scheduler (`scheduler/`, minimal) | 4, 5, 6.10 | v0.3 | ❌ | before the Health segment; reused by v0.4 collectors, v0.6 Watches polling, v1.0 brief (D-16) |
| `apps/desktop/` Tauri app | 5 | v0.3 | ❌ | |
| `scripts/` installers | 5 | v1.0 | ❌ | |

### 7.7 Feature specs (§6)
| Item | § | Release | Status | Notes |
|---|---|---|---|---|
| System collector (psutil every 30 s: CPU / RAM / disk → SQLite) | 6.1 | v0.3 | ❌ | before the Health segment; 30-day retention |
| App-usage collector (5 s, hashed titles) | 6.1 | v0.4 | ❌ | |
| Battery-health collector | 6.1 | v0.4 | ❌ | |
| `ai_usage` table, sources 1 (Orbavel) + 2 (Claude Code) | 6.2 | v0.2 | 🟡 | data layer (revision `0004`, #26) and reports (`/usage/summary`, `orbavel usage`, #28) and the Insights view ✅ |
| `ai_usage` source 3: provider usage/cost APIs (admin key) | 6.2 | **Post-v1.0 / not planned** | ❌ | Proposed: v0.2.x, optional |
| `ai_usage` source 4: web chat time from app usage | 6.2 | **Post-v1.0 / not planned** | ❌ | needs the v0.4 collector. Proposed: v0.4 |
| Budget alerts + weekly forecast | 6.2 | v0.2 | ✅ | status + forecast in `/usage/summary`, `orbavel usage` and the Insights budget meter (D-29); desktop notifications only from v0.3 |
| `orbavel usage` CLI | 6.2 | v0.2 | ✅ | `--period`, `--by`, `--json`; desktop mode, works without the server |
| Semantic search: watcher, extractors, embeddings, hybrid + rerank | 6.3 | v0.5 | ❌ | |
| Search eval set: 30–50 labelled queries over a fixed sample folder (top-5 ≥ 80%) | 6.3, 9 | v0.5 | ❌ | |
| Mail classification (Gmail categories + LLM Important/FYI) | 6.4 | v0.6 | ❌ | |
| `docs/gmail-setup.md` (bring-your-own OAuth client) | 6.4 | v0.6 | ❌ | implied by v0.6 |
| Calendar today/tomorrow + free slots | 6.5 | v0.6 | 🟡 | |
| Watches: table, matcher, `history.list` poller, classifier, notifications, 7-day follow-up via HITL, brief | 6.9 | v0.6 | ❌ | |

### 7.8 Engineering process, metrics and rules (§7–§10, CLAUDE.md)
| Item | § | Release | Status | Notes |
|---|---|---|---|---|
| CI: ruff + Windows/macOS/Ubuntu backend matrix | 4.2, 8 | v0.1 | ✅ #6 | green on all three |
| CI: Tauri build per OS | 4.2, 8 | v0.3 / v1.2 / v1.3 | ❌ | |
| GitHub Projects board, one issue per feature | 8 | **Post-v1.0 / not planned** | ❌ | process only; set up any time |
| Conventional commits; Definition of Done | 8 | 🔁 | ✅ | |
| Metric: daily personal use 2 weeks | 9 | v1.0 | ❌ | |
| Metric: email classification accuracy in README | 9 | **Post-v1.0 / not planned** | ❌ | needs a labelled set. Proposed: v0.6 |
| Metric: daemon idle RAM < 200 MB | 9 | **Post-v1.0 / not planned** | ❌ | no measurement planned. Proposed: add a CI/benchmark check in v0.3 |
| Metric: brief first paint < 3 s | 6.7, 9 | v1.0 | ❌ | |
| Metric: 100+ stars | 9 | v1.0 | ❌ | |
| README "Known limitations (demo instance)" | — | v0.1 | ✅ | #5 via #8; update the quota line when the demo moves to 20/day |
| Demo: per-user quota 20 messages/day | 4.3 | v0.2 | 🟡 | enforced by `DAILY_MESSAGE_QUOTA`; owner sets `DAILY_MESSAGE_QUOTA=20` on Render (then update the README demo limits) |
| Demo: optional session-only BYOK (never stored, logged, traced or checkpointed) | 4.3 | v0.2 | ❌ | D-19; needs per-request model building, so it ships with the provider-layer wiring after the `create_agent` migration (D-30) |
| Demo: out-of-quota banner with reset time + "install it yourself" link | 4.3 | v0.2 | ✅ | `QuotaBanner` in the chat; link from `VITE_INSTALL_URL` |
| Dependency: Health battery rule needs the battery collector | 6.1, 6.6 | v0.4 | ✅ resolved | rule moved to v0.4 (decided 2026-11-27) |
| Vision §10 rules 1–8 | 10 | 🔁 | — | |
| CLAUDE.md rules 1–5 (JWT scoping, no `update_state` on paused threads, `interrupt()` previews, env vars in 3 places, docs in sync) | — | 🔁 | — | also apply in desktop mode |

### 7.9 Post-v1.0 / not planned

Parked until you schedule them (decided 2026-11-27). Each also appears in its group above.

| # | Item | § | Notes |
|---|---|---|---|
| 1 | Data retention: daily aggregates for all collectors | 3.3 | system samples already get a 30-day delete in v0.3 |
| 2 | Community plugin loading + plugin author docs | 3.4 | the contract itself is v0.2 |
| 3 | Secrets in OS keychain — Google tokens | 4.1.4 | LLM keys moved to v0.1 (D-18); Google tokens stay encrypted in the DB |
| 4 | `ai_usage` source 3: provider usage/cost APIs | 6.2 | optional |
| 5 | `ai_usage` source 4: web chat time from app usage | 6.2 | needs the v0.4 collector |
| 6 | GitHub Projects board | 8 | process only |
| 7 | Metric: email classification accuracy in README | 9 | needs a labelled set |
| 8 | Metric: daemon idle RAM < 200 MB | 9 | no measurement |
| 9 | Code signing (installer + Tauri binary) | 3.4 | v1.0 ships unsigned with bypass steps (D-22) |
| 10 | Langfuse tracing | — | LangSmith already exists; revisit if self-hosted tracing is wanted (D-23) |

### 7.10 Summary of flags
- **Post-v1.0 / not planned (10):** listed in §7.9. MIT license un-parked to v0.2 (D-20); code signing and Langfuse added (D-22, D-23). Keychain for LLM keys was un-parked to v0.1 (D-18); Google tokens stay parked.
- **Scaling and rate limits:** provider resilience in v0.1, demo protections in v0.2 (vision §4.3, D-17 to D-19).
- **Scheduler + system collector:** scheduled in v0.3, before the Health segment (decided 2026-11-27, D-16).
- **Ordering issue:** resolved — battery-health rule moved to v0.4 with the battery collector.
- **Risk today:** OTP redaction in Gmail tools — fixed in #9.
- **Plugin contract → v0.2 and `platform/` skeleton → v0.1:** both land before v0.3 (D-15).

## 8. Time estimates (2026-11-27)

Rough estimates in **working days** for one developer working full-time with AI help, including tests, docs and
review. **S** = under 1 day · **M** = 1–3 days · **L** = 4+ days. Update this table when an item is done or an
estimate turns out wrong.

| Release | Item | Size | Time |
|---|---|---|---|
| **v0.1** | `create_agent` migration + full eval before/after | M | 1–2 days (evals spread over 2 days because of Groq quota) |
| v0.1 | Packaging (`pyproject.toml`, `orbavel` command) | S | 0.5 day |
| v0.1 | Alembic migrations | M | 1 day |
| v0.1 | Cost + cache-token columns, `pricing.json` | S | 0.5–1 day |
| v0.1 | Provider layer (OpenAI-compatible base, Groq, Ollama, fallback, backoff, circuit breaker, limit messages) | **L** | 4–6 days · part 1 ✅ (#20); part 2 (wiring) 1–2 days left |
| v0.1 | SQLite checkpointer + local vector store | M | 2–3 days |
| v0.1 | `platform/` skeleton + desktop mode (keychain, Host check, `config.toml`) | M | 2–3 days |
| v0.1 | No-key CI test | S | 0.5 day |
| | **v0.1 total** | | **~12–17 days** |
| **v0.2** | Launch kit (LICENSE, CONTRIBUTING, SECURITY, templates, labels, README + GIF) | M | 1–2 days · files and starter issues ✅; demo GIF left |
| v0.2 | Plugin contract | M | 2–3 days |
| v0.2 | OpenAI + Anthropic providers | M | 1–2 days |
| v0.2 | AI Usage tracker + Claude Code parser + `orbavel usage` CLI | **L** | 5–7 days · ✅ done (#26, #28, Insights view) |
| v0.2 | Demo protections (quota, session-only key, banner) | M | 2 days · banner ✅; quota = Render setting; session key with the provider wiring (~1 day) |
| | **v0.2 total** | | **~11–16 days** |
| **v0.2.x** | Cost baseline on the eval set | S | 1 day |
| v0.2.x | Waste detector | **L** | 4–5 days |
| | **v0.2.x total** | | **~5–6 days** |
| **v0.3** | Tauri app + hotkey + radial menu | **L** | 7–10 days (new stack: Rust/Tauri) |
| v0.3 | Daemon autostart | S | 1 day |
| v0.3 | Scheduler | S | 1 day |
| v0.3 | System collector | S | 1 day |
| v0.3 | Health segment (disk / RAM / CPU) | M | 2 days |
| v0.3 | Chat segment | M | 2–3 days |
| v0.3 | Windows sandbox (Job Objects + AppContainer) | **L** | 4–6 days |
| | **v0.3 total** | | **~18–25 days** |
| **v0.4** | App-usage collector | M | 2–3 days |
| v0.4 | Battery collector | M | 1–2 days |
| v0.4 | Usage segment | M | 2–3 days |
| v0.4 | Battery health rule | S | 0.5 day |
| | **v0.4 total** | | **~6–9 days** |
| **v0.5** | Semantic search (file watcher, text extraction, local embeddings, hybrid search, reranking) | **L** | 8–12 days |
| v0.5 | Search eval set (30–50 queries) | M | 2 days |
| | **v0.5 total** | | **~10–14 days** |
| **v0.6** | Mail segment (OTP card + endpoint, summary, classification) | **L** | 5–7 days |
| v0.6 | Watches | **L** | 6–8 days |
| v0.6 | Calendar segment | M | 1–2 days |
| | **v0.6 total** | | **~12–17 days** |
| **v1.0** | Morning Brief | M | 3–4 days |
| v1.0 | Unsigned installer + bypass docs | M | 3–4 days |
| v1.0 | Uninstaller + `orbavel wipe` | M | 1.5–2.5 days |
| v1.0 | Auto-update | M | 2–3 days |
| v1.0 | `orbavel init` wizard | M | 2–3 days |
| v1.0 | Docs + demo video | M | 4 days |
| | **v1.0 total** | | **~16–21 days** |
| **v1.1** | Optimizer layer + before/after report | **L** | 8–12 days |
| **v1.2** | macOS | **L** | 8–12 days |
| **v1.3** | Linux | **L** | 8–12 days |

**Totals**

| Milestone | Working days | About |
|---|---|---|
| Up to **v0.2** (internal milestone; the public launch is now after v1.0, D-32) | 23–33 | 1–1.5 months |
| Up to **v1.0** | 90–125 | 4.5–6 months |
| Up to **v1.3** (everything) | 114–161 | 6–8 months |

**What could make it take longer**
- **Tauri (v0.3):** a new stack, so the first desktop build may take longer than estimated.
- **Groq quota:** every full eval run needs a fresh daily budget, which can add days of waiting.
- **Windows sandbox and semantic search:** the most technically uncertain items; treat their estimates as the least reliable.
- **Part-time work:** at about 3 hours a day, multiply the times by roughly 2.5.
