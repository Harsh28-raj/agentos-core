# Decisions

Decisions not covered by [AGENTOS_VISION.md](AGENTOS_VISION.md). Rule: when unsure, pick the simpler,
more private option and record it here. Newest at the bottom.

## D-1 Desktop mode uses one fixed local user (2026-11-27)
**Decision:** In desktop mode the localhost token resolves, through `get_current_user`, to one fixed local
user record. All code keeps scoping by `user.id`.
**Why:** CLAUDE.md rule 1 (identity from auth, scope by `user.id`) stays true, the web version's multi-user
mode keeps working, and no feature needs a second code path.

## D-2 Keep `backend/` as the daemon; don't move folders (2026-11-27)
**Decision:** The target `daemon/` tree is built inside `backend/app/` (`providers/`, `platform/`,
`collectors/`, `indexer/`, `scheduler/`). The desktop app goes in `apps/desktop/`.
**Why:** Renaming `backend/` breaks Docker, Render, CI and every doc, and the vision forbids breaking the web
version. A rename can happen later as one mechanical PR if it is still wanted.

## D-3 SQLite mode needs its own checkpointer and vector store (2026-11-27)
**Decision:** Desktop storage = SQLite tables (already supported) + an async SQLite LangGraph checkpointer +
a local vector store (e.g. sqlite-vec), selected behind the storage interface. Postgres/pgvector stays the
server/Docker default.
**Why:** Today SQLite mode keeps checkpoints in memory (paused approvals are lost on restart, which breaks
HITL guarantees) and has no long-term memory.

## D-4 Ship the AI Usage Tracker before the desktop shell (2026-11-27)
**Decision:** Releases are reordered: foundations → tracker → waste detector → desktop shell. The tracker
ships on the existing backend and web frontend (Insights page).
**Why:** The tracker is the open-source launch hook and doesn't need Tauri. Parsing Claude Code logs alone is
already done by other tools, so the waste detector is the differentiator and should follow quickly.

## D-5 Localhost API checks the Host header (2026-11-27)
**Decision:** In desktop mode the API rejects requests whose `Host` is not `127.0.0.1:<port>` or
`localhost:<port>`, and CORS allows only the desktop app origin. This check is **in addition to** the localhost
auth token, never a replacement for it: every request must pass both, and a correct Host header without a valid
token is still rejected.
**Why:** Defence against DNS rebinding from a malicious web page. The token stops other local programs; the Host
check stops browser pages that try to reach the API through a rebound domain.

## D-6 Claude Code log parser reads usage fields only (2026-11-27)
**Decision:** The parser extracts model, token counts, timestamps, session id and project path. It never
stores prompts, responses or tool content.
**Why:** Those logs contain the user's full prompts and code.

## D-7 OTPs are redacted at the Gmail tool layer (2026-11-27)
**Decision:** `read_email_content` / `search_emails` replace detected OTP codes with `[REDACTED_CODE]` before the
text reaches any model (`app/ai/redaction.py`; shipped early, ahead of v0.6, because the chat agent already reads
email today). The OTP card gets codes from a separate non-LLM endpoint, `GET /api/v1/mail/otp`:
- normal auth (token + Host check), scoped by `user.id`
- not registered as a tool, so no agent can call it
- returns only codes detected in the last 10 minutes, with `Cache-Control: no-store`
- never writes codes to logs, episodic logs or metrics
**Why:** The existing Gmail agent sends email bodies to the LLM, so a segment-only rule would not hold, and the
UI still needs the real code.

## D-8 Release numbering after v1.0 (2026-11-27)
**Decision:** v1.1 = optimizer layer (was "v0.6 after v1.0"), v1.2 = macOS, v1.3 = Linux.
**Why:** Version numbers should only go up. Platforms come after the optimizer so the Windows product is
complete first.

## D-9 Cross-platform from day one, shipped one OS at a time (2026-11-27)
**Decision:** All OS calls go through the `platform/` interface from the first OS feature, paths use
`pathlib`/`platformdirs`, and the backend test job runs on Windows, macOS and Ubuntu from v0.1. Only Windows
implementations ship before v1.2.
**Why:** Keeps the macOS and Linux ports as additions instead of rewrites, and catches path/process bugs early.

## D-10 Windows sandbox uses Job Objects (2026-11-27)
**Decision:** The Windows code interpreter runs in a Job Object (memory, CPU time/rate, process count,
kill-on-close) inside an AppContainer with no network capability, via `pywin32` in `platform/windows.py`.
**Why:** Python's `resource` module doesn't exist on Windows, so today's limits do nothing there. Job Objects are
the native Windows way to enforce them.

## D-11 Old team repo: no cost-tracking code to reuse (2026-11-27)
**Decision:** Build cost tracking fresh in the v0.1 provider layer.
**Why:** `sarthakkaushik927/AgentOS` (`backend-dev`) only sums `usage_metadata` input/output tokens per streamed
run and sends the totals in the last SSE event. No cost, pricing, cache tokens or storage. The current
`turn_metrics` already covers that.

## D-12 Alembic for migrations, batch mode for SQLite (2026-11-27)
**Decision:** Schema changes go through Alembic with `render_as_batch=True` in `env.py`. The existing tables
become the baseline revision; the hand-written `ALTER TABLE` calls in `init_db()` are replaced.
**Why:** SQLite can't alter or drop most columns in place; batch mode recreates the table. The current
`ADD COLUMN IF NOT EXISTS` statements are Postgres-only.

