# SPEC-P2.4: AI Usage as the first built-in extension

**Step:** P2.4 · **Status:** done · **FINAL_PLAN:** §5, §6.1, §7 phase 2 · **Architecture:** SPEC-000,
SPEC-P2.2, SPEC-P2.3 · **Decision:** D-46

## Goal
The existing AI usage tracker (`app/usage`, `/api/v1/usage`, `agentos usage`) becomes the first extension: an MCP
server in `extensions/ai-usage/` whose tools the agent reaches through the gateway, plus a usage panel in the
desktop app. It is the template every later built-in (Health, Search) follows.

## Non-goals
- A separate PyPI package for `app/usage` (after v1.0, FINAL_PLAN §8), registry/signing (P3), a JS `ui/` module
  (the desktop panel is a native feature; `ui/` modules come with third-party panels).
- Bundling `uv`: built-ins no longer need it (D-46). User extensions get `uv` with the registry (P3.3).

## Decision D-46: core-runtime built-ins
A built-in extension may declare `"server": {"type": "python", "runtime": "core", "module": ...}`. It then runs with
the **core's own interpreter and packages** instead of a `uv` environment:
- checkout: `<sys.executable> -m <module>`, `PYTHONPATH = <server root>;<backend root>`;
- frozen: `agentosd.exe ext-run <module>` (the CLI adds the server root to `sys.path` and runs the module).

It is still a separate process speaking MCP over stdio, still supervised (restart/back-off) and every call still goes
through the gateway (approval, redaction, accounting). `runtime: core` is refused for anything outside the built-in
root (a problem: "runtime core is reserved for built-in extensions"), and such manifests need no `requirements`
file. Why: built-ins are shipped and versioned with the core, so a second environment would only add a first-run
download (Python + packages through `uv`, needing network) and ~100 MB per extension for code the bundle already has.

**Context instead of secrets.** Core-runtime built-ins receive one non-secret variable,
`<ENV_PREFIX>_EXTENSION_CONTEXT`: JSON with `database_url` (the local SQLite file), `user_id` (the local desktop
user), `timezone`, `display_name` and `usage_budgets`. They never load `config.toml`, `.env` or the keychain, so the
core's AI key still never reaches an extension process. Isolated (user) extensions never get the context.

## User flows
1. Desktop start → host discovers `extensions/ai-usage` (built-in). Nothing starts yet: on the first use (the agent
   lists or calls extension tools) the supervisor starts it with the core runtime → tools `usage_summary` and
   `usage_waste` are listed → the agent's `extensions_agent` can call them; both are
   declared read-only, so the gateway runs them without a pause (D-45).
2. Every 10 min the core scheduler refreshes usage (AgentOS turns + Claude Code logs) for the local user, so the
   extension (which only reads) sees current numbers. One writer: the core.
3. Desktop: the Usage panel shows period totals (cost, tokens, cache savings), budget status, forecast, the
   breakdown by source/model/project/day and the top waste insights, from `/api/v1/usage/*` via `api-client`.
4. Frozen app: the bundle ships `extensions/` as data; `default_builtin_dir()` finds it next to the frozen code.

## Contract
- Manifest: `PythonServer.runtime: "isolated" | "core"` (default `isolated`).
- MCP tools (`extensions/ai-usage/server/ai_usage_ext/server.py`):
  - `usage_summary(period: day|week|month = week, by: source|model|project|day = source)` → the same JSON as
    `GET /api/v1/usage/summary`.
  - `usage_waste(period = week)` → the same JSON as `GET /api/v1/usage/waste`.
  - Bad arguments → MCP tool error; no context / unreadable DB → tool error "usage data is not available".
- `app/usage/waste.detect_period(...)` (pure package) replaces the glue's own period → UTC → detect code.
- `app/core/local_user.local_user_id(session)` (sync) is shared by the CLI and the context.
- CLI: `agentos ext-run <module>` (internal; used by the frozen sidecar).
- Scheduler: job `usage-refresh`, 600 s, jitter 30 s, desktop only.

## Data and security
No migration. The extension only runs SELECTs on the SQLite file (the core is its one writer). No secret, token
or prompt is in the context. Server mode never starts extensions (EXTENSIONS_ENABLED is desktop only).

## Performance
No new dependency. The extension process imports only `app.usage`, SQLAlchemy and the MCP SDK (no app config, no
LangChain): start < 3 s warm. The refresh job runs in a thread (`anyio.to_thread`).

## Tests
- Manifest: `runtime` default, `core` accepted, unknown value refused.
- Loader: core-runtime built-in needs no requirements file; core runtime in the user root → problem.
- Launch: core runtime → core interpreter + `-m` (checkout) / `ext-run` (frozen), PYTHONPATH includes the backend
  root, context present; isolated extensions never get the context; `EnvManager.ensure` builds nothing for core.
- Extension server tools against a temp SQLite DB with usage rows (summary numbers, waste, bad args, no context).
- Real stdio round-trip: the shipped `extensions/ai-usage` started by the supervisor lists both tools and answers.
- `waste.detect_period` equals the previous glue output; refresh job calls refresh for the local user.
- `ext-run` runs a module with the server root on `sys.path`.
- Desktop: usage panel renders totals/breakdown/insights from a fake client; empty state; error state.

## Acceptance criteria
- [x] `extensions/ai-usage` is discovered as a built-in and runs on the core runtime in a checkout (round-trip test).
- [x] Its two tools return the same data as the REST endpoints and are read-only (no approval pause).
- [x] User extensions can't use `runtime: core`, and never see the context.
- [x] The frozen bundle ships `extensions/` and can start a core-runtime built-in (`ext-run`).
- [x] The core refreshes usage every 10 min in desktop mode.
- [x] The desktop app has a Usage panel.

## Local results (2026-12-06)
- Backend: 20 new tests (`tests/test_ai_usage_extension.py`, incl. a real stdio round-trip of the shipped folder on
  the core runtime) + lazy-start tests; full suite on Python 3.11: 675 passed, 6 skipped. Desktop: 4 panel tests.
- Frozen sidecar (142.1 MB, 972 files): `extensions/ai-usage` is bundled; `agentosd ext-run ai_usage_ext` starts in
  1.2-1.5 s, lists both tools and answers `usage_summary` correctly.
- Idle RAM: starting extensions at boot measured 281 MB for the tree (core 195 + extension 84), over the 200 MB
  budget, so extensions now start **on first use** (`ExtensionHost.ensure_started()`): idle 179 MB.
