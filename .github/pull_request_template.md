## What and why

<!-- What does this change, and why? Link the issue: "Closes #123". -->

## How it was tested

<!-- Commands you ran, new tests, manual checks. -->

## Checklist

- [ ] `cd backend && ruff check . && pytest` passes (and `cd frontend && npm run check` for frontend changes)
- [ ] Tests added for new endpoints and approval paths
- [ ] User identity only from `get_current_user`; every query, key and path scoped by `user.id`
- [ ] No `update_state` on a paused thread; no stored messages deleted; approvals resume with `Command(resume=...)`
- [ ] Side-effecting tools call `interrupt()` with a full preview before acting
- [ ] New env vars added to `config.py`, `backend/.env.example` and `docs/CONFIGURATION.md`
- [ ] Schema changes have an Alembic revision that works on SQLite and Postgres
- [ ] `docs/` updated for behaviour changes
- [ ] Agent or prompt changes are called out (they may need an eval run)
- [ ] No secrets committed
