# Running and Deploying

## Local development

Backend:
```bash
cd backend
python -m venv venv && source venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env    # fill in GROQ_API_KEY, DATABASE_URL, JWT_SECRET_KEY, ENCRYPTION_KEY
uvicorn app.main:app --reload --port 10000
# or: pip install -e . && agentos serve --reload   (binds 127.0.0.1 by default)
```
Frontend:
```bash
cd frontend
npm install
cp .env.example .env.local
npm run dev
```
Open http://localhost:5173, register, log in. Swagger: http://localhost:10000/docs.

Quick local Postgres with pgvector:
```bash
docker run -d --name agentos-db -e POSTGRES_PASSWORD=pw -p 5432:5432 pgvector/pgvector:pg16
```
then `DATABASE_URL=postgresql://postgres:pw@localhost:5432/postgres`.

## Docker (whole stack, one command)

```bash
docker compose up --build        # frontend http://localhost:8080 · backend http://localhost:10000
docker compose down              # stop (data stays in the pgdata / backend-data volumes)
```
- `db`: Postgres 17 with pgvector (checkpoints, memory, users, logs). Overrides `DATABASE_URL`.
- `backend`: `backend/Dockerfile`, non-root, one uvicorn worker, health check on `/`, uploads and the embedding-model
  cache in the `backend-data` volume. Secrets come from `backend/.env` at runtime (`env_file`) and are excluded from
  the image by `.dockerignore`.
- `frontend`: built with `VITE_API_BASE_URL` as a build argument, served by nginx (`frontend/nginx.conf`: SPA
  fallback, long cache for hashed assets, `nosniff` / `DENY` / referrer headers).
- For Google OAuth with compose, the redirect URI stays `http://localhost:10000/api/v1/integrations/google/callback`.
- CI builds both images on every push (`docker` job).

On your own server/domain: put a TLS reverse proxy (Caddy, nginx, Traefik) in front, build the frontend with
`VITE_API_BASE_URL=https://api.<domain>`, set `CORS_ORIGINS` / `FRONTEND_URL` / `GOOGLE_REDIRECT_URI` to your domains and
`TRUST_PROXY_HEADERS=true` so rate limits see real client IPs. Keep one backend container (see the per-process notes).

## Production (Render + Vercel + Neon)

**Database (Neon)**: create a project; the pooled connection string works (`prepare_threshold=0` is set).
pgvector is available on Neon (`CREATE EXTENSION vector` runs at startup).

**Backend (Render, Web Service)**
- Root directory `backend`, build `pip install -r requirements.txt`, start `uvicorn app.main:app --host 0.0.0.0 --port $PORT`.
  Keep **one** worker process: the one-run-per-thread lock that prevents double execution of approvals is per process.
- Env: everything marked required in [CONFIGURATION.md](CONFIGURATION.md), plus
  `CORS_ORIGINS=https://<your-vercel-domain>`, `FRONTEND_URL=https://<your-vercel-domain>`, `DEFAULT_TIMEZONE`.
- Uploaded images live on local disk (`UPLOAD_DIR`); on Render free tier they vanish on redeploy (text is still in memory).
  Attach a persistent disk and point `UPLOAD_DIR` at it if you need them.

**Frontend (Vercel)**: root `frontend`, build `npm run build` (npm; `package-lock.json` is the only lockfile), output `dist`, env `VITE_API_BASE_URL=https://<render-backend>`.

## Google OAuth (Gmail + Calendar), per user

1. Google Cloud console → enable **Gmail API** and **Google Calendar API**.
2. OAuth consent screen: add scopes `gmail.readonly`, `gmail.compose`, `calendar.events`, `calendar.freebusy`
   (`https://www.googleapis.com/auth/<name>`; least privilege — see `GOOGLE_SCOPES` in `app/core/config.py`);
   while in "Testing", add each user's Google address as a test user.
3. Credentials → OAuth client ID → **Web application**; authorized redirect URI =
   `https://<backend>/api/v1/integrations/google/callback` (local: `http://localhost:10000/api/v1/integrations/google/callback`).
4. Set `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI`, `ENCRYPTION_KEY`, `FRONTEND_URL`.
5. In the dashboard click **Connect Google** → consent → redirected back to the dashboard, which finishes the
   connection with `POST /integrations/google/complete` (only for the account that started it).

Fallback for the owner without OAuth configured, from `backend/`: `python scripts/generate_token.py` (needs
`credentials.json` in `backend/`, desktop client), then `python scripts/migrate_token.py --email you@example.com`.

## Upgrading from v1.0 (before the security fixes)

- **Logins keep working** (same `users` table, emails now matched case-insensitively). Set `JWT_SECRET_KEY` so sessions survive restarts.
- **Old conversations are not visible**: they were stored under the shared `default_user` thread key, which no user can access now.
- **Google token**: v1.0 stored it under `user_id="default_user"`, which is no longer used. Reconnect with
  **Connect Google** (or `scripts/migrate_token.py --email ...`). The old row can be deleted:
  `DELETE FROM user_tokens WHERE user_id = 'default_user';`
- **Code interpreter is now off** — set `ENABLE_CODE_INTERPRETER=true` only after reading [SECURITY.md](SECURITY.md).
- **Checkpoints move to Postgres** automatically when `DATABASE_URL` is set (tables created on startup).
- Set `GROQ_VISION_MODEL` if the default vision model is not available on your Groq account.
- Old long-term memories have no `user_id` and are therefore not returned to anyone.

## Repository reorganisation (2026-11-27) — action needed on Render

- The backend folder was renamed `api-1/` → **`backend/`**. In Render → service → Settings set
  **Root Directory = `backend`** (build/start commands are unchanged).
- **`main` is the only long-lived branch** and the GitHub default (`backend-ml` and `frontend` were merged and
  deleted). In Render → Settings → Build & Deploy set **Branch = `main`**. Vercel already deploys Production from `main`.
- Token helpers moved to `backend/scripts/` (run them from `backend/`).

## Upgrading to the second audit fixes (#50–#78)

- `pip install -r requirements.txt` (PyPDF2 → `pypdf`).
- Google: accounts connected earlier keep working with their old (broader) grant. Click **Disconnect** then
  **Connect Google** to move them to the least-privilege scopes. Update the scopes on the OAuth consent screen.
- Approvals for `remember_fact` and (if enabled) the code interpreter now appear in the dashboard.
- Documents uploaded earlier are stored as one record each; re-upload long PDFs to get chunked, searchable memory.
