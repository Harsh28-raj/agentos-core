# SPEC-P5.3: Watches ("tell me when they reply")

**Step:** P5.3 · **Status:** done · **Migration:** ✔ (0005) · **FINAL_PLAN:** §2 Watches, §6.4 · **Needs:**
P5.2a/b (mail digest, triage `ask_json`, `TtlCache`), P5.4b (host API, D-48)

## Goal
The user waits for answers: a job application, a quote, a client. A Watch remembers what to wait for, notices the
reply within ~5 minutes, says what kind of reply it is (an interview invite is high priority), and after 7 quiet days
offers a follow-up draft that is only created after the user approves its exact text.

## Non-goals
Sending mail (the follow-up is a Gmail **draft**); OS-level toasts (need `tauri-plugin-notification` in `src-tauri/`,
a later step: P5.3 notifies in the app); watches on other mail providers; server mode (desktop only, like the
scheduler).

## User flows
1. **From chat:** "tell me when Stripe replies about my application" → the agent calls `watch_create` (extension
   `watches`) → approval card with the exact JSON (label, kind, company / domain / thread, contact) → confirm → watch
   saved. Reject → nothing saved.
2. **Suggested:** Watches panel → "Suggested" lists recent sent threads that look like they await an answer (sent in
   the last 14 days, no reply in the inbox, subject/snippet has an application / request keyword) → Watch (the user's
   own click, no agent involved) or Dismiss (never suggested again).
3. **Reply:** the poll job (5 min) reads new inbox messages via `history.list`, matches them to watches (thread →
   domain → company name), classifies the reply (interview / assignment / rejection / other), marks the watch
   `replied`, stores the event and adds a notification (interview / assignment = high priority). The desktop shows it
   as a toast and in the Watches panel.
4. **Follow-up:** 7 days after the watch's start (the sent date for suggested ones) with no reply → `followup_due` +
   one notification. Panel button "Draft follow-up" opens Chat with a prepared request; the agent writes the text and
   calls `watch_followup_draft` → approval card with `to`, `subject`, `body` → confirm → a Gmail draft in that thread
   (not sent), watch `followed_up` (still watching for the reply).
5. Stop watching: panel button, or `watch_stop` from chat (approval).

## Data model (migration 0005)
- `watches(id, user_id, kind, label, match_rules JSON, status, created_at, last_checked, last_event JSON)` (FINAL_PLAN
  §6.4), index on `user_id`. `kind`: `job` | `reply`. `match_rules`: `{thread_id?, domain?, company?, contact?,
  since?}` (at least one of thread_id / domain / company). `status`: `active`, `followup_due`, `followed_up`
  (watching), `replied`, `stopped`, `dismissed` (dismissed = a refused suggestion, keyed by thread).
- `mail_cursors(user_id PK, history_id, updated_at)`: where the poll job continues.
- `notifications(id, user_id, kind, title, body, priority, link, created_at, read_at)`, index on `user_id`.

## Contract
REST (desktop only, `get_current_user`, 404 in server mode):
- `GET /api/v1/watches` → `{watches: [WatchView]}` (watching first, newest first; `dismissed` hidden).
  `WatchView = {id, kind, label, status, rules, created_at, last_checked, last_event, followup_due_at}`.
- `POST /api/v1/watches` `{kind, label, thread_id?, domain?, company?, contact?, since?}` → 201 WatchView; 422 if no
  rule or bad values.
- `POST /api/v1/watches/{id}/stop` → WatchView (`stopped`); 404 for another user's / unknown id.
- `GET /api/v1/watches/suggestions` → `{connected, suggestions: [{thread_id, kind, label, contact, subject,
  sent_at}]}`; `POST /api/v1/watches/suggestions/dismiss` `{thread_id}` → 204.
- `GET /api/v1/notifications?unread=true` → `{notifications: [...]}` (newest first, ≤ 50);
  `POST /api/v1/notifications/{id}/read` → 204; `POST /api/v1/notifications/read-all` → 204.

Host API (D-48, permission `gmail`): `GET /ext-host/watches`; **writes** `POST /ext-host/watches`,
`POST /ext-host/watches/{id}/stop`, `POST /ext-host/watches/{id}/followup-draft` `{to, subject, body}` (→ `{draft_id}`)
answer **403 unless the extension is inside a tool call the user approved** (below).

Extension `watches` (core runtime, `permissions: ["gmail"]`): `watch_list` (read-only), `watch_create`, `watch_stop`,
`watch_followup_draft` (not read-only → approval with a full preview by the gateway).

