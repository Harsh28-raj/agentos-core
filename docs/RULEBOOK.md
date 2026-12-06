# Rulebook: read before writing any code

Applies to every contributor: humans, this Claude session and every parallel Claude session. Order of authority:
`CLAUDE.md` rules → [FINAL_PLAN.md](FINAL_PLAN.md) (single source of truth for *what* we build) → this file (*how*
we build it) → [decisions.md](decisions.md). If two disagree, the earlier one wins. Log any new rule as a decision.

## 0. Before you start (every session, every step)

1. `git fetch origin && git pull --rebase --autostash origin build/desktop-v1` (or rebase your step branch onto
   it, §7). `--autostash` keeps uncommitted edits; a plain `--rebase` refuses to run with them.
2. Read [CODING_RULES.md](CODING_RULES.md) once per session, then [STATUS.md](STATUS.md) (what is in flight, what is claimed), the step's row in [STEPS.md](STEPS.md),
   [GOTCHAS.md](GOTCHAS.md) and the step's spec in [specs/](specs/). Then only the docs the step touches
   (see [README.md](README.md)); do not read the whole codebase.
3. Claim the step in STATUS.md (commit + push the claim) before writing code if other sessions are running.
4. Explain the step in a few lines first: what it does, state before, state after.

## 1. Spec-driven chain (no code without a spec)

Every step follows this chain, in order. A step is not done until every link exists.

```
spec ─▶ contract ─▶ tests ─▶ implementation ─▶ checks green ─▶ docs synced ─▶ STEPS/STATUS updated ─▶ commit + push
```

