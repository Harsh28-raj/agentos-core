# SPEC-P6.5: Morning Brief

**Step:** P6.5 · **Status:** done · **FINAL_PLAN:** §2 Morning Brief, §6.5, §11 (first paint < 3 s) ·
**Needs:** P2.5 (health), P5.2a/b (mail), P5.3 (watches, notifications), P5.4a (calendar), usage tracker

## Goal
One screen at the start of the day: today's meetings, what came in by mail, AI spend, machine warnings and pending
Watches. The card paints from cached data in under 3 seconds; a short written summary streams in after it.

## Non-goals
OS-level "unlock" detection; a new data source;
storing the brief on disk (memory cache only); server mode (desktop only).

## User flows
1. The desktop opens Home, where Today's Brief shows a preview of the cached card (SPEC-P1.10c).
2. Open Brief for all sections and the streamed summary. The card and summary can come from cache without another model call.
3. A section whose source is slow or failing shows "loading" / "not connected" / "unavailable"; the rest still shows.

## Contract
- `GET /api/v1/brief` (desktop only, auth) → `{date, generated_at, complete, sections: {calendar, mail, usage, health,
  watches}}`. Each section has `status: "ok" | "pending" | "not_connected" | "unavailable"` plus, when ok:
  - calendar: `{events: [{title, start, end, all_day}] (≤ 8), next_free: {start, end, minutes} | null}`
  - mail: `{total, counts, important: [{sender, subject}] (≤ 5)}` (codes redacted, P5.2a digest)
  - usage: `{today_usd, today_requests, week_usd, budget_status: "ok" | "warning" | "over" | null}`
  - health: `{level, warnings: [{severity, title}] (≤ 3)}` (`level`, not `status`: that key is the section's)
  - watches: `{followup_due: [{id, label}], replies: [{id, label, category, sender}]}` (replies of the last 48 h)
- `GET /api/v1/brief/summary` (desktop only, auth) → `text/event-stream` of `data: {"type": "text", "text"}` frames,
  then `{"type": "done"}`; a model failure → `{"type": "error", "message"}` (fixed text). The same card twice → the
  cached text in one frame.
- api-client: `brief.card()`, `brief.summary(onEvent, signal)`.

## Design
- `app/core/morning_brief.py` (no config import): `BriefSource` protocol (`name`, `collect(user_id) -> dict`,
  blocking); `SourceUnavailable(status)`. `MorningBrief(sources, stream, clock)`:
  - `card(user_id)` (async): the cached card if fresh; else every source in its own thread at once, waiting at most
    `CARD_BUDGET_S = 2.0`; sources still running are `pending` and finish in the background into a per-section
    cache, so the next call has them. Only a complete card is cached as a whole (20 min).
  - `refresh(user_id)` (async): all sources without a budget → cache (the warm job).
  - `summary(user_id, card) -> Iterator[str]`: the injected `stream(system, user)` over the card's ok sections as
    JSON, plus the user's local `time` and `part_of_day` (morning 05-12, afternoon 12-17, evening 17-22, night; the
    prompt says never to assume morning); text cached 20 min per part of day + card fingerprint (sections without
    timestamps).
- `app/core/brief_sources.py`: one adapter per source over the existing services (calendar agenda, mail digest, usage
  summary day + week, health report, watch list); Google not connected → `SourceUnavailable("not_connected")`.
- `app/ai/llm.py`: `stream_text(system, user) -> Iterator[str]` (primary with fallbacks, plain text).
- Job `brief-warm` every 15 min (+60 s jitter), desktop + scheduler, local user.
- `app/routers/brief.py`: `GET /brief`, `GET /brief/summary` (StreamingResponse; the blocking iterator runs in a
  thread via `iterate_in_threadpool`).
- Desktop `features/brief/`: Brief panel (section cards, summary area that streams, pending sections re-polled every
  3 s); `firstOfDay.ts` (`localStorage` date, a UI convenience) decides the shell's first panel.

## Performance
Warm cache: the card is a dict lookup. Cold: bounded by `CARD_BUDGET_S` (2 s) + the request, under the 3 s budget
(FINAL_PLAN §11), measured in a test with a slow fake source. The summary never blocks the card.

## Security and privacy
The summary prompt is built only from the card: event titles, redacted mail senders / subjects, counts, health
finding titles, watch labels. Message text is untrusted data (rule in the prompt). Login codes never: the mail
section comes from the redacted digest. Desktop only; every source acts for `user.id`.

## Tests
card: all ok + cached; slow source → pending within the budget, then present next call; SourceUnavailable /
exception → status; refresh fills the cache; summary: streams, cached second time, prompt has no code and the
untrusted rule; adapters: shapes, not connected; `stream_text` (fake model); API: card, summary SSE frames + error
frame, auth 401, server mode 404; desktop: sections render, summary streams, pending re-poll, first-of-day rule.

## Acceptance criteria
- [x] The Brief card shows meetings, mail, usage, health and pending Watches, from cache, in < 3 s.
- [x] A written summary streams in after the card and is cached.
- [x] Home shows Today's Brief and opens the full Brief panel on demand (SPEC-P1.10c).

## Results
- Backend: `tests/test_morning_brief.py` 14 tests (cache, budget with a slow source, failing sources retried, refresh,
  per-user cards, summary stream + cache + no codes in the prompt, adapters, `stream_text`, API card < 3 s, SSE frames,
  plain error frame, auth / server mode / no background jobs).
- Desktop: Brief panel 3 tests. api-client 16.
- Found while building: the health adapter returned its own `status` key, which overwrote the section's `ok` (the
  card showed health as unknown). Renamed to `level`.
- Not yet seen with a real Google account (owner: connect Google, open the app the next morning).
