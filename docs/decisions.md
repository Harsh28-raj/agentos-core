# Decisions

Decisions not covered by [AGENTOS_VISION.md](AGENTOS_VISION.md). Rule: when unsure, pick the simpler,
more private option and record it here. Newest at the bottom.

## D-1 Desktop mode uses one fixed local user (2026-11-27)
**Decision:** In desktop mode the localhost token resolves, through `get_current_user`, to one fixed local
user record. All code keeps scoping by `user.id`.
**Why:** CLAUDE.md rule 1 (identity from auth, scope by `user.id`) stays true, the web version's multi-user
mode keeps working, and no feature needs a second code path.

## D-2 Keep `backend/` as the daemon; don't move folders (2026-11-27)
**Decision:** The target `daemon/` tree is built inside `backend/app/` (`providers/`, `platform/`,
`collectors/`, `indexer/`, `scheduler/`). The desktop app goes in `apps/desktop/`.
**Why:** Renaming `backend/` breaks Docker, Render, CI and every doc, and the vision forbids breaking the web
version. A rename can happen later as one mechanical PR if it is still wanted.

## D-3 SQLite mode needs its own checkpointer and vector store (2026-11-27)
**Decision:** Desktop storage = SQLite tables (already supported) + an async SQLite LangGraph checkpointer +
a local vector store (e.g. sqlite-vec), selected behind the storage interface. Postgres/pgvector stays the
server/Docker default.
**Why:** Today SQLite mode keeps checkpoints in memory (paused approvals are lost on restart, which breaks
HITL guarantees) and has no long-term memory.

## D-4 Ship the AI Usage Tracker before the desktop shell (2026-11-27)
**Decision:** Releases are reordered: foundations → tracker → waste detector → desktop shell. The tracker
ships on the existing backend and web frontend (Insights page).
**Why:** The tracker is the open-source launch hook and doesn't need Tauri. Parsing Claude Code logs alone is
already done by other tools, so the waste detector is the differentiator and should follow quickly.

## D-5 Localhost API checks the Host header (2026-11-27)
**Decision:** In desktop mode the API rejects requests whose `Host` is not `127.0.0.1:<port>` or
`localhost:<port>`, and CORS allows only the desktop app origin.
**Why:** Defence against DNS rebinding from a malicious web page, on top of the token.

## D-6 Claude Code log parser reads usage fields only (2026-11-27)
**Decision:** The parser extracts model, token counts, timestamps, session id and project path. It never
stores prompts, responses or tool content.
**Why:** Those logs contain the user's full prompts and code.

## D-7 OTPs are redacted at the Gmail tool layer (2026-11-27)
**Decision:** `read_email` / `search_emails` replace detected OTP codes with `[OTP hidden]` before the text
reaches any model. The OTP card reads codes through a separate UI-only endpoint.
**Why:** The existing Gmail agent sends email bodies to the LLM, so a segment-only rule would not hold.

## D-8 Optimizer release is v1.1, not v0.6 (2026-11-27)
**Decision:** Renamed to avoid a version number lower than v1.0 shipping after it.
