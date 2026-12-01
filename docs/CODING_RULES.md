# Coding rules (mandatory from 2026-12-02)

Every line of new or changed code follows these rules: Python, TypeScript/React, Rust, SQL. They extend
[RULEBOOK.md](RULEBOOK.md) §2–§5 (which wins on process). Reviewers, including Claude reviewing its own diff before a
commit, reject code that breaks them. Existing code is brought up to these rules when a step touches it, not in
drive-by rewrites.

## 1. Principles

| Principle | Rule here |
|---|---|
| **S**ingle responsibility | A module, class or function has one reason to change. Routers parse/auth/delegate; services decide; repositories query; `platform/` talks to the OS; `providers/` talks to LLMs; React pages compose, hooks own data, components render; Rust `lib.rs` only wires modules |
| **O**pen/closed | New behaviour = a new implementation registered somewhere (provider, platform class, collector, job, extension, panel), never a new branch in an `if/elif` chain over kinds |
| **L**iskov | An implementation honours its interface's contract exactly: same return shapes, same error types (`Unsupported`, `ErrorKind`), no surprise exceptions |
| **I**nterface segregation | Small `typing.Protocol`s / TS interfaces with only what the caller uses. Props carry only what the component reads |
| **D**ependency inversion | High-level code depends on abstractions; concrete things (settings, sessions, clocks, paths, HTTP clients, `invoke`) are injected. Self-contained packages never import app internals (D-33) |
| DRY | One source of truth per fact (a constant, a type, a helper). The second copy is the signal to extract; the third is a bug |
| KISS / YAGNI | The simplest code that meets the spec. No speculative options, base classes or config knobs "for later" |
| Composition over inheritance | Inherit only for true is-a contracts (e.g. `Platform` subclasses); otherwise compose small objects/functions |
| Explicit over implicit | No hidden globals, no import-time side effects beyond constants, no magic strings: named constants and enums |
| Fail fast at the edges | Validate input where it enters (Pydantic, TS types at the API boundary, Rust types); trust it inside |

## 2. Clean code (all languages)

- **Names** say intent and units: `timeout_s`, `max_rows`, `fetchUsageSummary`, `is_full_trust`. Booleans read as
  questions (`is_`, `has_`, `can_`). No abbreviations except well-known ones (`id`, `url`, `db`, `llm`).
- **Functions** do one thing, at one level of abstraction, and fit on a screen (aim < 40 lines, hard stop ~80).
  ≤ 4 parameters; more → a dataclass / options object. Prefer pure functions; push I/O to the edges.
- **No flag arguments** that switch behaviour (`do_x(fast=True)`): two functions, or a strategy object.
- **Early returns** over nested `if`s; no `else` after `return`.
- **Comments** explain *why* (constraints, trade-offs, links to specs/decisions), never restate *what*. Every
  module starts with a one-paragraph docstring/comment: purpose and the spec it implements.
- **No dead code**, commented-out code, `TODO` without a step id (`TODO(P2.3): …`), or debug prints.
- **Immutability by default**: `frozen=True` dataclasses, `tuple`/`frozenset` constants, `readonly`/`as const` in TS,
  no `mut` unless needed in Rust.
- **Magic numbers** become named constants with units and a reason (`HEALTH_POLL_MS = 250  # SPEC-P1.3`).
- **Formatting is automatic**: ruff (Python), eslint (TS), rustfmt + clippy (Rust). Code must be clean under them
  with no blanket ignores; a targeted ignore carries a reason comment.

## 3. Reusable code

- **Search before writing** (`Grep` the repo, then OpenJarvis via REFERENCES.md). Reuse > port > write.
- Put reusable code at the **lowest layer that needs no app knowledge**: self-contained packages (`app/usage`,
  `app/providers`, `app/search`, `app/collectors`), `app/core` helpers, `packages/shared` for TypeScript,
  `src/lib` for app-wide TS helpers, `src/components/common` for UI primitives.
- A reusable unit has: a clear interface, no hidden dependencies, docs (docstring/TSDoc), and its own tests.
- Shared TS between `frontend/` and `apps/desktop/` lives only in `packages/` (types, API client, SSE parser,
  services, tokens, brand). Copying between the apps is forbidden.
- Generalise only on the second real use, and only as far as both uses need.

## 4. Errors, logging, configuration

- Raise **specific** exceptions; catch only what you can handle, at the boundary that can handle it. No bare
  `except:` / `except Exception: pass`. If a broad catch is right (shutdown housekeeping, one bad extension must not
  stop the rest), log it with context and say why in a comment.
- Users see **friendly messages** (`friendly_error()`, typed API errors); logs get the details. Never return raw
  exception text, stack traces or secrets in responses.
- **Logging**: `logging.getLogger(__name__)`; levels mean something (`debug` noise, `info` lifecycle, `warning`
  degraded, `error` failed). Never log secrets, tokens, OTPs, email bodies, prompts or file contents.
