# SPEC-P2.5: Health extension

**Step:** P2.5 · **Status:** done · **FINAL_PLAN:** §6.2, §7 phase 2 · **Architecture:** SPEC-P1.8, SPEC-P2.4, D-46

## Goal
Turn the core's collector samples (`collectors.db`, SPEC-P1.8) and a few OS facts into a laptop health report:
status, live metrics, top CPU processes and findings with evidence and a fix. The agent reads it through the
`health` built-in extension; the desktop shows it in a Health panel.

## Non-goals
Pending OS updates (Windows Update COM search takes 10-60 s and may need network; later), app usage / screen time
(phase 6), notifications for findings (Morning Brief, phase 6), macOS/Linux facts (Unsupported → no finding).

## Rules (FINAL_PLAN §6.2)
| Rule | Fires when | Severity |
|---|---|---|
| `disk_full` | latest sample: a drive ≥ 90 % (≥ 95 % critical) | warning / critical |
| `ram_high` | average RAM ≥ 90 % over the last 15 min, with ≥ 10 samples (not a spike) | warning |
| `cpu_hog` | the same process (pid + name) ≥ 25 % of the machine in every scan of a run ≥ 5 min, up to now | warning |
| `startup_apps` | more than 8 enabled startup apps | info |
| `battery_worn` | full-charge / design capacity < 80 % | warning |

Status = `unknown` without samples, else the worst severity (`info` counts as `ok`).

## Design
- `app/health/` (self-contained, D-33, stdlib only): `rules.py` (pure rule functions over structural `Protocol`
  inputs), `report.py` (`HealthInputs` → `build_report()` dict). Published standalone after v1.0.
- `app/core/health_sources.py`: `HealthSources(store, platform).report()` reads the last 30 min from
  `CollectorStore` and caches the OS facts for 10 min (powercfg takes seconds). It must not import
  `app.core.config` (it runs inside the extension process, D-46); a test enforces it for both built-ins.
- Windows platform: `startup_apps()` = Run values (HKCU, HKLM, HKLM WOW6432Node for 32-bit apps, whose switch is `StartupApproved\Run32`) + Startup folders (user, common), minus those
  disabled in `Explorer\StartupApproved` (odd first byte); `battery_health()` = `powercfg /batteryreport /xml`
  summed over batteries (`Unsupported` without a battery or on error, 30 s timeout, no console window).
- `GET /api/v1/health/report` (desktop only, 404 in server mode; auth required): `app.state.health`
  (`HealthSources` over the scheduler's store), or a `status: unknown` body with a `reason` when collection is off.
- Extension `extensions/health`: core runtime, tool `health_report()` (read-only, same JSON as the API). The context
  gains `collectors_db`.
- Desktop: `features/health/` (status line with icon + text, meters for CPU, memory, each drive and the battery,
  findings with fix, top processes), refreshed every 30 s while open; `api-client` `system.healthReport()`.

## Tests
Rules at and around each threshold (spike vs sustained RAM, broken CPU runs, another pid), report status/order,
glue over a real `collectors.db` with TTL caching and Unsupported facts, API (desktop-only, 401, collection off,
report), battery XML parsing (namespaced, several batteries, history entries ignored, no battery), StartupApproved
flags, startup apps on this machine (Windows), extension context errors, no config import in core-runtime servers,
real stdio round-trip of the shipped `health` extension; desktop panel (report, unknown state).

## Acceptance criteria
- [x] Rules for disk/RAM > 90 %, CPU hog > 5 min, startup apps, battery < 80 % with evidence and fix.
- [x] Windows `startup_apps()` and `battery_health()` implemented (others stay Unsupported).
- [x] The agent gets the report through the `health` built-in (read-only, no approval pause).
- [x] Desktop Health panel.

## Local results (2026-12-06)
On this laptop: 1 enabled startup app, battery health 100 % (design 56,826 = full charge 56,826 mWh), both calls
≈ 1.2 s cold. Backend: health tests + platform tests 27 passed; desktop panel 2 tests.
