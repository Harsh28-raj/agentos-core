# Bug Audit (2026-10-31)

Full-project audit of v1.0 (commit `d114c30`) and the fixes that followed. "Verified" = how the fix was checked:
**T** automated test in `backend/tests`, **E2E** Playwright run against the real backend, **PG** manual run on real Postgres,
**R** code review only.

## Fixed

| # | Sev | Bug (v1.0) | Fix | Verified |
|---|---|---|---|---|
| 1 | 🔴 | Frontend hardcoded `user_id/thread_id = default_user`: all users shared one chat and the owner's Gmail/Calendar | Identity from JWT; per-user threads; per-user Google tokens | T, E2E |
| 2 | 🔴 | Chat/approve/history/upload/logs had no auth; `user_id` trusted from body | `get_current_user` on every endpoint | T |
| 3 | 🔴 | Code interpreter ran arbitrary code with all secrets in env | Off by default; no secrets in env, `-I`, rlimits, temp dir. **Still not a sandbox** (see SECURITY.md) | T |
| 4 | 🔴 | `analyze_image` opened any server path | Only bare names inside `UPLOAD_DIR/<user_id>/` | T |
| 5 | 🔴 | Hardcoded fallback JWT secret | Random per-process secret when unset | R |
| 6 | 🔴 | Vector memory shared across users | `user_id` metadata + filtered search | R |
| 7 | 🔴 | History delete used user input in a Redis `SCAN` glob | `checkpointer.adelete_thread(key)`, thread id regex | T |
| 8 | 🟠 | CORS `*` with credentials | Configurable origins, credentials off | R |
| 9 | 🔴 | Substring approval matching: "no, don't do it" → CONFIRM | Whole-word classifier, negatives win, unclear re-asks | T (+ mutation check) |
| 10 | 🔴 | Streaming endpoint could never resume a tool interrupt | `Command(resume=...)` on all paths | T, E2E |
| 11 | 🔴 | `update_state` while paused wiped the pending interrupt | Never edit state while paused | T |
| 12 | 🟠 | Trimming with `RemoveMessage` split tool calls from results | Stored history untouched; `context_window()` for model input | T |
| 13 | 🔴 | Sync `RedisSaver` raises `NotImplementedError` in async code; memory fallback lost approvals | Async Postgres/Redis savers in lifespan | PG |
| 14 | 🟠 | Approval logs written under `user_id` instead of thread | Logged under the thread key | T |
| 15 | 🟡 | `/chat/approve` returned no reply | Returns the agent's final reply / next pause | T |
| 16 | 🟡 | EDIT args sent as Python repr + `ast.literal_eval` | JSON dict resume value | T |
| 17 | 🟡 | Only the first interrupt handled | All pending interrupts answered | R |
| 18 | 🟠 | `send_email` by draft id showed no recipient/subject/body | Draft fetched for the preview; edits send a new message | R |
| 19 | 🟠 | Workers went straight to END: no multi-agent chaining | Workers return to supervisor, hop cap | T |
| 20 | 🟠 | Vision used a text-only model | `GROQ_VISION_MODEL` (vision model) | R (not run against Groq) |
| 21 | 🟠 | No Google OAuth in the app | Per-user OAuth endpoints + Connect Google button | R (not run against Google) |
| 22 | 🟠 | No current date; events without `timeZone`; free/busy hardcoded UTC | `now_context()` in prompts, `DEFAULT_TIMEZONE` | T (timeZone sent) |
| 23 | 🟡 | Nested multipart email bodies came back empty | Recursive walk, charset, HTML fallback | T |
| 24 | 🟠 | No approval UI, history never loaded, stream unused | ApprovalCard, history + pending on load, streaming chat | E2E |
| 25 | 🟡 | Dashboard data hardcoded | `/system/status` + audit log | E2E |
| 27 | 🟡 | Frontend read `error.message`, FastAPI sends `detail` → "API Error" | `errorMessage()` parses `detail` | E2E |
| 28 | 🟡 | `refresh_token` stored as "undefined" | Removed; 401 → logout | E2E |
| 29 | 🟡 | Upload 400s became 500 | Proper status codes | T |
| 30 | 🟡 | Failed memory save reported success | `add_to_memory` raises → 503 | T |
| 31 | 🟡 | No upload size limit; blocking calls on event loop | `MAX_UPLOAD_MB`, `run_in_threadpool` | T |
| 32 | 🟡 | History showed tool outputs as assistant messages | Only user/assistant text | T |
| 33 | 🟡 | Stale `next` from a crashed run treated as pending approval | Only real interrupts count | T |
| 34 | 🟡 | `9**9**9` hung the calculator | Exponent and magnitude caps | T |
| 35 | 🔵 | `ast.Num` removed in Python 3.14 | `ast.Constant` only | T |
| 36 | 🔵 | Weather location not URL-encoded | `quote()` | R |
| 37 | 🟡 | `+psycopg` URL but only psycopg2 installed | `psycopg[binary,pool]` pinned | PG |
| 38 | 🔵 | Empty `DATABASE_URL` became `"?sslmode=require"` | URL normalisation in one place | R |
| 39 | 🔵 | Registration race → 500 | `IntegrityError` → 400 | R |
| 40 | 🔵 | bcrypt ≥5 raises on >72-byte passwords; no policy | 8–72 byte validation | T |
| 41 | 🔵 | Deprecated `datetime.utcnow` | timezone-aware now | R |
| 42 | 🟡 | Unpinned requirements | Pinned + `requirements-dev.txt` | T |
| 43 | 🔵 | ~30 one-off patch scripts in the repo | Deleted | — |
| 44 | 🔵 | Dead `ai/agent.py`; fixed fallback tool-call id | Deleted; unique ids | T |
| 45 | 🔵 | `ChatGroq(...)` copied 9 times | `get_llm()` factory | — |
| 46 | 🔵 | "Tests" called the live Render URL | Real pytest suite (46 tests) | T |
| 47 | 🔵 | Chroma binaries and `.env.local` committed | Untracked, ignored | — |
| 48 | 🔵 | README endpoints/model/setup wrong | README + docs updated | — |
| 49 | 🔵 | 6 eslint errors | 0 errors, `npm run check` | E2E/lint |

