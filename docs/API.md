# HTTP API

Base URL: `http://localhost:10000` (local) · Swagger UI at `/docs`. All paths below are prefixed with **`/api/v1`**.
Except `register`, `login` and the OAuth `callback`, **every endpoint requires** `Authorization: Bearer <access_token>`
(missing/invalid → `401`). Errors are `{"detail": "..."}` (validation errors: `{"detail": [{"msg": ...}]}`).

`thread_id` everywhere must match `^[A-Za-z0-9_-]{1,64}$` (else `422`). Threads are private to the calling user.

## Auth

| Method | Path | Body | Response |
|---|---|---|---|
| POST | `/auth/register` | `{email, password}` (8–72 bytes) | `201 {message, user: {id, email}}`; `400` "Email already registered" |
| POST | `/auth/login` | `{email, password}` (email case-insensitive) | `{access_token, token_type: "bearer", user: {id, email}}`; `401` |
| GET | `/auth/me` | — | `{id, email}` |

Tokens are HS256 JWTs (`sub` = email), valid `ACCESS_TOKEN_EXPIRE_DAYS` (7). There is no refresh token.

## Chat

### `POST /chat` — non-streaming
Body: `{message: str (1–8000), thread_id?: str = "default", attachments?: [{name, stored_file?}] (≤ 5)}`

`attachments` are files the user uploaded (`POST /upload`) since their last message; `stored_file` is the
upload's `stored_file` (images only, `<32 hex>.<png|jpg|jpeg|webp>`, else `422`). The agents get one line per
file after the message ("[Attached image 'cat.png'. Stored file name for analyze_image: …]"), so "what is in
the image I uploaded?" works; the history still shows only the typed text. Ignored when the message answers
a pending approval.

Responses (`200`; `409` if a previous request for this thread is still running):
```jsonc
{"reply": "Hello!"}                                     // finished
{"reply": "⏸️ Awaiting your approval before executing: create_event",
 "hitl_interrupt": true, "interrupt_data": {...},                  // first action (compat)
 "interrupts": [{"id": "…", "data": {...}}, ...], "pending_count": 1} // every pending action, see HITL.md
{"reply": "⚠️ Something went wrong ...", "error": true} // failure (friendly message)
```
If the thread is paused, `message` is treated as the approval answer ("yes" / "no" / unclear → re-ask).

### `POST /chat/stream` — Server-Sent Events
Same body. `409` before streaming if the thread is busy. Response `text/event-stream`, one JSON object per `data:` line.
The run continues (and is checkpointed) even if the client disconnects.

| `type` | Fields | Meaning |
|---|---|---|
| `thinking` | `content` | Run started |
| `route` | `agent`, `content` | Supervisor handed off to a worker |
| `tool_start` | `tool`, `input`, `content` | Tool began |
| `tool_end` | `tool`, `output` (≤150 chars), `status` (`completed`/`failed`), `content` | Tool finished |
| `token` | `content` | Streamed model text (workers only; router JSON, text-printed tool calls and models called inside tools are never streamed) |
| `hitl_pause` | `content`, `tool`, `pending_args`, `interrupts`, `pending_count` | **Final** — waiting for approval |
| `done` | `reply`, `tokens: {input, output, total, cache_read, cache_write, cost_usd}` (`cost_usd` null if a model has no price), `models` (models that answered; shows a fallback) | **Final** — authoritative final answer |
| `error` | `content` | **Final** — friendly error |

### `POST /chat/approve`
Body: `{thread_id, action: "CONFIRM"|"REJECT"|"EDIT", updated_args?: {...}, interrupt_id?: str, interrupt_ids?: [str], feedback_message?: str}`
- CONFIRM / REJECT apply to every pending action.
- `EDIT` requires `updated_args` (only the fields to change, e.g. `{"subject": "New"}`) → `400` otherwise. It applies to
  the action `interrupt_id` (required when several are pending → `400`) and confirms the others.
- `interrupt_ids` = the actions the user was shown; different from the pending set → `409`.
- No pending action, thread busy, or unknown `interrupt_id` → `409`.
- Response: `{status: "resumed"|"rejected", message, reply, [hitl_interrupt, interrupt_data, interrupts, pending_count]}`
  (another approval can follow if the agent chains a second risky action).