- **Configuration**: every env var in `app/core/config.py` (+ `.env.example`, CONFIGURATION.md); every desktop
  setting in `config.toml`; secrets only in the keychain. Code reads settings from injected values, not `os.getenv`
  scattered around.

## 5. Python best practices

- Python ≥ 3.11 syntax only (`requires-python`); `from __future__ import annotations`; full type hints on every
  public function; `X | None`, built-in generics; `typing.Protocol` for interfaces; `@dataclass(frozen=True, slots=True)`
  for value objects; Pydantic v2 models at API/IO boundaries (`extra="forbid"` for inputs we own).
- `pathlib.Path` for paths; `with` for every resource; `encoding="utf-8"` on every text open.
- **Async**: no blocking calls on the event loop (file parsing, SDKs, `time.sleep`, sync DB) → `anyio.to_thread`;
  CPU-heavy → bounded process pool; fan-out with `asyncio.TaskGroup` + `Semaphore`; every task cancellable.
- SQLAlchemy: parameters always bound (never f-string SQL), one session per unit of work, explicit transactions,
  `selectinload` over N+1, indexes for filtered/sorted columns, migrations via Alembic only.
- Imports: stdlib / third-party / local (ruff `I`); heavy modules imported lazily inside the function that needs
  them (idle-RAM budget).
- No mutable default arguments; no `global` except documented module caches.

## 6. TypeScript and React best practices

- `strict`, `noUncheckedIndexedAccess`, no `any` (use `unknown` + narrowing), no non-null `!` without a comment,
  `import type` for types. Typecheck on TypeScript 7.
- **Types at the boundary**: API responses typed once in `packages/` and validated where untrusted.
- **Components**: function components, props interfaces, small and presentational; data fetching in hooks
  (TanStack Query: stable query keys from a key factory, mutations invalidate keys); no `fetch` in components.
- **State**: server state in Query, UI state local (`useState`/`useReducer`), cross-cutting state in a context
  defined in its own `*Value.ts` file. Derive, don't duplicate state. No `useEffect` for derived values.
- **Effects** clean up (listeners, timers, subscriptions, Tauri `unlisten`). Lists have stable keys.
- **Accessibility**: semantic elements, labels, `aria-*` where needed, visible focus, keyboard reachable, status
  never by colour alone, `prefers-reduced-motion` respected.
- **Styling**: Tailwind with semantic tokens only (`bg-surface`, `text-fg-muted`); no hard-coded colours; shared
  class recipes in `ui.ts`-style helpers, not copy-pasted strings.
- **Performance**: code-split routes/panels (`lazy`), virtualize long lists, debounce input-driven queries,
  memoize only when a profile shows the need.

## 7. Rust (Tauri shell) best practices

- The shell stays thin: lifecycle, OS integration, IPC. Product logic goes to Python or React.
- One module per concern; `lib.rs` wires. Public items documented (`///`).
- No `unwrap()` (clippy-denied) and no `expect()` outside startup invariants with a reason; errors are typed
  (`thiserror`-style enums or `String` at the IPC edge) and mapped to user-facing messages in one place.
- Async on the Tauri runtime; no blocking calls in async commands (`spawn_blocking`); shared state behind
  `Mutex`/`RwLock` held for the shortest time, never across `.await` unless it is a `tokio` lock.
- Commands are typed (`serde` structs, `camelCase` on the wire) and mirrored by one TS wrapper in `src/lib/tauri.ts`.
- Minimal dependencies (installer size): prefer std / tokio over large crates; platform crates behind `cfg`.

## 8. SQL and storage best practices

- One writer per SQLite file; batch writes in transactions; WAL pragmas from `sqlite_tuning` (SPEC-000).
- Every query scoped by `user_id` where the table has one (CLAUDE.md rule 1). No `SELECT *` in code paths that
  matter; select the columns you use.
- Schema changes only through migrations; never edit a released revision. Retention jobs delete in bounded batches.

## 9. Tests

- Test behaviour through public interfaces, not internals. One reason to fail per test; descriptive names
  (`test_reader_is_not_blocked_by_open_write_transaction`).
- Arrange–act–assert; fakes over mocks for our own interfaces; inject clocks and randomness; no real network, home
  directory, keychain or LLM in unit tests; no sleeps longer than a fraction of a second.
- Every bug fix starts with a failing test. Every acceptance criterion in the spec has a test.
- Run only the tests for changed code during a step; full suite when RULEBOOK §7 requires it. Playwright for UI
  flows that unit tests can't cover.

## 10. Self-review checklist (before every commit)

- [ ] Does each new unit have one responsibility, a clear name and an interface someone else can reuse?
- [ ] Did I search for existing code first? Is anything duplicated?
- [ ] Are dependencies injected? Does a self-contained package still import only itself?
- [ ] Are errors specific, handled at the right boundary, logged without secrets?
- [ ] Is anything blocking the event loop or unbounded (queue, fan-out, memory)?
- [ ] Types complete; lint, typecheck and the changed tests green?
- [ ] Spec, docs, STEPS/STATUS updated?
