# Contributing to Orbavel Core

Thanks for helping. Orbavel is a local-first, multi-agent assistant: a FastAPI + LangGraph backend (`backend/`) and
a React + Vite frontend (`frontend/`). Small, focused pull requests are the easiest to review.

## Find your way around

[docs/README.md](docs/README.md) maps every task to one short doc. Read the one you need instead of the whole
codebase: architecture, backend file map, API, agents and tools, approvals (HITL), data and checkpoints, frontend,
configuration, security, testing.

Looking for something to work on? Issues labelled **good first issue** are small and self-contained. The plan and
what is done are in [docs/GAP_LIST.md](docs/GAP_LIST.md).

## Set up

Backend (Python 3.11+). No API keys are needed to run the tests:

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
pytest
ruff check .
```

To run the app you need a Groq key, or none for search, health and usage. See
[docs/CONFIGURATION.md](docs/CONFIGURATION.md) and "Build from source" in the [README](README.md).

Desktop app and TypeScript packages (Node 22+, pnpm as pinned in `package.json`; the shell needs Rust and the
[Tauri prerequisites](https://v2.tauri.app/start/prerequisites/)):

```bash
pnpm install
pnpm --filter desktop check        # lint, typecheck, tests, build
pnpm --filter api-client check
pnpm --filter desktop tauri dev    # run the app; it starts the backend from backend/
```

Web frontend (server mode):

```bash
cd frontend
npm run check      # lint, typecheck, build
```

CI runs `ruff`, `pytest` on Ubuntu, Windows and macOS, the desktop and frontend checks, the Rust checks and the
Docker build. Please run the checks for the parts you changed before opening a PR.

## Rules that must not be broken

These protect users' data and keep approvals safe. A PR that breaks one will not be merged.

1. User identity comes only from `Depends(get_current_user)`. Scope every query, key and path by `user.id`.
2. Never call `update_state` on a paused thread and never delete stored messages. Resume approvals with
   `Command(resume=...)`.
3. Tools with side effects (sending email, creating events, saving memory) must call `interrupt()` with a full
   preview before acting. See [docs/HITL.md](docs/HITL.md).
4. New environment variables go in `backend/app/core/config.py`, `backend/.env.example` and
   [docs/CONFIGURATION.md](docs/CONFIGURATION.md).
5. Keep `docs/` in sync with behaviour changes, and add tests for new endpoints and approval paths.

More detail on the security model: [docs/SECURITY.md](docs/SECURITY.md).

## Making a change

- **Branch** from `main` and keep one topic per PR.
- **Database schema:** edit `backend/app/db/models.py`, then
  `cd backend && alembic revision --autogenerate -m "..."` and commit the new file in
  `app/db/migrations/versions/`. Migrations must work on both SQLite and Postgres.
- **OS-specific code** goes only in `backend/app/platform/` (a test enforces this).
- **Commits** follow [Conventional Commits](https://www.conventionalcommits.org/): `feat(scope): ...`,
  `fix(scope): ...`, `docs: ...`, `test: ...`, `chore: ...`.
- **Agent or prompt changes** can change answers in subtle ways. Say so in the PR; maintainers may run the eval
  suite (`python -m evals.run_evals`, needs a Groq key) before merging.
- Don't commit secrets (`.env`, keys, tokens).

## Reporting bugs and security issues

- Bugs and feature ideas: open an issue using the templates.
- Security vulnerabilities: **do not open a public issue.** Follow [SECURITY.md](SECURITY.md).

## License

By contributing, you agree that your contributions are licensed under the [MIT License](LICENSE).
