# SPEC-P1.6: Settings + first-run wizard (desktop)

**Step:** P1.6 (a: backend API, b: desktop UI) · **Status:** done · **FINAL_PLAN:** §4 "First-run wizard" · **Decisions:** D-1, D-5, D-26 · **Arch:** SPEC-000

## Goal
A desktop user sets up and changes the app from the UI: paste one AI key (stored in the OS keychain), pick the
model, timezone, budgets and search folders, and finish a first-run wizard. No terminal, no config file editing.

## Non-goals
Provider choice beyond the keys that exist today (provider wiring is P0.5; the wizard lists Groq, OpenAI, Anthropic,
Tavily and says which one chat uses now). Gmail connect (P5.1). Telemetry (none exists: nothing to switch on).

## User flows
1. **First run:** backend ready, `first_run_complete = false` → wizard: (1) paste a Groq key (or skip: usage, health and
   search work without one) → (2) optional search folders → (3) done → `first_run_complete = true`; if a key was set the
   backend restarts (shell `restart_backend`) and chat becomes available.
2. **Change a setting:** Settings panel → edit → Save → `PATCH` → saved; if `restart_required` the UI offers
   "Restart now" (backend restart, ~5 s).
3. **Replace / remove a key:** Settings → Keys → Set (value typed into a password field, never shown back) or Remove.
4. **Failure paths:** invalid value → 422 with the field message shown next to the field; no keychain → 503
   "keychain unavailable"; server mode → 404 (the API does not exist there).

## CRUD matrix
| Entity | Create | Read | Update | Delete | Scope |
|---|---|---|---|---|---|
| Setting (`config.toml`) | — (fixed registry) | `GET /settings` | `PATCH /settings` | `PATCH` with `null` → back to default | the one local user, desktop mode only |
| Provider key (keychain) | `PUT /settings/keys/{provider}` | status only (`set` / `not_set` / `unavailable`) | `PUT` again | `DELETE /settings/keys/{provider}` | same |

## Contract (all under `/api/v1`, `Depends(get_current_user)`, desktop mode only else 404)
- `GET /settings` → `SettingsView {values: {<key>: value} (set in config.toml), effective: {<key>: value} (in use now),
  keys: {<provider>: status}, first_run_complete: bool, data_dir: str, config_file: str}` (snake_case like the rest
  of the API)
- `PATCH /settings` body `{values: {<key>: value | null}}` (unknown keys → 422) → `SettingsView` + `restart_required`
- `PUT /settings/keys/{provider}` body `{value}` (1–512 chars, trimmed) → `{provider, status, restart_required: true}`;
  unknown provider → 404. The value is never logged or returned.
- `DELETE /settings/keys/{provider}` → same shape.
- `POST /settings/first-run` → marks the wizard done → `SettingsView`.

Registry (`app/core/settings_store.py`, one entry per setting; adding one = one line):

| key | env | type | restart |
|---|---|---|---|
| `groq_model` | `GROQ_MODEL` | str (1–200) | yes |
| `default_timezone` | `DEFAULT_TIMEZONE` | IANA zone | yes |
| `usage_budget_weekly_usd` / `usage_budget_monthly_usd` | `USAGE_BUDGET_*` | float ≥ 0 | yes |
| `scheduler_enabled` | `SCHEDULER_ENABLED` | bool | yes |
| `search_folders` | — (`[app]` table) | list of existing absolute folders (≤ 50) | no |
| `first_run_complete` | — (`[app]` table) | bool (set by `POST /settings/first-run`) | no |

## Data
`~/.<name>/config.toml`: env-mapped settings as flat keys (read at startup by `desktop.apply`, environment still
wins), app settings under `[app]` (ignored by `apply`). Written atomically (temp file + `os.replace`), unknown keys
kept, comments not kept. Keys: OS keychain entries from `desktop.PROVIDERS`.

## Design
- `settings_store.py`: `Setting` dataclass registry, `read(path)`, `update(path, changes) → restart_required`,
  `toml_dumps()` (flat scalars, string lists, one table), key status/set/delete through an injected `Platform`.
- `routers/settings.py`: thin; platform injected via a dependency (`get_platform`) so tests use a fake keychain.
- Desktop UI (b): `features/settings/` (panel + `useSettings` query + mutations), `features/onboarding/`
  (wizard), `api-client` gets a `settings` service.

## Security
Desktop mode only; identity from `get_current_user`; secrets only in the keychain, never echoed, logged or written to
`config.toml` (the store refuses secret-looking keys, like `toml_defaults`). Search folders must exist and be absolute.

## Tests
Store: read defaults, round-trip types, `[app]` table kept apart, unknown keys preserved, atomic write, validation
errors, `null` resets, restart flag. Router: 404 in server mode, 401 without token, GET/PATCH/PUT/DELETE/first-run,
422s, key never in any response, unavailable keychain → 503. UI (b): wizard flow, settings save, restart prompt.

## Acceptance criteria
- [x] a: all store + router tests green (24 new; full suite 433 passed); `toml_defaults` ignores `[app]` silently.
- [x] b: settings panel + wizard + gate (tests: 7 new UI tests with a fake client; API covered by the backend tests).