### `GET /chat/threads?limit=100`
The caller's conversations for the history sidebar, most recently active first:
`{threads: [{thread_id, title, created_at, updated_at}]}`. A thread is listed from its first message; the title is the
first line of that message (≤ 60 chars). Every chat/approve request bumps `updated_at`.

### `PATCH /chat/threads/{thread_id}`
Body `{title: str (1–80)}` → `{thread_id, title}` · `404` if the thread is not the caller's.

### `GET /chat/history/{thread_id}`
`{history: [{role: "user"|"assistant", content}], pending: <pause payload>|null, busy: bool}` — only messages the user saw
(no tool messages). `pending` lets the UI restore the approval card after a reload.

### `DELETE /chat/history/{thread_id}`
Deletes all checkpoints of that thread, its audit rows and its sidebar entry. `{status: "success", message}` · `409` while a run is in progress.

## Rate limits
Per-minute limits (sliding window, per user; auth per client IP) and a per-user daily message quota. Exceeding any of
them returns `429 {detail}` with a `Retry-After` header (seconds). Configure in [CONFIGURATION.md](CONFIGURATION.md).

## Usage — `GET /system/usage`
`{messages_today, daily_message_quota, tokens_today, chat_per_minute, resets_in_seconds}` for the caller (UTC day).

