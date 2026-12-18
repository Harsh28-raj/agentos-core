# SPEC-000: Desktop runtime and storage architecture

**Step:** all · **Status:** adopted · **FINAL_PLAN:** §3, §4, §10, §11 · **Decisions:** D-1, D-3, D-5, D-25, D-26,
D-33, D-36, D-37, D-39

## Goal
Pin down the runtime topology, where every byte lives, and the concurrency/caching model, so each step can be
built independently and still fit together.

## Non-goals
Web/server mode stays as it is (Postgres, JWT, Render/Vercel demo). Nothing here may break it.

## Runtime topology

```
apps/desktop (Tauri 2)                         backend (orbaveld = `orbavel serve` in desktop mode)
┌───────────────────────────────┐   spawn       ┌─────────────────────────────────────────────┐
│ Rust: sidecar · tray · hotkey │──────────────▶│ FastAPI on 127.0.0.1:<free port>            │
│ single-instance · keyring     │  --port N     │ lifespan: migrate → open checkpointer →     │
│ updater                       │◀─ /health ────│ build graph → start scheduler → (extensions)│
├───────────────────────────────┤               │ every request: local token + Host check     │
│ React UI (webview)            │── HTTP/SSE ──▶│ routers → services → repos / providers      │
│ shared client (packages/)     │  Bearer token │ scheduler → collectors (self-contained)     │
└───────────────────────────────┘               │ extension supervisor → MCP stdio processes  │
                                                └─────────────────────────────────────────────┘
```

- **Process ownership:** the shell owns `orbaveld` (start, health wait, restart with back-off 1 s → 30 s, kill the
  process tree on exit). `orbaveld` owns extension processes and the scheduler. Nothing outlives its owner.
- **Handshake:** the shell picks a free port and passes `--port`; the backend binds `127.0.0.1` only. Both read the
  local token from the OS keychain (service `brand.KEYCHAIN_SERVICE`, entry `local_token`); the backend creates it on
  first start if missing. The UI gets `{baseUrl, token}` from one Tauri command and keeps the token in memory only.
- **Health:** `GET /health` (no auth, no data) = liveness. Readiness details stay in `/system/status` (auth).
- **Web UI reuse:** desktop and web share one TypeScript client package (types, API client, SSE parser, services);
  UI components are shared only when both apps need the same component.

## Storage layout (all under the data root, resolved by `app.platform.current()`)

```
~/.<name>/                         brand.HOME_DIRNAME; never hard-coded
├── config.toml                    non-secret settings (env wins); written by /settings (P1.6)
├── data/
│   ├── orbavel.db                 app tables (users, threads, logs, turn_metrics, ai_usage, memory_chunks, …), Alembic
│   ├── orbavel.checkpoints.db     LangGraph checkpoints (AsyncSqliteSaver)
│   ├── collectors.db              collector samples (owned by the collectors package, P1.8; 30-day retention)
│   └── search.db                  search index (owned by the search package, P4.x; FTS5 + vectors)
├── uploads/<user_id>/             user files given to the agent
├── extensions/<id>/               unpacked extension + its uv env (P2+)
├── cache/                         rebuildable only: embedding models, extracted text by content hash
└── logs/                          rotating logs (no secrets, no OTPs, no mail bodies)
Secrets: OS keychain only (LLM keys, local token, JWT/encryption keys, Google tokens from P5.1).
User-visible output (exports, saved drafts, reports): a folder the user picks, remembered in config.toml.
```

Rules: one SQLite file per independent writer (a heavy writer never blocks chat); a self-contained package owns its
file and schema (it gets the path injected); `cache/` can be deleted at any time without data loss; `wipe` deletes the
data root and the keychain entries.

## SQLite settings (every file, every connection)
`journal_mode=WAL` · `synchronous=NORMAL` · `busy_timeout=5000` · `foreign_keys=ON` · `temp_store=MEMORY`;
`PRAGMA optimize` on shutdown. Writes are batched in one transaction; high-rate writers (collectors, indexer) buffer
and flush every N rows or T seconds from a single writer task.

## Concurrency model

| Work | Where it runs | Bound |
|---|---|---|
| HTTP handlers, SSE, LLM/API calls | asyncio event loop | per-service `Semaphore` |
| Blocking SDKs (Google, psutil bursts, file stat) | `anyio.to_thread` | default thread limiter |
| CPU-heavy batch (indexing, text extraction, embeddings) | `ProcessPoolExecutor` | `max(1, cpu_count - 1)`, created lazily, shut down in lifespan |
| Periodic jobs | core scheduler: one asyncio task per job, jitter, no overlap (skip if previous run still active) | one scheduler per process |
| Extensions | separate OS processes (MCP stdio) | supervisor restarts with back-off |

## Caching

| Cache | Kind | Invalidation |
|---|---|---|
| pricing, platform, brand | `lru_cache` | process lifetime |
| usage summaries, system status | in-memory TTL (≤ 30 s) keyed by user + args | write to the underlying table bumps a version |
| extracted text, embeddings | `cache/` by content sha256 | content change = new key |
| LLM prompts | provider prompt caching (stable system prompt first) | provider side |
| UI server state | TanStack Query (`staleTime` per query, dedup, background refetch) | mutations invalidate query keys |

## Security
CLAUDE.md rules hold in desktop mode too: identity from `get_current_user` (the local token resolves to the one local
user; data still scoped by `user.id`), approvals via `interrupt()`, extension calls go through the core gateway.
CSP in the webview allows `connect-src` only to `http://127.0.0.1:*`.

## Budgets (FINAL_PLAN §11)
Daemon idle RAM < 200 MB (embedding models excluded) → lazy imports; shell + UI cold start to usable < 2 s after the
sidecar is healthy; Morning Brief first paint < 3 s.
