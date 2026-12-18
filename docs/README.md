# AgentOS Core — Documentation Index

Each file is self-contained. **Load only the file your task needs** — this is cheaper than reading the code.

| File | Read it when you need to… |
|---|---|
| [PROJECT_OVERVIEW.md](PROJECT_OVERVIEW.md) | Get the whole project on one page: what it is, architecture, progress (51/55 steps) and everything left for v1.0 |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Understand the whole system in 2 minutes: components, request lifecycle, diagrams |
| [BACKEND.md](BACKEND.md) | Find which backend file does what (one line per file) and backend conventions |
| [API.md](API.md) | Call or change an HTTP endpoint: paths, auth, request/response shapes, SSE events |
| [AGENTS_AND_TOOLS.md](AGENTS_AND_TOOLS.md) | Change routing, prompts, a worker agent, or add a tool/agent |
| [EXTENSIONS.md](EXTENSIONS.md) | Write or load an extension: `manifest.json` format, folder layout, discovery rules |
| [HITL.md](HITL.md) | Touch anything about approvals: interrupt(), resume values, chat "yes/no" parsing |
| [DATA_AND_STATE.md](DATA_AND_STATE.md) | Work with the database, checkpointer, thread keys, long-term memory, uploads |
| [DESKTOP.md](DESKTOP.md) | Change the desktop app (`apps/desktop/`, Tauri 2 + React): commands, file map, conventions |
| [RELEASING.md](RELEASING.md) | Ship a new desktop version: bump the version, tag, what the release workflow builds, the download site |
| [FRONTEND.md](FRONTEND.md) | Change the React app: file map, data flow, theme, components |
| [SEARCH.md](SEARCH.md) | Work on file search: the filename index package (`app/search`), its API, schema, ranking, deny-list and benchmark numbers |
| [CONFIGURATION.md](CONFIGURATION.md) | Look up an environment variable |
| [DEPLOYMENT.md](DEPLOYMENT.md) | Run locally, deploy to Render/Vercel/Neon, set up Google OAuth, upgrade from v1.0 |
| [SECURITY.md](SECURITY.md) | Reason about auth, isolation, secrets, the code interpreter, prompt injection |
| [TESTING.md](TESTING.md) | Run or write tests (fake LLMs, approval flows, browser e2e) |
| [BUG_AUDIT.md](BUG_AUDIT.md) | See the 49-bug audit, what was fixed, and what is still open |
| [RULEBOOK.md](RULEBOOK.md) | **Read before writing code.** How we build: spec-driven chain, SOLID/clean-code rules, desktop storage, performance, dependencies, git workflow (no PRs), parallel sessions |
| [CODING_RULES.md](CODING_RULES.md) | **Mandatory coding standard**: SOLID, clean code, reusable code, Python / TypeScript / Rust / SQL best practices, self-review checklist |
| [STATUS.md](STATUS.md) | Where the build is right now: current step, claims by parallel sessions, blockers, done log |
| [STEPS.md](STEPS.md) | The step-by-step plan to v1.0 (from FINAL_PLAN §7) with deps, owned paths and status |
| [GOTCHAS.md](GOTCHAS.md) | Errors and traps already hit, so nobody hits them twice |
| [REFERENCES.md](REFERENCES.md) | **Check before building anything.** Verified reuse map: OpenJarvis files to port (path, lines, step), every dependency with license + latest version, license red flags |
| [specs/](specs/README.md) | One spec per step + SPEC-000 desktop architecture and storage |
| [FINAL_PLAN.md](FINAL_PLAN.md) | **Start here for new work.** The final product and build plan: desktop app, extensions, features, phases, safety rules. Wins over the vision where they conflict (D-37) |
| [AGENTOS_VISION.md](AGENTOS_VISION.md) | Understand where the product is going: desktop app, features, release plan |
| [GAP_LIST.md](GAP_LIST.md) | See what the vision needs that the code doesn't have yet, by release |
| [decisions.md](decisions.md) | Check a design decision not covered by the vision (D-1, D-2, …) |
| [specs/SPEC-P7.4-launch.md](specs/SPEC-P7.4-launch.md) | Rename the product: every place the name lives (`python backend/scripts/brand_places.py`), what to keep |

## 30-second summary

- **Monorepo**: `backend/` = FastAPI + LangGraph backend (Python 3.11+), `frontend/` = React 19 + Vite + Tailwind 4 SPA.
- **Desktop (v1.0)**: `apps/desktop/` = Tauri 2 shell + React UI; it starts the same backend as a local sidecar (`agentosd`, SQLite, a local token instead of JWT). Shared TS packages in `packages/` (pnpm workspace).
- **Flow**: browser → `POST /api/v1/chat/stream` (JWT) → supervisor LangGraph → worker agent (research / coder / vision / gmail / calendar) → tools. Side-effecting tools (`send_email`, `create_calendar_event`) call `interrupt()` and wait for human approval.
- **State**: Postgres holds users, audit logs, encrypted Google tokens, pgvector memory and LangGraph checkpoints (paused approvals survive restarts).
- **LLM**: Groq (`GROQ_MODEL`, default `qwen/qwen3.8-27b`).
- **Every request is authenticated**; the user id always comes from the JWT, never from the request body.

## Conventions for contributors (human or AI)

- Backend tests: `cd backend && pip install -r requirements-dev.txt && pytest` (no API keys needed). Lint: `ruff check .`
- Frontend checks: `cd frontend && npm run check` (lint + typecheck + build).
- New env vars go in `backend/app/core/config.py` **and** [CONFIGURATION.md](CONFIGURATION.md) **and** `backend/.env.example`.
- New endpoints must depend on `get_current_user` and scope data by `user.id` (see [SECURITY.md](SECURITY.md)).
- Keep these docs in sync when you change behaviour they describe.