## D-13 v0.1 providers are Groq and Ollama only (2026-11-27)
**Decision:** The v0.1 provider interface ships with Groq (today's provider) and Ollama (offline). OpenAI and
Anthropic follow in v0.2.
**Why:** Two providers, one cloud and one local, are enough to prove the interface; a smaller v0.1 ships sooner.

## D-14 Watches: local matching, approval to create, approval to follow up (2026-11-27)
**Decision:**
- `create_watch` pauses with `interrupt()` and a preview before saving, like `remember_fact`.
- Matching (thread ID → sender domain → company name) runs locally with no LLM; only a matched message is
  sent to a small model for classification, OTP-redacted and wrapped as untrusted content.
- The `watches` table gets a `user_id` column on top of the requested fields.
- Follow-up drafts after 7 days are suggestions only and are sent through `send_email` approval.
- Polling uses Gmail `history.list` with a per-user cursor, falling back to `messages.list` when the cursor expires.
**Why:** CLAUDE.md rules 1 and 3 (scope by user; side effects need a preview), fewer tokens, and no email ever
sent without the user seeing it.

## D-15 Plugin contract in v0.2, `platform/` skeleton in v0.1 (2026-11-27)
**Decision:** The `platform/` layer skeleton (abstract class, OS selection, "unsupported" results) ships in v0.1
with desktop mode, whose keychain and `~/.agentos/` path code are its first users. The plugin contract ships at
the start of v0.2; the AI Usage segment is the first one built on it. v0.3 only adds the Windows platform
implementations and the first desktop segments.
**Why:** Both must exist before v0.3, so the desktop shell builds on them instead of inventing ad-hoc paths that
need reworking later. Each lands with the first feature that actually uses it.

## D-16 Minimal in-daemon scheduler and system collector in v0.3 (2026-11-27)
**Decision:** v0.3 adds, before the Health segment, a minimal scheduler that runs periodic async jobs inside the
daemon (no separate service, no stored job state, overlapping runs skipped) and a system collector that samples
CPU, RAM and disk with `psutil` every 30 s into SQLite, deleting samples older than 30 days. Health ships with disk,
RAM and CPU rules; the battery rule stays in v0.4 with the battery collector.
**Why:** The Health rules need data and a polling loop. The same scheduler is reused by the usage collectors
(v0.4), Watches polling (v0.6) and the Morning Brief (v1.0), so it is kept small and generic.

## D-17 Provider resilience and a generic OpenAI-compatible provider (2026-11-27)
**Decision:** `providers/base.py` implements fallback across providers in the user's order (Groq → other configured
providers → Ollama last), retries transient errors with exponential backoff + jitter (max 3, cap 30 s) honouring
`Retry-After`, never retries daily-limit errors, and keeps an in-memory circuit breaker per provider/model (open after
3 failures or a daily-limit error, until the reset time or 60 s, then one trial call). A generic `openai_compat.py`
provider covers any OpenAI-style API; `groq.py` is a thin wrapper on it. Limit errors produce a friendly message with
the reset time.
**Why:** Each install has its own quota (BYOK), so resilience is about never leaving one user stuck. Multiple keys for
one account don't help (limits are per organization); other providers and Ollama do. One compatible provider file
gives users many hosts at once.

## D-18 LLM keys in the OS keychain from v0.1 (2026-11-27)
**Decision:** Un-parked from post-v1.0. Desktop mode (v0.1 #7) stores the user's LLM keys in the keychain with the
same code as the localhost token. Google tokens stay encrypted in the database and remain parked.
**Why:** BYOK is how AgentOS scales; keys must never sit in plain-text config.

## D-19 Demo protections (2026-11-27)
**Decision:** The public demo gets a 20 messages/day per-user quota, optional session-only BYOK and an out-of-quota
banner with the reset time and an "install it yourself" link. Session keys stay in browser session memory, go with
each request, are used for that request only, and are never stored, logged, traced (LangSmith) or written into
`RunnableConfig`/checkpoints. Ships in v0.2, before the open-source launch brings traffic; the quota change is
config-only and can happen sooner.
**Why:** The demo is the only place one key is shared by everyone.

## D-20 MIT license and a launch kit in v0.2 (2026-11-27)
**Decision:** Un-parked. v0.2 adds an MIT `LICENSE`, `CONTRIBUTING.md`, a root `SECURITY.md` for vulnerability
reports (the internal rules stay in `docs/SECURITY.md`), issue and PR templates, `good first issue` labels on a
starter set of issues, and a README with install steps and a demo GIF.
**Why:** v0.2 is the open-source launch; without a license the code isn't legally reusable, and contributors need
a clear way in.

## D-21 Works without an LLM key (2026-11-27)
**Decision:** The daemon starts and the AI Usage tracker, waste detector, Usage, Health, search, OTP card, cached
brief cards and `agentos usage` work with no key. Only chat/agents and LLM-based mail features (summaries,
Important/FYI, Watches classification, brief summary) need a key or Ollama, and they degrade with a clear message.
Search embeddings run locally (Ollama if present, else a bundled in-process model). A no-key CI test exists from v0.1.
**Why:** A first-run user should get value before configuring anything, and most segments don't need an LLM.

## D-22 Unsigned builds first, code signing after v1.0 (2026-11-27)
**Decision:** v1.0 ships unsigned installers with documented bypass steps and includes an uninstaller. Code signing
is parked until after v1.0.
**Why:** Signing certificates cost money and setup time; documented bypass steps are enough for early adopters.

## D-23 Langfuse tracing parked (2026-11-27)
**Decision:** Not scheduled. LangSmith tracing stays as the existing opt-in option.
**Why:** A second tracer adds scope without helping the v0.2.x waste detector, which uses AgentOS's own usage data.
Revisit if self-hosted tracing is wanted for local-first privacy.

## D-24 Packaging: one dependency list, import package stays `app` for now (2026-11-28)
**Decision:** `backend/pyproject.toml` defines the `agentos` distribution and the `agentos` command
(`app.cli:main`). Its dependencies are read from `requirements.txt`, which Docker and Render keep using, so there is
one list of pins. The ruff config moved into `[tool.ruff]`. The import package stays `app` (a namespace package);
renaming it to `agentos` is deferred until before the first PyPI release (v1.0), because it touches every import,
including the agent code.
**Why:** Gives every planned CLI command a home now without changing deployments or the agent code during the
`create_agent` migration. A generic top-level `app` package is fine for editable/dev installs, not for PyPI.

## D-25 SQLite memory: brute-force cosine in numpy, not sqlite-vec (2026-11-28)
**Decision:** In SQLite mode, long-term memory stores L2-normalised float32 embeddings in `memory_chunks` (Alembic
revision `0003`) and searches the user's own rows with a numpy dot product. The SQLite checkpointer writes to a
separate `<name>.checkpoints.db` (WAL).
**Why:** sqlite-vec needs Python's `sqlite3` to allow loadable extensions, which some builds (macOS system Python,
pyenv) disable, breaking the cross-platform goal. Personal-scale memory (thousands of chunks) searches in
milliseconds without an index. Revisit with sqlite-vec or an ANN index if memory grows past ~100k chunks. A separate
checkpoint file avoids "database is locked" between checkpoint writes and the app's own writes.

