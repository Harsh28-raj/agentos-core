# Gap List — current code vs AGENTOS_VISION.md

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
| Long-term vector memory | Works only with Postgres + pgvector. On SQLite, `remember_fact` / `recall_fact` raise `MemoryUnavailable`. | 🟡 |
| Persistent checkpointer | Postgres or Redis. On SQLite it falls back to `MemorySaver`, so **paused approvals are lost on restart**. | 🟡 |
| Tools: web search, weather, remember/recall, PDF+image RAG, Gmail, Calendar | Present (`web_search` via Tavily, weather, calculator, memory tools, PDF/image upload into memory, Gmail search/read/draft/send, calendar availability/create). | ✅ |
| Prompt-injection defence | `app/ai/guardrails.py`: untrusted-content wrapping, unforgeable delimiters, injection flagging, plus HITL on every side effect. | ✅ |
| Infra | FastAPI, Docker Compose, nginx frontend, pytest suite, eval suite with CI workflow (`evals.yml`), LangSmith tracing, model fallback. | ✅ |

## 2. Architecture decisions (vision §4.1)

| # | Requirement | Current state | Status | Release |
|---|---|---|---|---|
| 1 | Daemon and UI are separate processes, daemon autostarts | Backend is already a separate process; no autostart, no desktop UI | 🟡 | v0.3 |
| 2 | Localhost API needs an auth token from the keychain | JWT auth for a multi-user web app; no local token, no Host-header check | ❌ | v0.1 (D-1, D-5) |
| 3 | Secrets in the OS keychain | Secrets come from env vars; Google tokens are encrypted in the DB | ❌ | v0.1 |
| 4 | LLM provider interface, one file per provider | All calls go to `ChatGroq` in `app/ai/llm.py` (with Groq-model fallback) | ❌ | v0.1: Groq + Ollama · v0.2: OpenAI + Anthropic |
| 5 | Storage behind an interface; SQLite + local vectors for desktop | SQL tables already run on SQLite; checkpoints and vector memory need Postgres | 🟡 | v0.1 (D-3) |
| 6 | Plugin contract (manifest + router + component) | None | ❌ | v0.3 |
| 7 | Platform layer for OS calls | None (no OS calls yet) | ❌ | v0.3 |
| 8 | Config in `~/.agentos/config.toml`, data in `~/.agentos/data/` | Config from env vars / `.env` | ❌ | v0.1 |

## 3. Features (vision §3, §6)

| Feature | Status | Notes | Release |
|---|---|---|---|
| Multi-agent supervisor, streaming, HITL | ✅ | Keep API contracts stable | — |
| Model routing (small router model) | ✅ | `get_router_llm()` already separate from the worker model | — |
| History trimming | ✅ | `context_window()` trims what the model sees without deleting history | — |
| Per-turn cost + cache tokens | ❌ | Needed by the tracker. Old team repo checked: nothing to reuse (§5, D-11) | v0.1 |
| Python packaging (`pyproject.toml`, `agentos` console command) | ❌ | Only `requirements.txt` today. Needed for `agentos usage` / `init` / `wipe` and `uv tool install agentos` | v0.1 |
| Database migrations (Alembic) | ❌ | Today `init_db()` runs `create_all` plus hand-written `ALTER TABLE ... ADD COLUMN IF NOT EXISTS`, which SQLite rejects. Use Alembic with `render_as_batch=True` so column changes work on SQLite (D-12) | v0.1 |
| `pricing.json` | ❌ | | v0.1 |
| AI Usage Tracker — AgentOS source | 🟡 | Insights page shows tokens per turn; no $, no by-model/project breakdown, no budgets/forecast | v0.2 |
| AI Usage Tracker — Claude Code logs | ❌ | Parse usage fields only (D-6) | v0.2 |
| `agentos usage` CLI command | ❌ | Same queries as the Insights page; `--period`, `--by`, `--json` | v0.2 |
| Waste detector | ❌ | | v0.2.x |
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
| Installer, `agentos init`, signing, auto-update | ❌ | | v1.0 |
| Optimizer layer + before/after report | 🟡 | Routing and trimming exist; caching, compression, output trimming, semantic cache missing | v1.1 |
| macOS support | ❌ | `platform/macos.py`, launchd, notarized `.dmg` (vision §4.2) | v1.2 |
| Linux support | ❌ | `platform/linux.py`, systemd user service, AppImage/`.deb` (vision §4.2) | v1.3 |

## 4. Engineering process (vision §8)

| Item | Status | Notes |
|---|---|---|
| CI: pytest | ✅ | `ci.yml` |
| CI: frontend check + Docker build | ✅ | `ci.yml` |
| CI: evals | ✅ | `evals.yml` |
| CI: ruff | ❌ | Not in `requirements-dev.txt` or CI |
| CI: OS matrix (windows / macos / ubuntu) | ❌ | Backend tests on all three from v0.1 (D-9) |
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

One PR per item, each reviewed before merge, in this order:

| # | Item | Notes |
|---|---|---|
| 1 | Step 0: old-repo check | ✅ Done (§5) |
| 2 | Fix the `gmail-send` eval failure | First confirm tools are bound on each model **before** `with_fallbacks()` |
| 3 | v0.1 #1: ruff + CI on Windows / macOS / Ubuntu | |
| 4 | Migrate `create_react_agent` → `langchain.agents.create_agent` | Run the full eval set before and after; HITL pause / approve / edit tests must pass; no merge on any regression |
| 5 | v0.1 #2: packaging (`pyproject.toml`, `agentos` command) | |
| 6 | v0.1 #3: Alembic migrations | `render_as_batch=True` for SQLite |
| 7 | v0.1 #5: cost + cache-token columns on `turn_metrics`, `pricing.json` | First Alembic migration |
| 8 | v0.1 #4: provider interface | Groq + Ollama only; OpenAI + Anthropic in v0.2 |
| 9 | v0.1 #6: SQLite checkpointer + local vector store | |
| 10 | v0.1 #7: desktop mode (local user, keychain token, Host check, `config.toml`) | |
| — | README: "Known limitations (demo instance)" for the Render deployment | Separate docs PR |
