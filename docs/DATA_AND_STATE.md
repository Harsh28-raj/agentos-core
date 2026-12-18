# Data and State

## Where state lives

| What | Store | Key / scope |
|---|---|---|
| Users | Postgres `users` | `id` (int), `email` unique |
| Conversation + paused approvals | LangGraph checkpointer (Postgres tables created by `AsyncPostgresSaver.setup()`) | thread key `agentos_new:<user_id>_<thread_id>` |
| Audit trail (tool calls, approvals) | Postgres `episodic_logs` | `thread_id` column = the same thread key |
| Per-turn metrics (Insights) | Postgres `turn_metrics` (latency_ms, input/output tokens, cache_read/cache_write tokens, cost_usd, tools, models, status done/paused/error) | `user_id` (idx), `created_at` (idx) |
| AI usage from every source (tracker) | `ai_usage` (revision `0004`): source `agentos` (copied from `turn_metrics`) or `claude_code` (local logs, desktop mode only); model, project, session_id, tokens, cost_usd, timestamp. Usage fields only (D-6). `ai_usage_files` stores how far each Claude Code log was read | `user_id` (idx), `timestamp` (idx), `(user_id, source, external_id)` unique |
| Daily usage (quota, tokens) | Postgres `usage_daily` (messages, tokens) | `(user_id, day)` unique, day = UTC date |
| Conversation list (sidebar) | Postgres `chat_threads` (title, created_at, updated_at) | `(user_id, thread_id)` unique |
| Google OAuth tokens | Server: Postgres `user_tokens` (Fernet-encrypted JSON). Desktop: OS keychain `google_token.<user_id>` (SPEC-P5.1; old rows migrate on first use) | `(user_id, service_name='google')` unique / one entry per user |
| Long-term memory (facts, uploaded docs) | Postgres: pgvector collection `agent_memory` (langchain-postgres tables). SQLite: `memory_chunks` table (revision `0003`). Text split into ~1200-char overlapping chunks (metadata `chunk`/`chunks`) | metadata `user_id`; every search filters on it |
| Uploaded images | Local disk `UPLOAD_DIR/<user_id>/<uuid>.<ext>` | per user folder |
| Host metrics (collectors, desktop mode) | SQLite `<data dir>/collectors.db`, owned by `app/collectors` (no Alembic; `metadata.create_all`): `system_samples` (every 30 s: CPU %, RAM, fixed drives JSON, battery) and `process_samples` (every 5 min: top 5 by CPU + top 5 by memory, one row each). Written in batches by one writer, deleted after 30 days by a daily job (SPEC-P1.8, D-40). Process names and PIDs only | `ts` (Unix seconds, idx); host-level, no `user_id` (one desktop user) |
| Frontend session | `localStorage`: `access_token`, `theme`, `agentos_thread_<user_id>` | per browser |

## Tables (`app/db/models.py`)

```
users          id PK, email UNIQUE, hashed_password (bcrypt), created_at
episodic_logs  id PK, thread_id (idx), run_id, tool_name, tool_input JSON, tool_output JSON,
               reasoning_steps JSON, status, latency_ms, created_at, action_taken,
               original_args JSON, modified_args JSON, human_feedback TEXT
chat_threads   id PK, user_id (idx), thread_id, title, created_at, updated_at (idx), UNIQUE(user_id, thread_id)
user_tokens    id PK, user_id (idx), service_name, encrypted_data TEXT, updated_at,
               UNIQUE(user_id, service_name)   -- only on newly created tables
watches        id PK, user_id (idx), kind, label, match_rules JSON, status, created_at, last_checked,
               last_event JSON                 -- SPEC-P5.3
mail_cursors   user_id PK, history_id, updated_at  -- where the Watches poll job continues in Gmail history
notifications  id PK, user_id (idx), kind, title, body, priority, link, created_at, read_at
```
**Migrations: Alembic** (`app/db/migrations/`, D-12). `init_db()` runs `alembic upgrade head` on startup through
`app/db/migrate.py`, on the app's own connection, with `render_as_batch=True` so column changes also work on SQLite.
- Revision `0001` (`baseline.py`) is the six tables above. Revision `0002` adds `turn_metrics.cache_read_tokens`,
  `cache_write_tokens` (default 0) and `cost_usd` (NULL when a model had no price). Revision `0003` adds
  `memory_chunks`. Revision `0004` adds `ai_usage` and `ai_usage_files` (AI usage tracker, D-28). Revision `0005` adds
  `watches`, `mail_cursors` and `notifications` (Watches, SPEC-P5.3).