## D-26 Desktop mode ignores backend/.env (2026-11-28)
**Decision:** With `AGENTOS_MODE=desktop`, `config.py` does not call `load_dotenv()`. Settings come only from real
environment variables, `~/.agentos/config.toml` and the OS keychain. The mode itself may still be set in `.env`.
**Why:** Found while testing desktop mode: `.env` was loaded first, so its server `DATABASE_URL` (the Neon database)
won over the desktop SQLite default and a local test run reached the server database. A server configuration must
never steer a desktop daemon. `tests/test_desktop_mode.py::test_desktop_mode_never_reads_backend_env` guards this.

## D-27 Provider layer: Ollama via its OpenAI endpoint, Groq keeps `ChatGroq`, built before wiring (2026-11-27)
**Decision:** `app/providers/` is built and tested on its own first and wired into `llm.py` only after the
`create_agent` migration, followed by an eval run. `ollama.py` uses Ollama's OpenAI-compatible endpoint through the
generic provider (no `langchain-ollama` dependency). `groq.py` takes its base URL and error parsing from the provider
layer but still builds `ChatGroq`. Providers take settings as arguments; env vars, `config.toml` and keychain lookups
come with the wiring PR. A transient error whose `Retry-After` is longer than the 30 s backoff cap opens the breaker
for that long and moves on instead of sleeping. A request-specific error (e.g. a failed tool call) moves on without
counting against the breaker.
**Why:** Keeps the agent code and the request format unchanged until the baseline and "after" evals are done, so the
evals measure the `create_agent` migration alone. One OpenAI-style code path covers Ollama and every compatible host
with one extra dependency (`langchain-openai`). Making a user wait minutes for one provider when another can answer
is worse than switching.

## D-28 AI usage data: one table, Claude Code read only in desktop mode (2026-11-28)
**Decision:** `ai_usage` holds usage from every source with a `user_id`. AgentOS turns are copied from `turn_metrics`
(by id watermark; turns are never updated). Claude Code usage is imported from `~/.claude/projects/**/*.jsonl` (or
`CLAUDE_CODE_DIR`) **only in desktop mode**, for the local user. Each API reply is one row keyed by its message id;
a reply logged several times while streaming keeps its largest token counts. `input_tokens` includes cache reads and
writes, as in `turn_metrics` (Anthropic reports them separately). Costs use list prices from `pricing.json`, with
1-hour cache writes priced separately, and are shown as API-equivalent cost.
**Why:** On a server, log files on disk belong to whoever runs the server, never to the signed-in user (CLAUDE.md rule
1). Keying by message id makes re-reads and partial lines safe; counting each log line would roughly double the
totals (about 2.3 lines per reply in real logs). Subscription users don't pay list prices, but the API-equivalent
cost is what makes waste visible and comparable across tools.

## D-29 Usage reports: budgets in settings, periods in the user's timezone, refresh on read (2026-11-28)
**Decision:** Budgets are two settings, `USAGE_BUDGET_WEEKLY_USD` and `USAGE_BUDGET_MONTHLY_USD` (0 = off), applied per
user: warning at 80%, over at 100%, plus whether the linear forecast will go over. Days, weeks (starting Monday) and
months follow `DEFAULT_TIMEZONE`. There is no background job: each `/usage/summary` call and each `agentos usage` run
first syncs new AgentOS turns and (desktop mode) new Claude Code lines, which is incremental and takes milliseconds.
`agentos usage` reads the local desktop database directly and only works in desktop mode.
**Why:** Settings avoid a migration and a settings UI before anyone needs per-user budgets on the demo; a budget table
can come later. Users think in their own days. The scheduler arrives in v0.3 (D-16); until then refresh-on-read keeps
numbers current without one. The CLI must work with the server stopped (vision §6.2).

## D-30 Session-only demo key ships with the provider wiring (2026-11-29)
**Decision:** Of the demo protections (D-19), the out-of-quota banner ships now and the 20 messages/day quota is a
Render setting (`DAILY_MESSAGE_QUOTA=20`). The optional session-only key moves to the provider-layer wiring, after the
`create_agent` migration: the per-request key becomes one more candidate (or the only one) for that request's
`ResilientChat`, with LangSmith tracing off for that run, and is never stored, logged or checkpointed.
**Why:** Using a visitor's key means building the chat model per request, which changes `app/ai/llm.py`, frozen until
the `create_agent` baseline and "after" evals are done. Building it twice (now in `llm.py`, again in the provider
layer) would be wasted work.

