# Configuration

Backend variables are read once in `backend/app/core/config.py` (from the environment or `backend/.env`).
Template: `backend/.env.example`.

## Backend

| Variable | Default | Required | Purpose |
|---|---|:---:|---|
| `ORBAVEL_MODE` (old name `AGENTOS_MODE` still read) | `server` | | `server`: multi-user web app (JWT), reads `backend/.env`. `desktop`: private local daemon. **`backend/.env` is ignored**; settings come from `~/.orbavel/config.toml` (flat `name = value`, environment variables still win, secret-looking names are refused; the `[app]` table holds app settings such as search folders and is not read as environment; edited from the desktop Settings panel via `/api/v1/settings`), secrets from the OS keychain (`orbavel keys set <provider>`; `JWT_SECRET_KEY` and `ENCRYPTION_KEY` are generated there on first start), `DATABASE_URL` defaults to `sqlite:///~/.orbavel/data/orbavel.db` (`agentos.db` in a folder from before the rename, SPEC-P7.4), requests need the local token (`orbavel token`) and a localhost `Host`, and register/login are disabled (D-1, D-5, D-18, D-26) |
| `GROQ_API_KEY` | — | ✅ | Groq inference. Without it the graph is not built and chat returns 503 |
| `DATABASE_URL` (or `NEON_DATABASE_URL`) | — | ✅ prod | Postgres URL (any of `postgres://`, `postgresql://`, `+asyncpg`, `+psycopg`). Query options such as `sslmode` and `channel_binding` are honoured; without `sslmode`, SSL is required unless the host is local (`localhost`, `127.0.0.1`, `db`, `postgres`). `sqlite:///...` works for tests. Without it auth is unavailable |
| `JWT_SECRET_KEY` | random per process | ✅ prod | JWT signing key (≥32 chars). If unset, every restart logs everyone out |
| `ENCRYPTION_KEY` | — | ✅ for Google | Fernet key encrypting Google tokens (`Fernet.generate_key()`) |
| `TAVILY_API_KEY` | — | | Web search; tool reports itself unavailable without it |
| `GROQ_MODEL` | `qwen/qwen3.8-27b` | | Router + worker model. Must support tool calling and JSON mode. Groq retires models: a `model_not_found` error means pick a current one (console.groq.com/docs/models) |
| `GROQ_FALLBACK_MODELS` | `openai/gpt-oss-20b,openai/gpt-oss-120b` | | Comma-separated models tried in order when `GROQ_MODEL` fails (retired, rate-limited, down) — for the router and every worker. Each must support tool calling + JSON mode. With fallbacks set, each model retries once so hand-over takes seconds. Empty disables |
| `GROQ_VISION_MODEL` | `qwen/qwen3.8-27b` | | Must be a Groq **vision** model (image upload + `analyze_image`) |
| `CHECKPOINTER` | `auto` | | `auto` \| `postgres` \| `redis` \| `sqlite` \| `memory`. `auto`: Postgres → Redis (if `REDIS_URL`) → SQLite (if `DATABASE_URL` is a SQLite file; stored in `<name>.checkpoints.db`) → memory |
| `REDIS_URL` | — | | Only for `CHECKPOINTER=redis` (needs Redis Stack) |
| `CORS_ORIGINS` | `*` | | Comma-separated allowed origins, e.g. `https://app.vercel.app,http://localhost:5173`. Credentials are never allowed |
| `FRONTEND_URL` | `http://localhost:5173` | for OAuth | Where the Google callback redirects (`/dashboard#google_code=…`, or `?google=error`); the dashboard then finishes the connection |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | — | for Google | OAuth web client (server). Desktop: a Google Cloud "Desktop app" client: `google_client_id` in `config.toml` (Settings → Google → client ID, checked to end in `.apps.googleusercontent.com`), the secret in the keychain (`orbavel keys set google` or Settings → "Google client secret", entry `google_client_secret`); no redirect URI needed (loopback, SPEC-P5.1b) |
| `GOOGLE_REDIRECT_URI` | — | for Google | `https://<backend>/api/v1/integrations/google/callback` (must match Google console) |
| `DEFAULT_TIMEZONE` | `UTC` (desktop: the computer's own zone, via `tzlocal`) | | IANA zone for "today/tomorrow", calendar events and free/busy (e.g. `Asia/Kolkata`). An invalid name logs a warning and falls back to `UTC` everywhere |
| `ENABLE_CODE_INTERPRETER` | `true` in desktop mode on Windows, else `false` | | Let the coder agent run Python. Desktop: only inside the code sandbox (SPEC-P3.4), never without it. Server: a plain subprocess, read [SECURITY.md](SECURITY.md) first |
| `CODE_TIMEOUT_SECONDS` | `15` | | Wall/CPU limit for interpreter runs |
| `CONTEXT_WINDOW_MESSAGES` | `12` | | History messages sent to models (window always starts at a user message) |
| `MAX_AGENT_HOPS` | `3` | | Max worker runs per user message |
| `RECURSION_LIMIT` | `25` | | LangGraph recursion limit per run |
| `MAX_UPLOAD_MB` | `10` | | Upload size limit |
| `LANGSMITH_TRACING` | `false` | | Send a full trace of every run (router, agents, tools, tokens, timing) to LangSmith. Traces contain message, email and document text |
| `LANGSMITH_API_KEY` | — | for tracing | Key from smith.langchain.com |
| `LANGSMITH_PROJECT` | `orbavel` | | LangSmith project name. Runs are tagged `orbavel` with `user_id` / `thread_id` metadata |
| `RATE_LIMIT_CHAT_PER_MINUTE` | `20` | | Per user: `/chat`, `/chat/stream`, `/chat/approve`. `0` disables |
| `RATE_LIMIT_UPLOAD_PER_MINUTE` | `5` | | Per user: `/upload`. `0` disables |
| `RATE_LIMIT_AUTH_PER_MINUTE` | `10` | | Per client IP: `/auth/login`, `/auth/register` (brute-force guard). `0` disables |
| `DAILY_MESSAGE_QUOTA` | `200` | | Messages per user per UTC day (stored in `usage_daily`). `0` disables |
| `TRUST_PROXY_HEADERS` | `false` | | Read the client IP from `X-Forwarded-For`. Enable only behind a reverse proxy you control, or clients can spoof their IP |
| `CLAUDE_CODE_DIR` | `~/.claude/projects` | | Claude Code session logs for the AI usage tracker. Read **only in desktop mode**, and only usage fields (model, tokens, time, session id, project path), never prompts or code (D-6) |
| `USAGE_BUDGET_WEEKLY_USD` | `0` | | Weekly AI spending budget per user, in API-equivalent USD (`/usage/summary`, `orbavel usage`): warning at 80%, over at 100%. `0` = no budget |
| `USAGE_BUDGET_MONTHLY_USD` | `0` | | Same, per calendar month |
| `SCHEDULER_ENABLED` | `true` in desktop mode, `false` in server mode | | Runs the core scheduler and its collectors (host CPU/RAM/disk/battery every 30 s, top processes every 5 min, in `<data dir>/collectors.db`, 30-day retention). Off by default on servers so the web demo never records its host (SPEC-P1.8) |
| `EXTENSIONS_ENABLED` | `true` | | Desktop mode only: starts the extensions (MCP servers in the built-in folder and `~/.<name>/extensions/`) and adds the extensions agent. `false` = none start. Always off in server mode, whatever the value (one user's local tools must never run for another; SPEC-P2.3) |
| `EXTENSIONS_REGISTRY_URL` | `https://raw.githubusercontent.com/Harsh28-raj/<name>-extensions/main/index.json` | | Desktop mode: the extension registry's `index.json` (https only). Installs verify every release against the publisher keys shipped with the app, never against anything from this URL (SPEC-P3.3, D-47) |
| `OLLAMA_BASE_URL` | `http://127.0.0.1:11434` | | Desktop mode: the local Ollama used to embed the chosen folders' text for meaning search (SPEC-P4.3). Not running = search is keyword-only (BM25), nothing fails |
| `EMBEDDING_MODEL` | `nomic-embed-text` | | Ollama embedding model for content search. Vectors are cached per model, so changing it re-embeds the index once |
| `UPLOAD_DIR` | `backend/uploads`; desktop mode: `<data dir>/uploads` | | Where uploaded images are stored (per-user folders). Use a persistent disk in production |
| `EMBEDDING_CACHE_DIR` | empty (FastEmbed's folder in the system temp dir); desktop mode: `<data dir>/models` | | Where the memory embedding model (`bge-small-en-v1.5`, ~65 MB) is downloaded once. Windows cleans the temp dir, which made every first upload download it again |
| `ACCESS_TOKEN_EXPIRE_DAYS` | `7` | | JWT lifetime |
| `LOG_LEVEL` | `INFO` | | Python logging level |
| `PORT` | `10000` | | The backend's port. `orbavel serve --port N` sets it; extensions reach the core host API at `http://127.0.0.1:<PORT>` (SPEC-P5.4b) |

Generate secrets:
```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```
```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

## Frontend

| Variable | Default | Purpose |
|---|---|---|
| `VITE_API_BASE_URL` | `http://localhost:10000` | Backend origin; `/api/v1` is appended automatically. Set it in Vercel project settings |

Template: `frontend/.env.example` (copy to `.env.local`, which is git-ignored).