### Found and fixed during the fix work

| Bug | Fix |
|---|---|
| Missing `TAVILY_API_KEY` crashed the whole app at import | Lazy Tavily client; tool reports itself unavailable |
| `CREATE EXTENSION vector` in the same transaction as `create_all`: without pgvector no tables (auth broken) | Separate transaction; `PGVECTOR_AVAILABLE` flag |
| Supervisor routing JSON streamed to the user as tokens | Tokens from the supervisor node are filtered |
| Tool calls after an approval were not audited (only the streaming path logged) | Shared `iter_events()` for every path |
| Paused tool attempt stayed "in progress" forever in the activity panel | Logged as `awaiting_approval`, hidden once resumed |
| Pause message contained markdown the UI does not render | Plain text |
| Landing page kept its own theme state | Uses the shared theme |

## Second audit (2026-11-27)

Full re-audit after the fixes above. Each fix has a regression test in `backend/tests/test_fixes.py` named
`test_<#>_…` (**T**). **P** = the bug was first reproduced with a probe test before fixing. Frontend changes are
checked by `npm run check` (lint + types + build), **L**.

| # | Sev | Bug | Fix | Verified |
|---|---|---|---|---|
| 50 | 🔴 | Two concurrent resumes of one approval (double click, two tabs, retry) executed the side effect twice | One run per thread (`thread_guard`); a second request gets 409 | P, T |
| 51 | 🔴 | Several parallel pending actions: only one was shown, but Approve/"yes" approved all and EDIT args were applied to every action | All actions returned (`interrupts`) and shown; EDIT targets `interrupt_id`; stale `interrupt_ids` → 409; one audit row per action | P, T, L |
| 52 | 🔴 | `send_email(draft_id, recipient=…)` previewed the model's recipient but sent the stored draft to its own recipient | Differing args → merged content previewed and sent as a new message; blank edits refused | P, T |
| 53 | 🔴 | OAuth callback stored tokens for whoever `state` named: a victim consenting to an attacker's link gave the attacker their Gmail | Callback stores nothing; `POST /integrations/google/complete` with the user's JWT must match `state.uid` | T, L |
| 54 | 🔴 | Code interpreter ran without approval (prompt injection via email → server code execution); no process limit; unbounded stdout in memory | Approval of the exact code; NPROC limit via in-child bootstrap (no `preexec_fn`); output to capped files; process-group kill | T |
| 55 | 🟠 | Fallback parser turned any JSON answer with a `"name"` key into a bogus tool call and erased the text | Only names of tools bound to the model are converted | P, T |
| 56 | 🟠 | Text-printed tool-call JSON (and tokens of models called inside tools) were streamed to the user | `TokenGate` holds back possible payloads; tokens from the `tools` node are silent | P, T |
| 57 | 🟠 | Uploaded documents stored as one embedding (only the first ~512 tokens searchable); recall dumped whole documents into the prompt | ~1200-char overlapping chunks; recall results capped | T |
| 58 | 🟠 | `PyPDF2==3.0.1` unmaintained, infinite-loop CVE-2023-36464 | `pypdf==7.2.0`, 300-page cap | T |
| 59 | 🟠 | A client disconnect cancelled the run mid-way (possibly after a tool acted, before checkpointing) | Runs detached from the connection (`run_detached`, SSE producer task) | T |
| 60 | 🟠 | One failed vector-store start disabled memory until restart, while status still said ONLINE | Retry after 60 s; status reports the failure; `pool_pre_ping` | T |
| 61 | 🟠 | Checkpoint pool never checked connections; Neon idle disconnects failed the first chat after a quiet period | `check=AsyncConnectionPool.check_connection`, `max_idle` | R |
| 62 | 🟠 | Full-mailbox scope `https://mail.google.com/` (includes permanent delete) | `gmail.readonly`, `gmail.compose`, `calendar.events`, `calendar.freebusy`; old tokens keep their grant on refresh | T |
| 63 | 🟠 | `remember_fact` wrote without approval: injected web/email text could be persisted and resurface later | Approval (all workers are now direct subgraph nodes so any can pause) | T |
| 64 | 🟠 | Frontend deleted the session on any `/auth/me` failure (network, 5xx, cold start) | Only 401 logs out; retries with back-off, then Retry / Sign out screen | L |
| 65 | 🟠 | Emoji `print()` at import crashed on non-UTF-8 stdout → graph not built, misleading "check GROQ_API_KEY" | `logger.warning`, ASCII | P, T |
| 66 | 🟡 | "yes, no problem", "sure, why not" were read as REJECT | Fixed approving idioms removed before the negative check (other negatives still reject) | P, T |
| 67 | 🔵 | Code interpreter env lacked `SYSTEMROOT` on Windows | Added. *Not reproduced on Python 3.14 — defensive* | — |
| 68 | 🔵 | Calculator returned complex numbers (`(-8) ** 0.5`) | Rejected | P, T |
| 69 | 🔵 | Image saved before analysis: a failed upload left a file the vision agent listed; blocking write on the event loop | Saved after success, in a thread | T |
| 70 | 🔵 | Wrapped worker with empty final content showed a Python repr | Wrapper removed (direct subgraph nodes) | T (suite) |
| 71 | 🔵 | 401 on the SSE stream did not log out | `notifyUnauthorized` shared by stream and requests | L |
| 72 | 🔵 | Disconnect Google errors were unhandled | Caught and shown | L |
| 73 | 🔵 | Activity panel marked results as failed when the text merely contained "error"/"failed" | Server sets status `failed` from the result's start (`tool_failed`) | T, L |
| 74 | 🔵 | `DATABASE_URL` query string dropped (`sslmode=disable`, `channel_binding` lost) | `postgres_urls()` keeps options; asyncpg gets only `ssl` | T |
| 75 | 🔵 | Invalid `DEFAULT_TIMEZONE`: prompt fell back to UTC but Calendar got the invalid name | Validated once in config, UTC everywhere | T |
| 76 | 🔵 | Login for an unknown email skipped bcrypt (timing reveals registered emails) | `burn_password_check` | T |
| 77 | 🔵 | ApprovalCard could not fill empty fields (no description/attendees) | Per-tool `EDITABLE` fields | L |
| 78 | 🔵 | Both `package-lock.json` and `pnpm-lock.yaml` committed | `pnpm-lock.yaml` removed (docs use npm) | — |