## D-31 The product name lives in one constant; rename before launch (2026-11-29)
**Decision:** "AgentOS" is a working name: it is too common and taken on PyPI, so name and logo change before the
public launch. Until then the name is kept in one constant (planned: `app/core/brand.py` with `NAME`, `DISPLAY_NAME`,
`ENV_PREFIX`), and everything user-facing reads from it: the CLI command, the `~/.<name>/` config and data folder, the
keychain service name, environment-variable prefixes (old names accepted as aliases for one release), the API title
and UI text. A rename is then the constant plus the `name` and script entry in `pyproject.toml` (which cannot read a
Python constant) and the import-package rename already planned before PyPI (D-24). Stored identifiers are **not**
renamed: the checkpoint thread-key prefix `agentos_new:`, the `ai_usage.source` value `agentos`, the desktop local
user's email `local@agentos.desktop` and the browser key `agentos_thread_<user>` are data, and changing them would
orphan saved conversations, usage history or local data, so they stay as fixed internal constants. Implemented:
`app/core/brand.py` and `frontend/src/brand.ts` (index.html is filled from it at build time); `tests/test_brand.py`
fails on any new literal name outside an allow-list. The agent prompt ("You are AgentOS") stays literal until the
`create_agent` evals are done and is renamed with the product.
No final logo or brand assets are designed yet.
**Why:** The rename is certain but the new name isn't; one constant makes it a small, reviewable change instead of a
hunt through about 20 call sites, without risking stored data.

## D-32 Launch publicly after v1.0, not at v0.2 (2026-11-29)
**Decision:** Complete the project end-to-end through v1.0 first, then launch publicly. v0.2 is no longer the
open-source launch: v0.1 to v0.6 are internal milestones, the repo stays private, and the launch kit (license,
contributing guide, templates, starter issues, README, demo video) is finished and published at the v1.0 launch,
together with the rename (D-31). The existing public web demo stays online with its quota and banner (D-19, D-30).
**Why:** The owner wants the full product, desktop app included, to be the first thing people see. This replaces the
"open-source launch hook" timing of D-4 and D-20; their content (tracker first, MIT license, launch kit) stays.

