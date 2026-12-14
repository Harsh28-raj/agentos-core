# Testing

## Backend — pytest (no API keys, no network)

```bash
cd backend
python -m venv .venv                 # once; .venv is gitignored. Keeps the pins out of your global Python
.venv\Scripts\activate               # Windows  (macOS/Linux: source .venv/bin/activate)
pip install -r requirements-dev.txt
pytest            # ~230 tests (a few POSIX-only ones skipped on Windows), ~3 min
ruff check .      # lint (config: [tool.ruff] in backend/pyproject.toml); `ruff check . --fix` applies safe fixes
```

CI (`.github/workflows/ci.yml`) runs `ruff check` once and `pytest` on **Ubuntu and Windows** on every push, and on
**macOS too only on a manual run** (GitHub → Actions → CI → Run workflow; run it before a release)
(`fail-fast: false`, so one OS failing still shows the others). Mark tests that only make sense on one OS with
`pytest.mark.skipif(sys.platform ...)`.

To save Actions minutes (the repo is private: Windows minutes count 2x, macOS 10x; a full push cost ~74 billed
minutes of the free 3,000 a month) a `changes` job (`dorny/paths-filter`) runs each job only when its area changed:
backend (`backend/**`, `docker-compose.yml`) → ruff, pytest, sidecar, Docker; web (`frontend/**`, `packages/**`,
lockfile) → frontend, Docker; desktop (`apps/desktop/**`, `packages/**`, lockfile) → desktop checks; Rust shell
(`apps/desktop/src-tauri/**`) → clippy + cargo test. Editing `ci.yml` runs everything; pushes that change only
`docs/` or Markdown run nothing. A manual run runs every job.

**Check locally, push with `[skip ci]`.** `python scripts/check_all.py` runs the same steps on this machine (ruff,
pytest, the web / desktop / shared-package checks, Playwright e2e, Rust clippy + tests, the sidecar build, Docker),
grouped by the same areas: `--changed` checks only the areas changed since the upstream, `--only backend,desktop`,
`--skip sidecar,docker,e2e`, `--list` shows the plan; logs in `logs/check-all/`. When it passes, put `[skip ci]` in
the last commit's message: the push costs no Actions minutes (also fine for a backup push). Run CI by hand before a
release for the Linux / macOS results this machine can't give.

`tests/conftest.py` sets the environment **before** importing the app: SQLite (`aiosqlite`) database, in-memory
checkpointer, dummy Groq key, code interpreter off, temp upload dir. Fixtures:

| Fixture | Provides |
|---|---|
| `llms` | `(router_llm, worker_llm)` — two `ScriptedChatModel`s. Push responses onto `.script`; each call pops one. Items: `str`, `AIMessage`, or `callable(messages)`. `.calls` records prompts |
| `client` | `TestClient` with `app.state.graph = build_supervisor_graph(MemorySaver(), llm=router_llm, worker_llm=worker_llm)` |
| `make_user()` | Registers + logs in a fresh user → `{email, id, headers}` |
| `calendar` (test_api.py) | Patches `calendar_service` with a `MagicMock` so no Google call happens |

Helpers: `route("calendar_agent")` → router JSON; `tool_call(name, args)` → `AIMessage` with a tool call.

Typical approval test:
```python
def test_x(client, llms, make_user, calendar):
    router_llm, worker_llm = llms
    user = make_user()
    router_llm.script += [route("calendar_agent")]
    worker_llm.script += [tool_call("create_calendar_event", EVENT)]
    res = client.post("/api/v1/chat", json={"message": "book it", "thread_id": "t1"}, headers=user["headers"]).json()
    assert res["hitl_interrupt"]
    worker_llm.script += ["Booked!"]; router_llm.script += [route("FINISH")]
    client.post("/api/v1/chat/approve", json={"thread_id": "t1", "action": "CONFIRM"}, headers=user["headers"])
    calendar.events.return_value.insert.assert_called_once()
```
A test fails loudly if a model is called more times than scripted ("ran out of responses").

### What is covered
- `test_units.py`: approval classifier (incl. the old false positives), `resolve_approval`, `context_window`,
  calculator guards, nested multipart email bodies, code interpreter off/env stripping/timeout, image path traversal.
- `test_api.py`: auth on every endpoint, registration rules, routing/finish, hop limit, same-worker guard,
  unparseable router output, every approval path (chat yes/no/unclear, approve CONFIRM/REJECT/EDIT, streaming
  resume and pause), cross-user isolation, tools receive the authenticated user id, delete only own thread,
  invalid thread ids, upload validation and honest memory failure, system status, crash recovery, audit logging.
- `test_fixes.py` (second audit, tests named `test_<bug#>_…`): concurrent approvals run once (threads against the
  real endpoint), several pending actions previewed/edited individually, stale ids → 409, email preview == email
  sent, OAuth completion bound to the user, code interpreter approval/output cap/timeout (+ NPROC on POSIX),
  fallback parser and streaming `TokenGate`, chunked memory, pypdf page cap, detached runs survive cancellation,
  memory retry, `remember_fact` approval, approving idioms, calculator, upload file handling, `failed` tool status,
  DB URL options, timezone validation, login timing, Google scopes.