### Found in use (2026-11-27)

| # | Sev | Bug / gap | Fix | Verified |
|---|---|---|---|---|
| 79 | 🟠 | Sending the same message twice ("hlo") got "I couldn't produce an answer": the router answered FINISH for a new message | A new user message always goes to a worker (code guard + router rule) | T, live |
| 80 | 🟠 | Prompts were short per-agent texts with no shared rules; injection defence was a single sentence in some prompts | `prompts.py` (shared `BASE_RULES` + structured role prompts) and `guardrails.py` (delimited, tag-proof, flagged untrusted content) | T, live |
| 86 | 🟠 | Models sometimes repeated `draft_email` (up to 6 identical drafts in one turn) | Identical drafts within 120 s return the existing draft id; explicit-request rule (act, don't ask "shall I?") | T, evals |
| 85 | 🟡 | Weaker (fallback) models chained an extra worker after a complete answer (wasted tokens; once proposed an unasked memory save) | A second worker runs only when the user's message asks for several steps (`asks_for_more_than_one_step`) | T, evals |
| 84 | 🟡 | No visibility into speed, tokens, fallbacks or errors | `turn_metrics` per turn, `GET /system/metrics`, Insights page, LangSmith tracing (opt-in, runs tagged by user/thread) | T, E2E |
| 83 | 🟠 | One model only: when Groq retired it every chat failed | `GROQ_FALLBACK_MODELS` chain for router and workers, fast hand-over, `models` in the `done` event, warning log | T, live (broken primary → answered by `gpt-oss-20b`) |
| 82 | 🟠 | No rate limiting or quotas: login brute force, one user could exhaust the Groq quota | Per-IP auth limit, per-user chat/upload limits, daily message quota in Postgres, token usage, 429 + Retry-After, usage shown in the UI | T |
| 81 | 🟡 | No conversation list: "New chat" made old conversations unreachable | `chat_threads` table, `GET/PATCH /chat/threads`, sidebar with grouping, rename, delete | T, E2E |

## Partially fixed / open

| # | Item | Status |
|---|---|---|
| 26 | Theme toggle ignored by dashboard | **Fixed** for dashboard and auth pages; landing page visuals remain dark-only by design choice |
| 3 | Code interpreter isolation | Mitigated and off by default; needs an external sandbox to be safe for multi-user use |
| — | `create_react_agent` is deprecated in LangGraph 1.x (removed in 2.0) | Pinned to 1.2.x; migrate to `langchain.agents.create_agent` before upgrading |
| — | JWT in localStorage, no refresh/revocation, no email verification | Open — see SECURITY.md "Known gaps" (rate limiting done, #82) |
| — | Uploaded images on local disk | Lost on Render redeploys unless `UPLOAD_DIR` is a persistent disk |
| — | Real-provider behaviour (routing quality — verified live with Groq `qwen/qwen3.8-27b` for chat/tools/streaming/approvals; Gmail, Calendar, Tavily, vision, OAuth round trip) | Not exercised in automated tests; verify on staging (incl. the new scopes and `/integrations/google/complete`) |
| — | Eval `gmail-send`: after "send it" a fallback model claimed Gmail was not connected instead of calling `send_email` | **Fixed in code, eval re-run pending.** Tool binding was already correct (`bind_tools` on each model before `with_fallbacks`). Forcing `gpt-oss-20b` showed three failure modes: router sent the reply to `research_agent`; Gmail agent asked "which draft?"; Gmail agent claimed "not connected" after a successful tool call. Fix: follow-up replies route back to the previous worker in code, Gmail prompt says to send the earlier `draft_id` without asking, and no longer suggests "not connected" unless a tool returned it. Primary model passes; fallback re-run blocked by the Groq daily token limit |
| 50 | One-run-per-thread lock | Per process: with several uvicorn workers or instances it needs a shared lock (Postgres advisory lock / Redis) |