## D-33 Standalone packages: usage, file search, health/collectors, providers (2026-11-29)
**Decision:** After v1.0 these four are also published as standalone packages. They are built now as self-contained
modules: no imports from agent code (`app/ai`), core (`app/core`), database models (`app/db`) or routers; minimal
dependencies; their own tests. The main app depends on them, never the reverse: it passes settings, sessions and
callbacks in. Status: `app/providers` and `app/usage` meet this. `app/usage` owns its tables (`models.metadata`, merged into the
app's migrations by `app.db.models.all_metadata()`), its pricing data and its Claude Code importer, and takes the
timezone, budgets and source labels as arguments; AgentOS's own glue (its chat-turn source, the desktop-only rule)
is `app/core/usage_sources.py`. `tests/test_package_boundaries.py` fails if either package imports anything but
itself (relative imports), the standard library and its listed dependencies. File search and health/collectors are
added to that test when they are built.
**Why:** Separate packages reach people who will never install the whole assistant, and the boundary keeps each
piece testable and swappable. Enforcing it from the first line is far cheaper than untangling it after v1.0.

## D-34 OpenAI and Anthropic providers: pinned to the current LangChain core, "out of credit" is its own error (2026-11-29)
**Decision:** `app/providers/openai.py` (thin wrapper on the OpenAI-compatible provider) and `app/providers/anthropic.py`
(`ChatAnthropic`) join the provider package, not wired yet. `langchain-anthropic` is pinned to 1.7.9, the newest release
that works with `langchain-core` 1.7.3; the latest one would upgrade the core, which changes the agents' runtime
before the `create_agent` evals. Neither provider sends sampling parameters: current Claude models and OpenAI's
reasoning models reject `temperature` (the generic provider now treats `temperature=None` as "send none"; Groq keeps
0). A new `ErrorKind.QUOTA` covers "out of credit / over the spend limit" (OpenAI `insufficient_quota`, which was
filed as a daily limit before, and Anthropic's "credit balance is too low"): never retried, breaker opens, and the
message says so instead of promising a reset. Anthropic 429s are per-minute; with no `Retry-After` the wait comes
from the soonest `anthropic-ratelimit-*-reset` header.
**Why:** Keeps the eval baseline valid, avoids requests the providers would reject, and tells users the truth about
why a provider stopped (credit runs out until someone pays; a daily limit resets by itself).

## D-35 Waste detector: usage-only detectors, upper-bound estimates (2026-11-29)
**Decision:** The waste detector (`app/usage/waste.py`, part of the self-contained usage package) uses only stored
usage fields, so it never needs prompt or tool content (D-6). Four detectors: `bloated_context`, `low_cache`,
`unused_cache_writes` and `big_model_small_job`; the vision's content-based examples ("the same file was read 6 times",
"a 15k-token tool output of which 200 were used") are out of scope. Amounts are **upper bounds** and always shown as
"up to": `bloated_context` counts every token above 100k of context per request, although some long tasks need it.
`big_model_small_job` only counts calls with short prompts (≤ 30k tokens) and short answers (≤ 100), because inside
a large cached session a model switch would lose the cache and cost more, not less; the cheaper model comes from an
explicit `cheaper` field in `pricing.json`. Thresholds were set against real Claude Code usage: there, caching
already covers 99.6% of input, and the large avoidable cost is context size.
**Why:** Keeps the privacy promise, and tells users only what the data can actually support.

## D-36 Desktop shell is Tauri, not Electron (2026-12-01)
**Decision:** The desktop app uses Tauri 2 with a React + TypeScript UI. The Python backend is a sidecar process the
shell starts and stops. The Rust layer stays thin (window, hotkey, tray, keychain, backend lifecycle, updater) and may
be ported from OpenJarvis's Tauri shell (Apache-2.0, with attribution). Proposed by the teammate (their fork, PR #1).
**Why:** A small shell and low idle memory for an app that runs all the time, and it matches the vision. The installer
as a whole will be much larger than the shell, because it bundles the Python backend. The React UI would work in
Electron too, so switching later would not mean rewriting the UI.

## D-37 FINAL_PLAN.md is the build plan (2026-12-02)
**Decision:** [FINAL_PLAN.md](FINAL_PLAN.md), a merge of the vision and the teammate's Desktop + Extensions plan, is
the build plan and wins where documents conflict. Changed from earlier decisions: features ship as extensions running
as their own MCP processes (replacing the in-process router plugin contract of D-15); the MCP client and a signed
extension registry move into v1.0; Google tokens move to the keychain; filename search covers all drives; work follows
the plan's phases. Unchanged: rename before launch (D-31), launch after v1.0 (D-32), standalone packages (D-33), our
own provider layer (D-17, D-27, D-34), the numpy memory store (D-25). Corrected on adoption: approvals and one-time-code
redaction are enforced by the core for every extension; only first-party extensions install until a real sandbox
exists; collectors are self-contained packages run by the one core scheduler; phase 0 and the estimate reflect work
already done (73–103 working days to v1.0). The canonical repository is `Harsh28-raj/agentos-core`.
**Why:** One plan for both contributors. A separate process gives crash isolation and separate dependencies, not
security, so the approval and privacy guarantees (CLAUDE.md rule 3, D-7) must not depend on extension code.

## D-38 Workers on `langchain.agents.create_agent` (2026-11-29)
**Decision:** The five workers use `create_agent`. The old prompt callable became `AgentContext`, a middleware that
sets the system message (byte-for-byte the same text) and sends only `context_window()` of the history. Recovered
text tool calls now carry `"type": "tool_call"`: assigning `tool_calls` skips LangChain's validator, and the new tool
node rejects such a call. Checked before shipping: (1) approvals paused by the old code (confirm, edit, reject, two at
once) resume correctly on the new code against the same SQLite checkpoint database (7 of 7 runs), so approvals pending
during a deploy keep working; (2) the new agent's built-in 9,999 recursion limit does not override the app's
`RECURSION_LIMIT` (both versions stop after the same number of calls); (3) full test suite; (4) the pinned eval.
**Why:** `create_react_agent` is deprecated and removed in LangGraph 2.0. Middleware is also where later features
(history compression, tool-output trimming) will plug in.


## D-39 Build workflow: one integration branch, spec-driven steps, parallel sessions in worktrees (2026-12-02)
**Decision:** All v1.0 work lands on the integration branch `build/desktop-v1` (no PRs, nothing to `main` until the
owner says so), one commit per step, pushed after local checks, pulling with rebase first. Work follows the steps in
[STEPS.md](STEPS.md) (derived from FINAL_PLAN §7, which stays the single source of truth), each with a spec under
`docs/specs/` written before the code ([RULEBOOK.md](RULEBOOK.md) §1). Live progress and claims are in
[STATUS.md](STATUS.md), lessons in [GOTCHAS.md](GOTCHAS.md). Parallel Claude sessions each work in their own git
worktree on `step/<id>` and push fast-forward to the integration branch. The desktop app lives in `apps/desktop/`
(FINAL_PLAN §3). New dependencies use the latest stable release, pinned exactly; existing ones are refreshed in their
own steps (the LangChain stack only with evals). OpenJarvis (Apache-2.0) is a read-only reference clone outside the
repo; single modules are ported with headers and `NOTICE`. Desktop storage is local only: SQLite files and plain files
under the data root, secrets in the keychain (SPEC-000). This replaces the "push straight to main" workflow for v1.0.
**Why:** The owner wants a tracked, step-by-step build that several sessions can work on in parallel without
breaking the live demo on `main`, with rules written down before code.


## D-40 Top processes every 5 min, system totals every 30 s (2026-12-02)
**Decision:** FINAL_PLAN §6.2 says "psutil every 30 s". CPU, RAM, disks and battery are sampled every 30 s
(`system_samples`), but the top processes (top 5 by CPU plus top 5 by memory) are a separate collector that runs every
5 min and stores one row per process (`process_samples`). A process's CPU % is then its average over those 5 minutes.
The scheduler runs from the lifespan only when `SCHEDULER_ENABLED` (default on in desktop mode, off in server mode).
**Why:** Measured on the dev machine (Windows 11, ~300 processes): system totals < 1 ms, but a full process scan
≈ 0.85 s wall when idle and 3.5–5.5 s CPU under load (protected processes fall back to a whole-system query each).
Every 30 s that is ≥ 3 % of a core in an idle daemon; every 5 min ≈ 0.3 %. The 5-minute average is exactly the
"CPU hog > 5 min" signal Health (P2.5) needs, and one row per process lets it filter in SQL instead of parsing JSON.

## D-42 The desktop app is dark-only (2026-12-02)
**Decision:** The desktop app always uses the dark theme (`useDarkTheme`), with the desktop identity layer
(`apps/desktop/src/theme/desktop.css`) over the shared tokens: near-black canvas, cyan core energy, violet depth,
restrained HUD accents (SPEC-P1.10). The web frontend keeps its light/dark toggle.
**Why:** The owner asked for a futuristic look with an AI-core orb; ui-ux-pro-max rates light mode "not recommended" for
this style, and one theme halves the visual QA. Text contrast stays ≥ 4.5:1 (fg-subtle 5.1:1 on surface).

## D-41 Animation stack: Motion + three.js, GSAP allowed as an owner exception (2026-12-02)
**Decision:** The desktop UI uses Motion (MIT) for React transitions and three.js (MIT) for the animated AI-core orb.
GSAP may be used where a choreographed timeline needs it, although its "Standard no-charge" license is not on the
FINAL_PLAN §9 allow-list: the owner allowed it for this personal project ("use whatever fits well"). Everything
animated must meet the no-lag budget in SPEC-P1.10 (lazy-loaded, paused when hidden, capped pixel ratio and frame
rate, reduced-motion fallback).
**Why:** The owner wants a futuristic UI with an animated AI core and no lag; Motion and three.js cover it with MIT
licenses, GSAP stays available for timelines. Re-check GSAP's license terms before any public release (D-32).

## D-43 Python 3.11 is the main Python; the desktop sidecar ships on it (2026-12-02)
**Decision:** The owner set Python 3.11 (the project minimum) as the main Python. The frozen sidecar `agentosd` is
built with 3.11 (local `py -3.11` venv and the CI `sidecar` job). `numpy` is pinned to 2.4.6, the newest release that
supports 3.11 (2.5 requires 3.12, and the old 2.5.5 pin made `requirements.txt` uninstallable on 3.11).
**Why:** One interpreter for what we test and what we ship, and `requires-python = ">=3.11"` must actually hold. The
CI test matrix still runs 3.13; moving it to 3.11 is a separate owner call.

## D-44 The sidecar is a PyInstaller one-dir build, bundled as a resource folder (2026-12-02)
**Decision:** `agentosd` is frozen one-dir and installed as `<shell folder>/agentosd/` through
`src-tauri/tauri.sidecar.conf.json` (`bundle.resources`), merged only for release builds (`tauri build --config`).
**Why:** Measured in SPEC-P1.4: one-dir starts faster (2.0 s warm vs one-file always unpacking 140 MB), and one-file
leaves its unpacked copy in `%TEMP%` whenever the shell's Job Object kills it. A resource folder instead of
`externalBin` because `externalBin` takes one file, and a separate config file because `tauri-build` fails every dev
build when a bundled path is missing.

## D-45 Extension approvals and cost: what the core trusts in v1 (2026-12-05)
**Decision:** (1) The core skips the approval pause only for a tool that a **built-in** extension lists in
`read_only_tools` and only when that extension is not full trust (no `shell`, no opaque executable). Every user-installed
extension's tool asks, whatever its manifest says, until signing and permission enforcement (P3.1/P3.2) give the core
a basis to verify more. (2) "Cost per extension" is recorded as call accounting (calls, approvals, denials, tool
errors, failures, time spent) in memory per extension. Model cost per extension is added when the core lets
extensions use the model (MCP sampling or a core endpoint); none can today. (3) Extensions run in desktop mode only.
**Why:** FINAL_PLAN §5: a tool is side-effecting unless the core can treat it as read-only, and an extension is never
trusted to ask for approval itself. The core reviewed and ships the built-ins; it cannot verify a user extension's claim.
Extensions cannot reach the AI key or the model yet, so there is no model cost to attribute. On a multi-user server,
one user's local tools must never run for another.

## D-46 Built-ins run on the core runtime (2026-12-06)
**Decision:** a built-in extension may declare `"server": {"type": "python", "runtime": "core", ...}`. It then runs
with the core's own interpreter and packages (`python -m <module>` in a checkout, `agentosd ext-run <module>` when
frozen), with no `uv` environment and no `requirements.txt`. It stays a separate supervised MCP process behind the
gateway. Only folders in the built-in root may use it (user extensions → a discovery problem). Such built-ins get
one non-secret JSON context (`<ENV_PREFIX>_EXTENSION_CONTEXT`: local DB URL, local user id, timezone, labels,
budgets) and never load `config.toml`, `.env` or the keychain. The installer therefore does not bundle `uv`; user
extensions get it with the registry (P3.3). The core stays the one writer of its database: built-ins read, and the
core refreshes (e.g. the `usage-refresh` job every 10 min).
**Why:** built-ins ship and version with the core; a second environment per built-in would add a first-run download
of Python + packages (network, minutes, ~100 MB each) for code the bundle already contains. SPEC-P2.4.