| Link | What it means |
|---|---|
| **Spec** | `docs/specs/SPEC-<step>.md` from the template in [specs/README.md](specs/README.md): goal, non-goals, end-to-end user flows, CRUD matrix, API/IPC contract, data model, errors, security, performance budget, test list, acceptance criteria. Committed before or with the code |
| **Contract** | Types first: Pydantic request/response models, SQLAlchemy models + Alembic revision, TypeScript types in the shared client, Rust command signatures. Changing a contract later means updating the spec |
| **Tests** | Every acceptance criterion maps to at least one test. Every new endpoint: happy path, auth (no token → 401), scope (other user's data invisible), validation (422), error path. Every approval path: pause, confirm, reject, edit |
| **Implementation** | Smallest code that satisfies the spec, following §2–§5 |
| **Docs** | Update the topic docs the change affects (API.md, BACKEND.md, DATA_AND_STATE.md, FRONTEND.md, CONFIGURATION.md, …) in the same commit |

## 2. Design rules (SOLID, applied to this codebase)

The full, mandatory coding standard (SOLID, clean code, reusable code, per-language best practices, self-review
checklist) is [CODING_RULES.md](CODING_RULES.md). Summary:


- **S: one reason to change.** Routers are thin: parse, authenticate (`Depends(get_current_user)`), call a service,
  map errors. Business logic lives in services; SQL lives in repository/query functions; OS calls live in
  `app/platform/`; LLM calls live in `app/providers/`. React: pages compose, hooks fetch/own state, components render.
  Rust: one module per concern (`sidecar.rs`, `tray.rs`, `shortcut.rs`, `secrets.rs`), `lib.rs` only wires them.
- **O: extend through registries, not `if` chains.** Providers, platform classes, collectors, scheduler jobs,
  extensions and desktop panels register themselves behind a small interface; adding one never edits a switch.
- **L: subclasses keep the base contract.** A `Platform` method that can't work returns `Unsupported` (falsy),
  never raises. A provider maps every SDK error to an `ErrorKind`.
- **I: small interfaces.** `typing.Protocol` with one or two methods (`Collector.collect()`, `Job.run()`), not god
  classes. TS props interfaces only carry what the component reads.
- **D: depend on abstractions, inject the rest.** Settings, DB sessions, clocks, HTTP clients and paths are passed
  in, never imported from deep inside a self-contained package (D-33: `app/usage`, `app/providers`, collectors, search
  must not import `app/ai`, `app/core`, `app/db` or routers). That is also what makes them testable.

## 3. Clean, reusable code

- **Search before you write.** `Grep` for an existing helper (formatting, API client, error mapping, SQL helpers,
  UI primitives in `components/common`) before adding one. Two copies of the same logic = refactor into one.
- Shared TypeScript (types, API client, SSE parser, chat service) lives in **one** shared package used by
  `frontend/` and `apps/desktop/` (STEPS P1.2). Never copy-paste between the two apps.
- Python: full type hints, `from __future__ import annotations`, `logging.getLogger(__name__)`, no `print`, no bare
  `except`, errors to users via friendly messages (never raw exception text). TS: strict, no `any`, lint clean.
  Rust: `clippy` clean, no `unwrap()` outside tests and startup invariants.
- Functions do one thing; aim for < 50 lines. Names say intent. Comments say *why*, not *what*.
- No dead code, no commented-out code, no speculative abstractions: build what the spec needs (YAGNI), but put it
  behind the interface the plan already names.
- Product name only from `app/core/brand.py` / `src/brand.ts` (D-31). Stored ids never change.

## 4. Desktop-first architecture and storage (what fits our scenario)

Desktop is the product (FINAL_PLAN §3). Build for a single user on their own PC:

| Use | Don't use |
|---|---|
| Files under the data root `~/.<name>/` (`brand.HOME_DIRNAME`), resolved only via `app.platform.current()` | Hard-coded paths, `os.getcwd()`, writing next to the executable |
| **SQLite** (WAL) for structured local data; a **separate file** per heavy writer (checkpoints, search index) so one writer never blocks another | Postgres, Redis, any server or cloud database in desktop mode (they stay for the web demo only) |
| Plain files for blobs (uploads, exports, extension folders, logs), user-visible output saved to a folder the user picks | Blobs inside SQLite; browser `localStorage` for anything but UI conveniences |
| OS keychain for every secret (`app.platform` / Rust `keyring` with native features) | Secrets in `config.toml`, `.env`, logs, SQLite or the installer |
| `config.toml` for non-secret settings (env wins) | A settings table that duplicates config |
| HTTP/SSE on `127.0.0.1` with the local token **and** the Host check | Listening on `0.0.0.0`; skipping the token "because it's local" |

The exact layout and runtime model is [specs/SPEC-000-desktop-architecture.md](specs/SPEC-000-desktop-architecture.md).

## 5. Performance rules (measure, then optimise)

- **Async I/O** in routers and services. Blocking calls (SDKs, file parsing, psutil bursts) → `anyio.to_thread` /
  `run_in_threadpool`. CPU-heavy batch work (indexing, text extraction, embedding) → a bounded
  `ProcessPoolExecutor` (`max(1, cpu_count - 1)`), never the event loop.
- **Concurrency is bounded.** Fan-out with `asyncio.TaskGroup` + `asyncio.Semaphore` per external service; queues
  have a max size; every background task is cancellable and stopped in the lifespan shutdown.
- **SQLite:** WAL, `busy_timeout`, `synchronous=NORMAL`, `foreign_keys=ON`; one writer per file; batch inserts in one
  transaction (collectors flush every N rows / T seconds); index every column you filter or sort on; `PRAGMA optimize`
  on shutdown.
- **Caching:** `functools.lru_cache` for pure lookups (pricing, platform); short TTL caches for computed reads
  (summaries, status), invalidated on write; content-hash caches for embeddings and extracted text; provider prompt
  caching where supported. Frontend: TanStack Query (stale-while-revalidate, request dedup) for server state.
- **Startup and idle:** lazy-import heavy modules (embeddings, provider SDKs, PDF libs). Budgets from FINAL_PLAN §11:
  daemon idle RAM < 200 MB, Morning Brief first paint < 3 s. UI: code-split routes, virtualize long lists, debounce
  search input.
- An optimisation step must show a before/after number (test timing, bench script or eval) in its commit message.

## 6. Dependencies

- **New dependencies: the latest stable release at the time of adding** (`npm view <pkg> version`,
  `pip index versions <pkg>`, `cargo search <crate>`). Pin exactly: `==` in `requirements*.txt`, exact versions in
  `package.json` (`save-exact`), commit `package-lock.json` and `Cargo.lock`.
- **Existing dependencies** are refreshed in their own steps (STEPS P0.6/P0.7) with the full test suite; the
  LangChain/LangGraph stack only with a pinned before/after eval (D-34, rule 8 of FINAL_PLAN §12).
- **Python: if a dependency fails to install or import on the newest local Python (3.14), use Python 3.11** (the
  project minimum, also in CI): `py -3.11 -m venv .venv311` in `backend/`, install `requirements-dev.txt` there, run the
  checks with it. Record the failing package in GOTCHAS.md.
- **TypeScript: the `tsc` typecheck always runs on TypeScript 7** (native compiler, installed as the npm alias
  `typescript7` → `npm:typescript@7.x`, script `typecheck`). Tools that are not compatible with 7 yet (typescript-eslint
  needs `<6.1`) use **TypeScript 6** as the plain `typescript` package. Move them to 7 as soon as their peer range allows.
- Licenses: MIT, Apache-2.0, BSD, MPL-2.0, ISC only; never GPL/AGPL/non-commercial. Prefer the standard library and
  small, maintained packages; justify any dependency > 5 MB installed in the spec (installer size).
- **Porting from OpenJarvis** (Apache-2.0; reference clone at `E:\agentos-refs\OpenJarvis`, outside the repo; never
  run its scripts): port single functions/modules only, keep the license header, add the file to `NOTICE`, add tests
  here, and record the source path + commit (`2e3203b`) in the ported file's header.

## 7. Git workflow (no pull requests)

- Integration branch: **`build/desktop-v1`**. All work lands there. Never commit to `main`, never open a PR. The branch
  is merged into `main` only when the owner says so.
- **Pull first, always:** `git pull --rebase --autostash origin build/desktop-v1` before starting and again before
  pushing.
- **One step (or sub-step) = one commit** after local checks are green; push once per batch of steps (CI
  minutes are limited, owner 2026-12-06), never a hash-only commit alone. Message:
  `P1.3: sidecar lifecycle - start, health wait, process-tree kill` + body (what, why, numbers) + attribution line.
- **Checks before every commit: test what changed, not everything** (user rule, 2026-12-02):
  - Lint/typecheck always run on the touched project (`python -m ruff check .`; `pnpm --filter desktop lint` +
    `typecheck`; `cargo clippy` when Rust changed). They are fast.
  - Tests: only the test files for the changed code: `python -m pytest tests/test_<area>.py …`;
    `pnpm --filter desktop exec vitest related --run <changed files>`; `cargo test` only when Rust changed.
  - **Full suite only when required:** changes to shared core (`app/core/config.py`, `deps.py`, `app/db/`,
    `routers/chat.py`, agents/graph, `app/main.py` lifespan), dependency upgrades, migrations, and before the branch
    is merged into `main`. CI runs everything on every push anyway.
  - **UI end-to-end flows use Playwright** (when a step adds a user flow that unit tests can't cover).
  - Never push red.
- **Parallel sessions** (each in its own worktree, never two sessions in one folder):
  ```
  git fetch origin
  git worktree add ../agentos-wt/<step> -b step/<step> origin/build/desktop-v1
  # claim the step in docs/STATUS.md → commit → git push origin HEAD:build/desktop-v1
  # ... work only inside the step's owned paths (STEPS.md) ...
  git pull --rebase origin build/desktop-v1 && <checks> && git push origin HEAD:build/desktop-v1
  ```
  Shared hot files (STATUS.md, STEPS.md, decisions.md, docs/README.md, requirements, package.json, Alembic
  versions): keep edits minimal and resolve rebase conflicts by keeping both sides. Alembic: only one in-flight step
  may add a revision at a time (it is marked in STEPS.md); after a rebase re-check `down_revision` so there is one head.
- **Ask the owner first** for: merging into `main`, anything that would run against a production database, auth or
  security model changes. Migrations and auth changes on the build branch are allowed but must be listed in
  STATUS.md under "Needs owner review before main".

## 8. Definition of done (per step)

- [ ] Spec committed; acceptance criteria all met and each covered by a test
- [ ] [CODING_RULES.md](CODING_RULES.md) §10 self-review checklist passed
- [ ] Lint + typecheck green; the tests for the changed code green (full suite when §7 requires it); nothing
      OS-specific outside `platform/`
- [ ] CLAUDE.md rules hold (identity from `get_current_user`, approvals via `interrupt()`, no deleted messages)
- [ ] Docs synced; new env vars in `config.py` + `.env.example` + CONFIGURATION.md
- [ ] STEPS.md status ✅ with commit hash, STATUS.md updated, new gotchas added to GOTCHAS.md
- [ ] Committed and pushed to `build/desktop-v1`
