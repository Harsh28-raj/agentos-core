# SPEC-P6.4: App Usage (screen time)

**Step:** P6.4 · **Status:** done · **FINAL_PLAN:** §6.2 "App usage", §3 rule 7 · **Architecture:** SPEC-P1.8, P2.5

## Goal
Answer "where did my time go?": screen time today and this week, the apps used most, and time per day, from a
foreground-window collector that runs in the core scheduler every 5 s. Window titles are never stored, only a keyed
hash (FINAL_PLAN: "title hashed by default"). The `app-usage` built-in gives the agent the same summary; a desktop
"Screen time" panel shows it.

## Non-goals
- Battery drain per app and data usage per app (need ETW / per-process network counters): later.
- ActivityWatch as a data source; showing titles (opt-in titles would be a later setting).
- macOS / Linux foreground detection (P7: `Unsupported` until then; the collector then stores nothing).

## Design
- Platform (`app/platform`): `foreground_window() -> ForegroundWindow(app, title) | None | Unsupported` (replaces the
  `foreground_app` stub) and `idle_seconds() -> float | Unsupported`. Windows: `GetForegroundWindow`,
  `GetWindowTextW`, `GetWindowThreadProcessId` + `psutil` for the process name, `GetLastInputInfo`.
- Collectors package (self-contained, D-33), `app/collectors/app_usage.py`:
  - table `app_usage(id, ts, end_ts, app, title_hash)` in `collectors.db` (`ts` = start, so the 30-day retention
    covers it); `AppInterval(start, end, app, title_hash)`.
  - `AppUsageCollector(sample, idle, key, clock)`: every 5 s; idle ≥ 5 min or no window → closes the open
    interval; the same app + title within 2 intervals extends it; otherwise the open one is closed and a new one starts.
    An interval is also closed after 5 min so reports stay current. Closed intervals go to a `BatchWriter`; `aclose`
    (shutdown) closes and writes the open one. Title hash: HMAC-SHA256 with a per-install key, first 16 hex chars.
  - `summarize(intervals, start, end, tz) -> dict`: `{period_start, period_end, screen_time_s, apps: [{app, seconds,
    share, sessions}], days: [{date, seconds}]}` (intervals clipped to the period; days in the user's timezone; a session = switching to the app from
    another one or coming back after a gap, not each stored interval, which is cut every 5 min and on title changes).
- Host: `app/core/app_usage_sources.py` `AppUsageSources(store, tz, now).summary(period: day|week)`; the key lives in
  `<data>/app-usage.key` (32 random bytes, created once, user-only). `scheduler/lifespan.py` passes the platform's
  sampler to `CollectorsRuntime`, which registers job `app.usage` (5 s, no jitter).
- API `GET /api/v1/app-usage/summary?period=day|week` (desktop only) → summary, or `available: false` + reason when
  background collection is off. Extension `extensions/app-usage` (core runtime, read-only `app_usage_summary(period)`,
  reads `collectors.db` + `timezone` from the context). Desktop `features/app-usage/` "Screen time" panel.

## Privacy
Only the process name (e.g. `chrome.exe`), times and a keyed title hash are stored, locally, 30 days. No titles,
URLs or content. Idle time is not counted. Desktop only; nothing on servers.

## Tests
Collector: extend, switch, idle closes, gap closes, 5-min split, title hashing keyed and stable, aclose writes the
open interval, Unsupported stores nothing; store round trip + retention; summarize: clipping, shares, sessions (switches, not stored intervals), days
across midnight in a timezone; sources; API (desktop only, unavailable, day/week); extension over stdio; Windows
helpers on Windows (foreground window has an app name, idle seconds ≥ 0); no config import; panel.

## Acceptance criteria
- [x] Foreground app time is recorded every 5 s without titles, idle time excluded.
- [x] Screen time today/this week with top apps and per-day totals via API, extension and panel.

## Results
- 17 backend tests (`tests/test_app_usage.py`), Windows helper tests in `tests/test_platform.py`, 1 panel test; the
  health guard covers `app_usage_ext` (no config import).
- The 5-s job reads two Win32 calls and one psutil lookup; closed intervals are batched (`BatchWriter`), so the
  database sees one write per batch, not one per tick.
- Not checked by hand in the installed app yet: rebuild the sidecar, use a few apps, open Screen time.