## D-47 Extension releases are signed statements, verified only against shipped keys (2026-12-06)
**Decision:** a publisher signs (ed25519) the canonical JSON `{"format": 1, "id", "version", "publisher",
"sha256"}` of one release zip, not the zip alone. The core verifies it only against the public keys in
`app/extensions/trusted_keys.json` (shipped with the app; several per publisher for rotation), then the sha256 of the
downloaded file. The repository ships the file without keys, so nothing verifies until the owner creates the real
key (`agentos ext-keygen`), keeps the private key offline and adds the public key. A compromised key is removed in the
next app release (no revocation list in v1).
**Why:** signing id, version and publisher with the hash stops a valid signature from being replayed for another
extension or version; keys from the registry would let whoever controls the registry sign anything. SPEC-P3.2.

## D-48 Extensions reach Gmail / Calendar only through a core host API with a per-extension token (2026-12-06)
Owner's choice. The core gives each running extension that declares a core-mediated permission (`gmail`,
`calendar`, `notifications`) its own random token (`<ENV_PREFIX>_EXTENSION_HOST_TOKEN`, new on every start, kept only
in memory) and the local base URL. The extension calls `/api/v1/ext-host/...` with `X-Extension-Token`; the core maps
the token to the extension, runs `require(ext, permission)`, and acts as the one local desktop user. Desktop mode
only. This is the one documented exception to CLAUDE.md rule 1: the identity comes from `deps.get_extension_caller`
(token → extension → local user), never from the request body. Extensions never see Google tokens or the local token.
**Why:** permissions are enforced where the core mediates (FINAL_PLAN §5, SPEC-P3.1), and Google credentials stay in
one process. Alternatives rejected: built-ins reading the keychain directly (no enforcement), keeping Mail/Calendar in
the core (FINAL_PLAN wants them as extensions). SPEC-P5.4b.