## Metrics — `GET /system/metrics?days=7`
The caller's activity for the Insights page (1–90 days): `{days: [{date, turns, tokens, cost_usd, avg_latency_ms}],
totals: {turns, tokens, cache_read_tokens, cost_usd, cost_unknown_turns, avg_latency_ms, p95_latency_ms,
approvals_requested, errors, fallback_turns, tool_calls}, top_tools: [{tool, count}], langsmith}`. Strictly per user.
`cost_usd` is the **list-price** cost from `app/usage/pricing.json` (free-tier use is actually billed $0);
`cost_unknown_turns` counts turns where a model had no price, which are left out of `cost_usd` rather than guessed.

## AI usage — `GET /usage/summary?period=week&by=source`
The caller's AI spending for the current `day` / `week` / `month` (in `DEFAULT_TIMEZONE`; weeks start Monday),
broken down `by` `source` (Orbavel, Claude Code), `model`, `project` or `day`. Each call first pulls in new usage
(Orbavel turns; Claude Code logs **in desktop mode only**, D-28). Response:
`{period, by, timezone, start, end, now, totals: {requests, input_tokens, output_tokens, cache_read_tokens,
cache_write_tokens, cost_usd, unpriced_requests, cache_savings_usd}, breakdown: [{key, ...same fields}],
forecast_cost_usd, budget: {limit_usd, spent_usd, percent, status, forecast_status} | null, claude_code, cost_basis}`.
`forecast_cost_usd` is linear to the end of the period (null in its first 2%). `budget` uses
`USAGE_BUDGET_WEEKLY_USD` / `USAGE_BUDGET_MONTHLY_USD`; `status` is `ok`, `warning` (≥ 80%) or `over` (≥ 100%).
Costs are API-equivalent list prices. Strictly per user. Bad `period` / `by` → 422.
The same report in a terminal: `orbavel usage [--period day|week|month] [--by source|model|project|day] [--json]`.

## Waste insights — `GET /usage/waste?period=week`
Where the caller could save (waste detector, vision §3.5 Level 2), from usage fields only (D-6, D-35):
`{period, note, insights: [{detector, title, evidence, wasted_tokens, wasted_usd, fix, scope}], more, wasted_usd,
spent_usd, share, claude_code}`, most expensive first (top 10; `more` = how many were left out). Detectors:
`bloated_context`, `low_cache`, `unused_cache_writes`, `big_model_small_job`. Amounts are **upper-bound** estimates at
API list prices. Refreshes usage first, like `/usage/summary`. Strictly per user. Terminal: `orbavel usage --waste`.

## Laptop health (desktop mode only) — `GET /health/report`
Auth required; 404 in server mode (SPEC-P2.5). Returns `{status: ok|warning|critical|unknown, checked_at, metrics:
{sampled_at, cpu_percent, ram_percent, ram_used_bytes, ram_total_bytes, disks: [{mount, percent, used_bytes,
total_bytes}], battery_percent, battery_plugged, battery_health_percent} | null, top_processes: [{name, pid,
cpu_percent, rss_bytes}], startup_apps: [str] | null, findings: [{rule, severity, title, evidence, fix}]}`. With
background collection off: `status: "unknown"` and a `reason`. The Health extension's `health_report` tool returns
the same JSON.

## Fast commands (desktop mode only) — `/fast`
Auth required; 404 in server mode (SPEC-P6.3). No model, no key.
- `POST /fast/parse` `{text}` (1–200 chars) → `{math: {expression, display} | null, apps: [{id, name}]}`: arithmetic
  (`15% of 2400`, `sqrt(2)*3`, `2^10`) and Start Menu apps (Store apps too) matching the text (`open <app>` searches apps only).
- `POST /fast/open-app` `{id}` → 204: opens that Start Menu shortcut or Store app. Ids come from `/fast/parse`; paths are never
  accepted. 404 unknown id, 501 on an OS without support. The user's own action: no approval, not an agent tool.

## Calendar — `GET /calendar/agenda?day=today|tomorrow`
Auth required; both modes (SPEC-P5.4a). Read-only, primary Google Calendar of the signed-in user, in
`DEFAULT_TIMEZONE`: `{connected: true, day, date, timezone, events: [{title, start, end, all_day, location}],
free: [{start, end, minutes}]}` (ISO times with offset; all-day events first; cancelled and declined events left out;
free slots of at least 30 min between 09:00 and 18:00, from now for today; all-day and "free" events don't block).
Not connected (or the token can't be refreshed): `{connected: false, day, events: [], free: []}`. A Google error:
502 with a fixed message (details only in the log). `day` other than today/tomorrow: 422.

## Mail — `GET /mail/digest?hours=1..72`, `GET /mail/triage?hours=1..72`, `GET /mail/codes`
Auth required (SPEC-P5.2a, P5.2b). Read-only, the signed-in user's Gmail (metadata: From, Subject, snippet, labels).
- `GET /mail/digest?hours=24` (both modes) → `{connected: true, hours, total, counts: {important, fyi, promo, spam},
  messages: [{id, sender, subject, snippet, received, class, source}]}`: newest first, at most 50, spam only
  counted. Class from Gmail labels (`SPAM` → spam, `CATEGORY_PROMOTIONS` → promo, `IMPORTANT`/`STARRED` → important,
  else fyi); `source` is `labels` (a deciding Gmail label: spam, promotions, social / updates / forums, starred) or
  `fallback` (uncategorised mail, classed by the rule until the model decides). Cached 60 s per user and `hours`.
  Login codes in subject and snippet are `[REDACTED_CODE]`. Not connected → `{connected: false, …, messages: []}`;
  Google error → 502 with a fixed message; `hours` outside 1..72 → 422.
- `GET /mail/triage?hours=24` (both modes) → the digest with Important / FYI decided by the model for `fallback`
  items (`source: "model"`, counts recomputed) plus `triaged: true, summary: "…"` (2-5 sentences). One model call
  per unchanged inbox per 15 min. No model reachable → 200 with the label digest, `triaged: false, summary: null`.
  Not connected / Google error / 422 as for `/digest`.
- `GET /mail/codes` (**desktop only**, 404 in server mode) → `{connected, codes: [{message_id, sender, code,
  received, expires_at}]}`: codes from mail of the last 15 min with a code keyword, newest first, at most 3,
  `expires_at` = received + 10 min. `Cache-Control: no-store`; for the OTP card only, never an agent tool.

## Watches (desktop only) — `/watches/*`
Auth required; 404 in server mode (SPEC-P5.3). Scoped to the signed-in user (another user's id → 404).
- `GET /watches` → `{watches: [{id, kind, label, status, rules, created_at, last_checked, last_event,
  followup_due_at}]}`: watching (`active`, `followup_due`, `followed_up`) first. `last_event` is `{type: "reply",
  sender, subject (redacted), received, category: interview|assignment|rejection|other, matched_by}`,
  `{type: "followup_due", at}` or `{type: "followup_drafted", draft_id, at}`.
- `POST /watches` `{kind: job|reply, label, thread_id?, domain?, company?, contact?, since?}` → 201; 422 without a
  thread / domain / company, on unknown keys, or for a shared mail provider domain (gmail.com, outlook.com, …).
- `POST /watches/{id}/stop` → the watch, `stopped`.
- `GET /watches/suggestions` → `{connected, suggestions: [{thread_id, kind, label, contact, subject, sent_at}]}`:
  sent in the last 14 days, no inbox reply, an application / request keyword, not watched or dismissed (≤ 5).
  Google error → 502. `POST /watches/suggestions/dismiss` `{thread_id}` → 204 (never suggested again).

## Notifications (desktop only) — `/notifications`
`GET /notifications?unread=true` → `{notifications: [{id, kind, title, body, priority: high|normal, link,
created_at, read}]}` (newest first, ≤ 50); `POST /notifications/{id}/read` and `POST /notifications/read-all` → 204.

## Morning Brief (desktop only) — `/brief`
- `GET /brief` → `{date, generated_at, complete, sections: {calendar, mail, usage, health, watches}}`; each section is
  `{status: ok, ...data}` or `{status: pending | not_connected | unavailable}`. From cache; a cold card answers within
  2 s with slow sections `pending` (they finish in the background: ask again). 503 when background jobs are off.
- `GET /brief/summary` → SSE `{type: text, text}` frames, then `{type: done}`, or one `{type: error, message}` (no
  details). Written only from the card's ok sections; cached per card (SPEC-P6.5).

## Extension host API (desktop only, extensions only) — `/ext-host/*`
Not for the app: callers are running extensions with the `X-Extension-Token` the core issued them (D-48,
SPEC-P5.4b); unknown token 401, undeclared permission 403, server mode 404. Acts for the local user.
- `GET /ext-host/calendar/agenda?day=today|tomorrow` (permission `calendar`) → same JSON as `/calendar/agenda`.
- `GET /ext-host/gmail/digest?hours=1..72` (permission `gmail`) → same JSON as `/mail/digest` (codes redacted). There
  is no codes endpoint for extensions.
- `GET /ext-host/gmail/triage?hours=1..72` (permission `gmail`) → same JSON as `/mail/triage`.
- `GET /ext-host/watches` (permission `gmail`) → same JSON as `/watches`.
- **Writes** (permission `gmail` **and** inside a tool call the user approved, else 403, D-52): `POST
  /ext-host/watches` (same body as `/watches`), `POST /ext-host/watches/{id}/stop`, `POST
  /ext-host/watches/{id}/followup-draft` `{to, subject, body}` → `{draft_id}` (a Gmail draft in the watch's thread,
  never sent; 404 when not watching, 409 Google not connected, 502 Google error).

## App usage (desktop mode only) — `GET /app-usage/summary?period=day|week`
Auth required; 404 in server mode (SPEC-P6.4). Returns `{available: true, period, timezone, period_start, period_end,
screen_time_s, apps: [{app, seconds, share, sessions}], days: [{date, seconds}]}`: today, or the last 7 days, in the
user's timezone; top 20 apps by time. Only process names and times are stored (window titles as a keyed hash, never
returned); idle time (no input for 5 min) is not counted. With background collection off, or on an OS where the
foreground window can't be read: `{available: false, reason}`. The `app-usage` extension's `app_usage_summary` tool
returns the same JSON.

## Search (desktop mode only) — `/search`
Auth required; 404 in server mode (SPEC-P4.5). With background jobs off every answer has `available: false` + `reason`.
- `GET /search/files?q=&limit=50&ext=pdf&exts=pdf,docx&after=&before=` (q ≤ 200 chars, limit ≤ 200; `exts` ≤ 20
  extensions of `[a-z0-9]{1,10}`; `after` / `before` epoch seconds, `before` exclusive) → `{available, reason,
  results: [{path, name, folder, ext, is_dir, size, modified (epoch s), highlights: [[start, end]]}]}`: names and paths
  on every fixed drive. `q` may be empty when a filter is given (newest matches first); 422 when there is neither.
- `GET /search/understand?q=&model=false` → `{query, types, exts, after, before (local ISO dates, before exclusive),
  labels, source: "rules" | "model" | "plain", model_available}` (SPEC-P4.4): what a plain-language query means.
  `model=true` asks the model too, only with a Groq key; an invalid or failed answer keeps the rules. Not logged.
- `GET /search/content?q=&limit=20` (limit ≤ 50) → `{available, reason, keyword_only, results: [{path, name, folder,
  snippet, score, matched_by: ["keyword" | "meaning"]}]}`: one hit per document of the chosen folders.
- `GET /search/status` → `{available, reason, files: {files, folders, scanning, roots: [{path, last_scan_at}]} | null,
  content: {documents, chunks, vectors, folders, last_indexed_at, embeddings_available} | null}`.
- `POST /search/open` `{path, action: "open" | "reveal"}` → 204. 400 relative path or a program/script with `open`
  ("use Show in folder"), 403 deny-listed path, 404 missing, 422 bad action, 501 on an OS without support.

## Extensions (desktop mode only) — `/extensions`
Auth required; 404 in server mode (SPEC-P2.6).
- `GET /extensions` → `{available, reason, extensions: [{id, name, version, publisher, description, builtin, enabled,
  state: stopped|starting|running|crashed|failed, tools: [str], last_error, recent_crashes, missing_secrets,
  usage: {calls, tool_errors, failures, denied, approved, busy_s, last_call_at}}], problems: [{id, folder, reason}]}`.
  `available: false` with a `reason` when `EXTENSIONS_ENABLED=false`. `stopped` also means "not started yet"
  (extensions start on first use).
- `PUT /extensions/{id}/enabled` `{"enabled": bool}` → that extension. Saved in `config.toml`
  (`[app] disabled_extensions`) first, then the extension is stopped (off) or started (on, if extensions already
  started). 404 unknown id, 409 extensions off.
- `POST /extensions/{id}/restart` → that extension (clean crash history). 404 unknown, 409 turned off / extensions off.
- `GET /extensions/{id}/logs` → `{lines: [str]}`: the extension's recent stderr lines (memory only). 404 unknown.
- `PUT /extensions/{id}/secrets/{name}` `{value}` (1–4096 chars) → that extension; stores a declared secret in the OS
  keychain and restarts the extension if it runs. `DELETE` same path removes it. 400 undeclared name, 404 unknown
  extension, 503 keychain unavailable. Values are never returned. Each extension also lists `full_trust`,
  `permissions: [{id, label, description, risk}]` and `secrets: [{name, description, set}]` (SPEC-P3.1), and
  `ui_slot: panel | radial | null` from `manifest.ui.slot` (a radial slice, SPEC-P6.1).
- **Registry (SPEC-P3.3):** `GET /extensions/registry?refresh=false` → `{available, reason, entries: [{id, name, version,
  publisher, description, size, permissions: [{id, label, description, risk}], full_trust, installed_version, builtin,
  update_available}]}`; the index is cached 10 min (`refresh=true` re-reads it); an unreachable or malformed registry
  answers 200 with `available: false` and a reason.
- `POST /extensions/install` `{id, version, permissions: [..], full_trust}` (exactly what the prompt showed) → 201 +
  that extension. `POST /extensions/{id}/update` `{version, permissions, full_trust}` → 200 + that extension.
  `DELETE /extensions/{id}` → 204 (stops it, deletes its folder and keychain secrets, drops it from
  `disabled_extensions`). Errors: 404 not in the registry / not installed, 409 built-in, already installed, not newer,
  registry now offers another version, or the release asks for a permission / full trust not approved, 400 signature,
  checksum, archive or manifest check failed, 502 registry or download failed, 503 `uv` missing or the env build
  failed, 500 the extensions folder could not be changed, 422 bad body.

## Upload — `POST /upload`
`multipart/form-data` field `file`: `.pdf`, `.png`, `.jpg`, `.jpeg`, `.webp`, max `MAX_UPLOAD_MB` (10).
- PDF (≤ 300 pages, parsed with `pypdf`) → text extracted; image → described by `GROQ_VISION_MODEL`, then (only if
  that succeeded) saved to `UPLOAD_DIR/<user_id>/<uuid>.<ext>`.
- Text is split into ~1200-char overlapping chunks and embedded into the caller's long-term memory.
- `200 {status, message, content_length, chunks, stored_file}` · `400` bad type/empty · `413` too large · `422` unreadable · `503` memory unavailable.
- The upload is not part of any conversation: the client sends it as an `attachments` entry with the next chat message.

## Logs — `GET /logs/{thread_id}?limit=200`
Audit trail of one of the caller's threads, oldest first:
`{thread_id, logs: [{id, run_id, tool_name, tool_input, tool_output, status, action_taken, original_args, modified_args, human_feedback, latency_ms, reasoning_steps, created_at}]}`.
`status` ∈ `started`, `completed`, `failed`, `awaiting_approval`. HITL rows have `tool_name` `HITL_CONFIRM|HITL_REJECT|HITL_EDIT`.
Legacy alias: `GET /api/logs/{thread_id}` (no `/v1`).

## System — `GET /system/status`
```json
{"llm": {"status": "ONLINE", "model": "qwen/qwen3.8-27b"}, "checkpointer": "postgres",
 "tools": [{"name": "Web Search", "status": "ONLINE", "detail": "Tavily"}, ...], "active_tools": 6}
```

## Google integration
| Method | Path | Notes |
|---|---|---|
| GET | `/integrations/google/status` | `{configured, connected}` |
| POST | `/integrations/google/authorize` | `{url}` → frontend sets `window.location` to it; `503` if OAuth not configured |
| GET | `/integrations/google/callback` | Google redirects here (no JWT). Stores **nothing**: redirects to `FRONTEND_URL/dashboard#google_code=…&google_state=…` (or `?google=error`) |
| POST | `/integrations/google/complete` | `{code, state}` with the user's JWT. Stores the encrypted token only if the JWT user is the user in `state` (`403` otherwise, `400` expired/failed) → `{connected: true}` |
| DELETE | `/integrations/google` | Removes the stored token (desktop: the keychain entry) |
| POST | `/integrations/google/desktop/start` | **Desktop only** (SPEC-P5.1b). Creates a single-use 10-minute state + PKCE verifier, opens Google's consent page in the default browser (only `https://accounts.google.com/` URLs) → `{url, opened}`; `503` when `google_client_id` / the `google` keychain secret are missing. On desktop, `/status` `configured` means this client is set |
| GET | `/integrations/google/desktop/callback` | **Desktop only**, no token (the browser has none): the pending state is the proof. Exchanges the code with the same verifier and saves the tokens in the keychain for the user who started the flow → a fixed HTML page ("connected" / "failed or expired"), nothing from the request echoed |

## Settings (desktop mode only) — `/settings`
Desktop mode only (404 in server mode); local token required. SPEC-P1.6.

| Method | Path | Body | Response |
|---|---|---|---|
| GET | `/settings` | — | `{values, effective, keys, first_run_complete, data_dir, config_file, restart_required}`: `values` = set in `config.toml`, `effective` = in use now, `keys` = `{groq, tavily, openai, anthropic}: set \| not_set \| unavailable` (never values) |
| PATCH | `/settings` | `{values: {key: value \| null}}` (`null` resets) | same view; `restart_required: true` when an env-mapped setting changed. 422 `"<key>: <reason>"` for a bad value or unknown key. Saving `search_folders` starts a content index run at once (not at the next half-hourly run) |
| POST | `/settings/first-run` | — | same view with `first_run_complete: true` |
| PUT | `/settings/keys/{provider}` | `{value}` (1–512 chars) | `{provider, status, restart_required: true}`; stored in the OS keychain, never returned or logged. 404 unknown provider, 503 no keychain |
| DELETE | `/settings/keys/{provider}` | — | same shape |

Settings: `groq_model`, `default_timezone`, `usage_budget_weekly_usd`, `usage_budget_monthly_usd`, `scheduler_enabled`
(restart needed), `search_folders` (existing absolute folders; no restart), `disabled_extensions` (extension ids;
normally written by `PUT /extensions/{id}/enabled`).

## Health
`GET /` → `{"status": "Orbavel Backend is running smoothly! 🚀"}` (no `/api/v1` prefix, no auth).
`GET /health` → `{"status": "ok"}`: liveness for the desktop shell (SPEC-P1.3). No prefix, no auth, no data; the
desktop Host check still applies. Readiness details stay in `GET /api/v1/system/status`.