## Design
- `app/core/watches.py` (pure, no config): `MatchRules`, `InboundMessage`, `match(rules, message) -> "thread" |
  "domain" | "company" | None`; `ReplyClassifier(ask)` (one JSON call on redacted sender / subject / snippet,
  untrusted-data rule; failure → `other`); `priority(category)`; `suggestions(sent, replied_threads, known_threads)`;
  status sets and `FOLLOWUP_AFTER = 7 days`.
- `app/core/watch_store.py`: repository over a sync session (watches, cursor, notifications), every query scoped by
  `user_id`.
- `app/core/watch_gmail.py`: `GmailWatchApi` (`current_history_id`, `inbound_since(history_id)` with paging cap,
  `HistoryExpired` on 404, `sent_threads(days)`, `inbox_thread_ids(days)`, `create_draft(thread_id, to, subject,
  body)`), all Gmail details in one adapter.
- `app/core/watch_service.py`: `WatchService(store_factory, gmail, classifier, clock)`: `poll(user_id)` (skips Gmail
  when nothing is watched; first run / expired cursor = start from now; ignores mail older than a watch; one match per
  watch per poll; follow-up due check), `create` (when nothing else is watched it starts the cursor at now, so a reply
  before the next poll counts; Gmail unreachable → the next poll starts it), `stop`, `suggest`, `dismiss`,
  `followup_draft`.
- Job `watch-poll` every 300 s (+30 s jitter), desktop + scheduler only, local user; Google not connected → skipped.
- **Approved-call scope:** `HostTokens.approved_call(ext_id)` (context manager, counter) and
  `in_approved_call(ext_id)`. The gateway wraps an approved call (never a no-approval call) in it; host write
  endpoints check it. So an extension holding a `gmail` token cannot write on its own timer: only while the user's
  approved tool call is running.
- Desktop: `features/watches/` panel (watching, past, suggested; Stop, Watch, Dismiss, Draft follow-up → Chat via
  `setChatDraft` + navigation context); `features/notifications/` toasts (poll unread every 60 s, show new ones,
  click → mark read + open the linked panel). `lib/navigation` context so panels can open another panel.

## Security and privacy
Only redacted subject / snippet reach the classifier (`redact_codes`, subject as context). Stored events and
notifications hold sender + redacted subject only, never bodies. Every REST query is scoped by `user.id`; host
endpoints act for the local user after `require(ext, gmail)`, and writes only inside an approved call. Drafts are
never sent. The follow-up preview is exactly `{watch_id, to, subject, body}` and that is exactly what is drafted.

## Tests
match: thread / domain (incl. subdomain) / company word / none, own mail ignored; classifier: categories, bad reply →
other, prompt redacted + untrusted; suggestions: keyword, already replied, known thread, limit; store: user scoping;
service.create: starts the cursor when nothing else is watched, keeps a live one, works with Gmail down;
service.poll: first run sets cursor without fetching, a reply before the first poll counts, nothing watched → no Gmail, reply → replied + event +
notification (high for interview), mail older than the watch ignored, expired cursor resets, follow-up due once;
followup_draft: status + draft args; API: CRUD + auth 401 + other user 404 + 422 + server-mode 404, suggestions,
dismiss, notifications read; host: list, write 403 outside approved call, OK inside, 403 without `gmail`; gateway
wraps only approved calls; extension tools via fake transport; migration: one head, upgrade creates tables; desktop:
panel lists + actions, follow-up hand-off, toasts.

## Acceptance criteria
- [x] Watches can be created from chat (approval) and from suggestions (user click), listed and stopped.
- [x] A matching reply is noticed by the poll job, classified, and notified (interview = high priority).
- [x] After 7 days without a reply the user is told and can get a follow-up draft created only after approving its
  exact text.
- [x] Host write endpoints refuse calls outside an approved tool call.

## Results
- Backend: `tests/test_watches.py` 38 tests (rules, classifier, suggestions, store scoping, poll / follow-up / draft,
  REST, host API writes inside / outside an approved call, gateway scope, extension over a fake transport); with
  migrations, gateway, host API, extensions agent / page, desktop mode, scheduler, mail and the no-config-import guard
  (now incl. `watches_ext`): 153 passed. `alembic heads` → `0005` only.
- Desktop: Watches panel 4 tests, notification toasts 4, App + Mail unchanged; `desktop check` 75 tests green;
  api-client 14.
- Found while building: a suggestion to a `@gmail.com` contact would have made a domain rule matching all Gmail mail.
  Suggestions are thread-only and `POST /watches` refuses shared mail provider domains.
- Not yet run against a real mailbox (owner: connect Google, open Watches, send yourself a test application).