## D-49 The signed manifest decides an extension's permissions; installs need the user's exact approval (2026-12-06)
**Decision:** the registry's `permissions` / `full_trust` fields are only what the install prompt shows; they are not
signed. The install request carries the version, permissions and full-trust flag the user accepted. After the release
verifies (D-47) and unpacks, its `manifest.json` (covered by the signed sha256) must ask for no permission outside that
set and may be full trust only if that was accepted; it may ask for less. The registry must still offer the accepted
version, or the user reviews it again. An update goes through the same prompt.
**Why:** the signature covers the file, not the index, so a tampered or stale index could show fewer permissions than
the extension declares. Checking the signed manifest against what the user saw makes the prompt binding. SPEC-P3.3.

## D-50 Desktop code runs in an AppContainer + Job Object, never unsandboxed (2026-12-07)
**Decision:** on desktop, approved code runs only through `Platform.run_sandboxed`. Windows: an AppContainer with no
capabilities (no network, loopback included; only the run's folder is writable; the interpreter folder is readable via
`ALL APPLICATION PACKAGES`), a Job Object (kill on close, 512 MiB per process, 4 processes, UI limits), a timeout that
terminates the whole job, an environment built from scratch and exactly two inherited handles. A checkout runs code on
a stdlib-only copy of its Python in the data folder, so the developer's install is never re-permissioned. Other OSes:
`Unsupported`, and the tool refuses. `ENABLE_CODE_INTERPRETER` defaults to on only for desktop on Windows.
**Why:** the approval of the exact code is the first control but a person's own computer holds their files, tokens and
keychain; the OS sandbox is the second. Alternatives rejected: Windows Sandbox / Hyper-V (not on Home editions, slow
start), a restricted token alone (still has network), containers (Docker is not on users' machines). SPEC-P3.4.

## D-51 Updates: Tauri updater, owner-held minisign key, signed version required (2026-12-07)
**Decision:** desktop updates use Tauri's updater plugin with `latest.json` on GitHub Releases. The installer is signed
with a minisign key the owner creates and keeps offline; its public key is committed in `tauri.updater.conf.json`,
merged only into release builds, so dev builds can't update. `requireSignedVersion` is on from the first release
(the CLI 2.13 already signs the version). The UI never gets the plugin's JS permissions: two shell commands check and
install, and install stops the backend before the installer starts. Install always asks.
**Why:** the signature is the only thing protecting users if the release host is compromised; binding the version
stops downgrade replays. Alternatives rejected: an unsigned download link (no integrity), Windows code signing alone
(paid certificate, not yet; it can be added on top later). SPEC-P7.1.

## D-52 Host API writes only inside a tool call the user approved (2026-12-07)
Extension host API endpoints that change something (first: Watches create / stop / follow-up draft, SPEC-P5.3) need,
besides `require(ext, permission)`, that a tool call of that same extension which the user approved is running right
now. The gateway opens `HostTokens.approved_call(ext_id)` around an approved call only; the endpoints check
`in_approved_call(ext_id)` and answer 403 otherwise. Watches' chat tools live in the `watches` built-in, not in the
core agents (agent code stays unchanged until the P0.2 eval). Notifications are in-app for now (a table + toasts);
OS toasts need `tauri-plugin-notification` (`src-tauri/`, a later step).
**Why:** a per-extension token alone would let an extension write on its own timer, without the preview the user
approved (CLAUDE.md rule 3). Alternatives rejected: one-time write tickets passed through the tool arguments (they
would show in the preview and could be replayed by the model), Watches tools in the core agents (blocked by P0.2).

## D-53 Radial slices from extensions are labels only; no extension code in the menu window (2026-12-07)
**Decision:** an extension whose manifest has `ui.slot: "radial"` (and is enabled) gets a slice labelled with its
signed manifest `name`. Choosing it opens Chat with "Using <name>: " in the composer; it is never sent automatically.
The extension's `ui.module` is not loaded in the menu. At most 3 extension slices, before the built-ins, 8 in all.
The menu window has its own capability with `core:default` only. SPEC-P6.1.
**Why:** every app window can call the shell's commands (backend token, restart, updates), so third-party JS in it
would run with the app's power. FINAL_PLAN §5 wants extension UI modules; running them safely needs a sandboxed frame
(no IPC, its own origin, a message protocol), which is its own step. Alternatives rejected: loading `ui.module` in the
menu window (full IPC access), skipping extension slices (FINAL_PLAN says slices are registered by extensions).

## D-54 The orb and the quick chat are one small window, created on first hide (2026-12-07)
**Decision:** the minimized orb and the quick-chat overlay (FINAL_PLAN §3) are one window (`orb`) that the shell
resizes: 88 px orb ⇄ 400 × 560 chat, growing toward the screen centre. It is built the first time the main window
hides or minimizes, never at start-up. It draws the CSS core (no three.js / WebGL). The quick chat is the same agent
and the same threads as Chat (a fresh thread per app session). On by default; Settings can turn it off (per device).
Its capability adds only window dragging to `core:default`. SPEC-P6.2.
**Why:** every window is another WebView renderer (memory) and the orb is on screen for hours, so one window, a
lazy start and no WebGL keep it cheap. Alternatives rejected: separate orb and overlay windows (two renderers,
hand-offs between them), the 3D core in the orb (GPU while idle), a separate "quick" chat engine (approvals must stay
identical).

## D-55 Plain-language search: rules always, the model only on Enter (2026-12-07)
**Decision:** Search → Files understands "invoice pdf from last month" with fixed rules (types, extensions, time
phrases) that need no key and run on every settled keystroke. The model (`llm.ask_json`, Groq today, P0.5's provider
later) reads the text only when the user presses Enter and a key is set; its answer is used only if every part
checks out (known type groups, real past dates with after < before, query words the user typed) and is cached
10 min. Any failure keeps the rules result. The panel always shows what was understood and can search the exact
text instead. SPEC-P4.4.
**Why:** search as you type must stay instant, free and private; sending every keystroke to a cloud model would leak
file-search text and cost quota. Alternatives rejected: the model on every keystroke (latency, cost, privacy), no
model at all (misses "the slides I made for the board in March"), trusting the model's output as filters (it could
invent words or dates and silently hide files).