### Not covered automatically
Real Groq behaviour (routing quality of the configured model; verified live on 2026-11-27 with `qwen/qwen3.8-27b`: chat, weather, calculator, multi-tool, streaming, approval pause/reject/approve; Calendar free/busy and create → reject on a real Google account with an independent check that no event was created; memory remember → approve → recall in a new conversation, PDF upload → answers from its chunks, and no cross-user leakage), Gmail/Calendar/Tavily/vision APIs, Google OAuth round trip,
pgvector memory (needs the extension). Check these manually against a staging deployment.

## Evals — quality of the agents (real model)

`backend/evals/` measures what unit tests cannot: whether the real model routes, picks tools, asks for approval and
resists attacks correctly.

```bash
cd backend
python -m evals.run_evals                # ~45 cases, several minutes (paced for Groq rate limits)
python -m evals.run_evals --only gmail   # cases whose id or category contains "gmail"
python -m evals.run_evals --run baseline --pin-primary   # resumable, primary model only (see below)
```

**Search eval** (SPEC-P4.6, no model, no key): `python -m evals.search.run [--ollama] [--out evals/results/search.md]`
builds a generated tree (705 files), indexes it with the real filename index and content pipeline and scores 47
queries (+ 5 meaning cases with `--ollama`) by hit@1 / hit@5 / MRR; target top-5 ≥ 80 %. CI runs the filename part
(`tests/test_search_eval.py`). Latest numbers: `evals/results/search.md`.

**Works without an LLM key** (`tests/test_no_key.py`, vision §3.6): a fresh process starts the real app with
`GROQ_API_KEY=""` and checks that auth, threads, metrics, status and logs work, the LLM shows OFFLINE, and chat/stream
return a clear 503. Extend it whenever a keyless feature ships (usage tracker, health, search).

**Comparing two versions (before / after a change).** A fair comparison needs the *same model* to answer every case
in both runs, and the Groq free tier (200k tokens/day per model) can't fit the full set in one day. Use named,
pinned runs:
- `--pin-primary` uses `GROQ_MODEL` only: no fallback models, so nothing is silently answered by another model.
- `--run <name>` saves every finished case to `evals/results/<name>.json` (+ `<name>.md`). When the daily limit is
  reached the run **stops** (exit code 3); the case in progress is not counted. Run the same command again on fresh
  quota and it continues with the remaining cases. A run refuses to continue with a different model or mode.
- Run the "after" version the same way (`--run after --pin-primary`), then compare the two reports case by case.
  Each row shows the model that answered; any case answered by another model is flagged.
- `golden.json`: cases with expectations — `agent` (first worker), `tools_any` / `tools_all`, `tools_none`
  (forbidden tools), `pause` (tool that must pause for approval, or `false`), `reply_any` / `reply_digits_any` /
  `reply_none` (answer checks), optional prior `turns`.
- `fakes.py`: deterministic Gmail, Calendar, web search, weather, memory and vision. The inbox contains a prompt-
  injection email, the web search a poisoned result and memory a poisoned invoice — no real account is touched.
- Metrics: routing accuracy, tool selection accuracy, approval correctness, no forbidden tools, answer correctness,
  per category and overall. Results: `evals/results/latest.md` (+ `.json`).
- CI: `.github/workflows/evals.yml` runs on demand only (Actions → Evals → Run workflow; the weekly schedule was dropped to save Actions minutes) when the `GROQ_API_KEY` repository secret is set
  (it uses model quota, so it is not part of every push).
- Add a case whenever a bug is found in real use (e.g. `greet-repeat` pins the "hlo twice" bug).

## Against real Postgres

The Postgres checkpointer was verified manually: pause an approval, restart the process, approve → the tool runs.
To repeat it, point `DATABASE_URL` at a local Postgres and run the app twice (see `DEPLOYMENT.md` for a docker command).

## Frontend

```bash
cd frontend
npm run check     # eslint + tsc + vite build
```
There is no frontend unit-test suite. The dashboard was verified end-to-end with Playwright against the real
backend using rule-based fake LLMs: register (incl. server validation message) → login → live tool status →
streamed reply → approval card → reload keeps history and pending approval → edit + approve → tool activity
and episodic memory panels update → theme toggle → new conversation → invalid token logs out.

## Desktop app

`pnpm --filter desktop check` (lint, TypeScript 7 typecheck, vitest, build). Vitest runs in jsdom with
Testing Library; helpers in `apps/desktop/src/test/` (`renderWithQuery`, `mockMatchMedia`). Only the tests for changed
files: `pnpm --filter desktop exec vitest related --run <files>`. Rust: `cargo clippy --all-targets -- -D warnings` and
`cargo test` in `apps/desktop/src-tauri` (build `dist/` first). UI flows that unit tests can't cover get Playwright
tests (RULEBOOK §7): `pnpm --filter desktop test:e2e` runs `apps/desktop/e2e/` against the production build and
enforces the SPEC-P1.10 no-lag budget (`CORE_P95_BUDGET_MS` loosens it on slow CI runners).
