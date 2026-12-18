# AgentOS Core — guide for AI assistants

Multi-agent assistant: FastAPI + LangGraph backend (`backend/`), React + Vite frontend (`frontend/`).

**Building v1.0? Read `docs/RULEBOOK.md` and `docs/CODING_RULES.md` (mandatory: SOLID, clean, reusable code), then `docs/STATUS.md`, the step in `docs/STEPS.md`, `docs/GOTCHAS.md` and the step's spec in `docs/specs/`.** `docs/FINAL_PLAN.md` is the single source of truth for what we build; all work goes on branch `build/desktop-v1` (no PRs).

**Start with `docs/README.md`** — it maps every task to one small doc. Read only the doc you need instead of the code:
architecture → `docs/ARCHITECTURE.md`, backend file map → `docs/BACKEND.md`, endpoints → `docs/API.md`,
agents/tools → `docs/AGENTS_AND_TOOLS.md`, approvals → `docs/HITL.md`, DB/checkpoints → `docs/DATA_AND_STATE.md`,
frontend → `docs/FRONTEND.md`, env vars → `docs/CONFIGURATION.md`, security rules → `docs/SECURITY.md`,
tests → `docs/TESTING.md`, known issues → `docs/BUG_AUDIT.md`.

## Commands
- Backend tests (no keys needed): `cd backend && pip install -r requirements-dev.txt && pytest`
- Backend lint: `cd backend && ruff check .` (CI runs it; tests run on Ubuntu and Windows per push, macOS on a manual run; jobs run only for changed areas, see `docs/TESTING.md`)
- Before a push: `python scripts/check_all.py --changed` (CI's steps on this machine), then push with `[skip ci]` in the last commit message (no Actions minutes); run CI by hand before a release
- Backend dev server: `cd backend && uvicorn app.main:app --reload --port 10000` (or, after `pip install -e .`, `agentos serve --reload`)
- Schema change: edit `app/db/models.py`, then `cd backend && alembic revision --autogenerate -m "..."` and commit the new file in `app/db/migrations/versions/` (applied automatically on startup)
- Frontend checks: `cd frontend && npm run check` · dev server: `npm run dev`
- Desktop release: `python scripts/bump_version.py <version>`, commit, `git tag v<version>`, `git push origin HEAD v<version>` (builds Windows/macOS/Ubuntu, keeps the newest two releases; `docs/RELEASING.md`)
- Desktop app (`apps/desktop/`, Tauri 2, pnpm workspace): `pnpm install` then `pnpm --filter desktop check` · dev: `pnpm --filter desktop tauri dev` (see `docs/DESKTOP.md`)

## Rules that must not be broken
1. User identity comes only from `Depends(get_current_user)` (the JWT in server mode, the local token in desktop mode); scope every query/key/path by `user.id`. Only exception: the desktop extension host API (`deps.get_extension_caller`, D-48), which also checks `require(ext, permission)`.
2. Never call `update_state` on a paused thread and never delete stored messages; resume approvals with `Command(resume=...)`.
3. Side-effecting tools must call `interrupt()` with a full preview before acting (`docs/HITL.md`).
4. New env vars go in `app/core/config.py`, `backend/.env.example` and `docs/CONFIGURATION.md`.
5. Keep `docs/` in sync with behaviour changes; add tests for new endpoints and approval paths.
