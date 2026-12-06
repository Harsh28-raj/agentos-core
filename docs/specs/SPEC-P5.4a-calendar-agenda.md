# SPEC-P5.4a: Calendar agenda (today / tomorrow, free slots) in the core + desktop panel

**Step:** P5.4a (P5.4 split: the `calendar` extension over a permission-checked core API is P5.4b) · **Status:** done · **FINAL_PLAN:** §2 "Calendar: Today / tomorrow events, free slots", §6.4 · **Needs:** P5.1b

## Goal
"What's on today / tomorrow, and when am I free?" from the user's primary Google Calendar: a core service, an API
and a desktop Calendar panel. Read-only.

## Non-goals
- The `calendar` extension and the extension → core channel with `require(ext, "calendar")` (P5.4b; Mail needs the
  same channel).
- Creating or changing events (the chat agent's `create_calendar_event` already does that with approval).
- Calendars other than `primary`; working hours as a setting (fixed 09:00-18:00 for now).

## Design
- `app/core/calendar_agenda.py` (no FastAPI, no config import; inputs injected):
  - `AgendaEvent(title, start, end, all_day, location)`; `parse_events(items, tz)` from Google `events.list` items:
    skips `cancelled`, events the user declined (`attendees[].self` + `responseStatus == declined`); all-day events
    (`start.date`) span local midnight to midnight; missing title → "(no title)".
  - `free_slots(events, start, end, min_minutes=30)`: gaps of at least `min_minutes` inside `[start, end)` not covered
    by busy events (`transparency == transparent` and all-day events are not busy; overlaps merged).
  - `CalendarAgenda(fetch, tz, clock).agenda(user_id, day: "today" | "tomorrow") -> dict`:
    `{day, date, timezone, events: [{title, start, end, all_day, location}], free: [{start, end, minutes}]}`; free slots
    within 09:00-18:00 local; for today the window starts at "now" (rounded up to 5 min).
  - `google_fetch(user_id, start, end)`: `calendar_service(user_id).events().list(calendarId="primary", timeMin,
    timeMax, singleEvents=True, orderBy="startTime", maxResults=100)` → items.
- `app/routers/calendar.py`: `GET /api/v1/calendar/agenda?day=today|tomorrow` (auth; user from
  `get_current_user`, both modes since `token_store()` is per mode) → agenda + `connected: true`; not connected →
  `{connected: false, events: [], free: []}`; a Google error → 502 "Calendar is not reachable right now" (details only
  in the log).
- api-client `calendar.agenda(day)`; desktop `features/calendar/` "Calendar" panel: Today / Tomorrow switch, events
  (time range or "All day", title, location), free slots; "Connect Google in Settings" when not connected.

## Security / privacy
User scoped through `get_current_user`; nothing stored; event titles are shown only to the signed-in user; error
details are not returned.

## Tests
parse: timed, all-day, cancelled, declined, missing title; free_slots: gaps, overlaps merged, transparent and all-day
ignored, min length, window clipping; agenda: today starts now (rounded), tomorrow full window, timezone dates; API:
connected, not connected, Google error → 502, `day` validated; api-client URL; panel: events + free, not connected,
Today/Tomorrow switch.

## Acceptance criteria
- [x] Today / tomorrow events and free slots from the primary calendar via API and panel (fake Google data in tests;
  not yet tried against a real calendar: needs the P5.1b owner action).
- [x] Not connected and Google errors are shown plainly, with no details leaked.

## Results
- 14 backend tests (`tests/test_calendar_agenda.py`), 1 api-client test, 3 panel tests (`CalendarPanel.test.tsx`).
- Free slots use fixed working hours 09:00-18:00; a setting can come later if wanted.