## D-56 License review before the merge: PyInstaller, pywin32, NSIS; notices ship with the sidecar (2026-12-18)
**Status:** recommendation from a review by Claude at the owner's request. It becomes a decision when the owner
confirms it. An engineering reading of the license texts, not legal advice.
**Recommendation:**
- **PyInstaller 6.22.3: accept, as a build tool only.** `COPYING.txt`: "unlimited permission to link or embed compiled
  bootloader and related files into combinations with other programs, and to distribute those combinations without
  any restriction coming from the use of those files". Run-time hooks are Apache-2.0. Never vendor or modify it.
- **pywin32 312: accept.** `win32/License.txt` and `win32com/License.txt` are BSD-3-style; a binary copy must "reproduce
  the above copyright notice". `adodbapi` (LGPL-2.1), `pythonwin` and `isapi` stay excluded in `agentosd.spec`.
- **NSIS 3.13: accept.** zlib/libpng asks for no acknowledgement. The CPL-1.0 LZMA module "expressly permit[s] you to
  statically or dynamically link your code [...] without subjecting your linked code to the terms of the Common Public
  license". We use it unmodified. `NOTICE` names it and links to its source.
- **Notices:** BSD, MIT, Apache-2.0 and MPL-2.0 want their texts with binary copies. The sidecar shipped only those
  PyInstaller happened to copy. The build now collects them (`scripts/third_party_licenses.py`).
**Still open before a public release:**
- The installer has no notices for about 300 Rust crates, the npm packages or the three fonts (OFL-1.1). Vite's
  `build.license` and a tool such as `cargo-about` can make them.
- `langchain-community`, `sqlite-vec` and `tokenizers` publish no license file in their packages; add the upstream text.
- RULEBOOK §6's list does not name licenses we already use: PSF-2.0 (Python itself), CNRI-Python, Unlicense, MIT-CMU,
  Zlib, 0BSD, Unicode-3.0, OFL-1.1 (fonts), CPL-1.0 (NSIS). All are permissive or limited to their own files. The
  owner should extend the list.
- `psycopg` (LGPL-3.0) is in `requirements.txt` for server mode. It is not in the installer, but it breaks the list
  as written; allow it for server mode or replace it.
**For a lawyer, if the app is sold:** CPL-1.0 section 4 (indemnity by commercial distributors) for the LZMA module.

## D-57 Pre-merge review: Office reader, D-43, D-45, D-52 to D-55, migration 0005 (2026-12-18)
**Status:** recommendations from a review by Claude at the owner's request, not owner decisions.
- **Office parsing (P4.2): keep the standard-library reader and the `lxml` refusal** (its 6.2.1 wheel lists "iconv: LGPL
  2.1"). `et-xmlfile` was refused for the Python license, which we ship anyway, so that reason is weak, but nothing
  needs it. The review fixed three defects: entities hidden in UTF-16 without a BOM were expanded, a false size in the
  zip unpacked a bomb past the 50 MB limit, and running out of memory did not replace the worker.
- **D-43: accept, and move the CI tests from 3.13 to 3.11**, the version we ship. The server `Dockerfile` uses 3.13, so
  run 3.13 as well on manual runs while that stays.
- **D-45: accept.** `gateway.needs_approval` does what it says. One sentence is out of date: since P5.2b an extension
  with the `gmail` permission can cause a model call through `/ext-host/gmail/triage`, and its cost is not recorded
  per extension.
- **D-52: accept for v1.0.** The code does what D-52 says: every host write endpoint checks, and only an approved
  gateway call opens the scope. Review the host API again before extensions from other publishers can be installed.
- **D-53: accept.** Matches the code. **D-54: accept;** the quick chat started a new thread on every expand instead of
  one per app session (fixed). **D-55: accept.** Matches the code. The radial menu and the orb still need the owner's
  try by hand.
- **Migration `0005`: accept.** Upgrade from `0004` and downgrade keep the other data, the models match, and every
  query is scoped by `user_id`, which is indexed. Run on SQLite; for Postgres only the generated SQL was checked.

## D-58 The product is named Orbavel; old installs keep their data (2026-12-18)
**Decision:** Display name Orbavel; CLI, package, data folder and keychain service `orbavel`; sidecar `orbaveld`; env
prefix `ORBAVEL`; identifier `dev.orbavel.desktop`. Kept on purpose: the GitHub repository (`agentos-core`, also in the
update feed URL), the extension publisher identity `agentos` (signatures and the shipped key belong to it) and the
stored ids of D-31. An old data folder is renamed as a whole on the first desktop start; when that is not safe the old
folder stays in use and the log and `doctor` say so. An existing database file keeps its name. Old keychain entries are
read and copied forward, and deleted together with the new ones. `AGENTOS_*` variables still work. Details: SPEC-P7.4
"Existing data".
**Why:** The owner delegated the choice. Renaming the folder in one step cannot leave half-moved data, and renaming a
database next to its `-wal` file could. A silent fresh start would look like data loss, so every other case is reported.