- **Prices** live in `app/usage/pricing.json` (USD per 1M tokens, list prices, with the source URLs and the date they
  were checked). `app/usage/pricing.py` (re-exported as `app.core.pricing`) prices each model call: cache reads cost the model's `cache_read` price, or `input` minus its
  `cached_input_discount`; cache writes cost `cache_write` (5-minute) or `cache_write_1h` (1-hour, Claude). Costs
  are list-price equivalents: free-tier and subscription users don't pay them.
  A model missing from the file gets no cost (`NULL`), never an estimate. Update the file when Groq changes prices. A database created before Alembic (tables present, no
  `alembic_version`) is adopted on first start: missing baseline tables are created, the late `episodic_logs`
  audit columns are added if absent, then it is stamped `0001`. No rows are touched. (Old Postgres databases keep
  `JSONB` for those audit columns; the models say `JSON`. Both work.)
- Only these tables are managed: LangGraph checkpoint tables and the pgvector memory tables are ignored.
- **Changing the schema:** edit `app/db/models.py`, then from `backend/` run
  `alembic revision --autogenerate -m "what changed"` (uses `DATABASE_URL`; a throwaway SQLite URL is fine), check
  the generated file in `app/db/migrations/versions/`, and commit it. `tests/test_migrations.py` fails if models
  and migrations disagree. Never edit a released revision or `baseline.py`.

Timestamps are naive UTC (`created_at + 'Z'` when displaying).

## Checkpointer selection (`app/ai/checkpointer.py`)

`CHECKPOINTER=auto` (default): Postgres if `DATABASE_URL` is Postgres → else Redis if `REDIS_URL` → else SQLite if
`DATABASE_URL` is a SQLite file → else memory.
- **Postgres**: `AsyncPostgresSaver` over a psycopg `AsyncConnectionPool` (`autocommit`, `prepare_threshold=0` for PgBouncer/Neon).
  Verified: an approval paused in one process is resumable after a restart.
- **Redis**: `AsyncRedisSaver` — needs **Redis Stack** (RediSearch/RedisJSON). Plain Redis fails `FT.INFO` and falls back to memory.
- **SQLite** (desktop mode): `AsyncSqliteSaver` in a **separate file** next to the database
  (`orbavel.db` → `orbavel.checkpoints.db`, WAL journal) so checkpoint writes never lock the app's tables. Verified by
  `tests/test_sqlite_storage.py`: an approval paused by one process is resumed by a new process from the file.
- **SQLite settings** (app DB engines, the checkpoint DB and `collectors.db`, `app/db/sqlite_tuning.py`, SPEC-P0.3): WAL,
  `synchronous=NORMAL`, `busy_timeout=5000`, `foreign_keys=ON`, `temp_store=MEMORY` on every connection;
  `PRAGMA optimize` on shutdown. Measured: 500 single-row commits with a concurrent reader 5.1 s → 0.24 s.
- **Memory**: development only; everything is lost on restart. Logged as a warning.
- If the chosen store is unreachable at startup the app logs an error and falls back to memory (it does not crash).
- The checkpoint pool checks each connection before use and retires idle ones (`max_idle=240`), so connections
  closed by Neon while idle do not fail the next chat. The pgvector engine uses `pool_pre_ping`.
- Long-term memory: if the vector store fails to start (e.g. database cold start), it is retried after 60 s instead of
  staying off until restart; `/system/status` shows it OFFLINE meanwhile.

## Thread model

- `thread_id` is chosen by the client (`default`, or `t_<random>` from the New conversation button) and is
  only meaningful together with the authenticated user id.
- `DELETE /chat/history/{thread_id}` → `checkpointer.adelete_thread(key)` + delete its `episodic_logs`.
- There is no endpoint listing a user's threads yet (the UI remembers the current one in localStorage).

## Context size

Stored history grows forever per thread; what the models see is `context_window(messages, CONTEXT_WINDOW_MESSAGES=12)`:
the tail of the history, starting at a `HumanMessage` (so tool call/result pairs stay intact), always including the
latest user message and everything after it.

## Long-term memory

- Embeddings: FastEmbed `BAAI/bge-small-en-v1.5` (CPU, downloaded on first use; first memory call is slow).
- **Postgres:** requires the `vector` extension; `PGVECTOR_AVAILABLE` reflects whether `CREATE EXTENSION` succeeded.
- **SQLite (desktop mode):** `LocalVectorStore` stores each chunk's L2-normalised float32 embedding in `memory_chunks`
  and searches with a brute-force cosine over **the user's own rows only** (numpy); a search without a `user_id`
  filter is refused. Fast for personal-scale memory (thousands of chunks) and needs no native SQLite extension, so it
  works on every OS. `/system/status` shows "Local (SQLite)".
- `add_to_memory` / `search_memory` raise `MemoryUnavailable` or DB errors; tools turn them into messages,
  `/upload` returns `503`.
