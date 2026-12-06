# SPEC-P2.6: Extensions page

**Step:** P2.6 · **Status:** done · **FINAL_PLAN:** §5 · **Architecture:** SPEC-P2.2, SPEC-P2.3, D-45, D-46

## Goal
One place where the user sees every installed extension and controls it: what it is (name, version, publisher,
built-in or not), whether it runs (state, last error, recent crashes), what it offers (tools) and what it did (call
counts from the gateway's usage ledger). The user can turn an extension off or on (remembered across restarts),
restart one that failed, and read its recent log lines. Extensions that could not be loaded are listed with the reason.

## Non-goals
- Installing, updating or removing extensions (P3.3/P3.4); permissions review (P3.1); signatures (P3.2).
- Model cost per extension (D-45: extensions cannot use the model yet; calls and busy time are shown instead).
- Persisting call counts: the ledger is in memory for the life of the core (SPEC-P2.3).

## Backend
- `settings_store`: new app setting `disabled_extensions` (list of extension ids, validated with the manifest id
  rule, at most 200, duplicates removed). Not shown in the Settings page form; written by the extensions router.
- `ExtensionHost(discovery, supervisor, disabled=())`:
  - `start()` starts only enabled extensions; `running()` lists only enabled running ones.
  - `overview() -> list[ExtensionView]`: one entry per discovered extension in discovery order: manifest facts,
    `enabled`, state (`stopped` when never started), tool names, last error, recent crashes, missing secrets and the
    ledger's `ExtensionUsage`. `problems()` returns discovery problems (id, folder name, reason).
  - `async set_enabled(id, enabled)`: off = remembered + stopped now if it was started; on = forgotten + started now
    if the host has already started extensions (otherwise on first use, as before). Unknown id → `UnknownExtension`.
  - `async restart(id)`: stop + start with a clean crash history; a disabled extension → `ExtensionDisabled`.
  - `logs(id) -> tuple[str, ...]`: the rolling stderr tail (P2.2), never stored.
- `open_extension_host(..., disabled=())`; `main._extensions()` passes the saved list (read from `config.toml`).
- `app/routers/extensions.py` (desktop only, `get_current_user`):
  - `GET /api/v1/extensions` → `{available, reason, extensions: [...], problems: [...]}`; `available: false` with a
    reason when extensions are off (`EXTENSIONS_ENABLED=false`).
  - `PUT /api/v1/extensions/{id}/enabled` `{"enabled": bool}` → the extension's view; saves `disabled_extensions`
    first, then stops/starts. 404 unknown id, 409 when extensions are off.
  - `POST /api/v1/extensions/{id}/restart` → view; 404 unknown, 409 disabled or extensions off.
  - `GET /api/v1/extensions/{id}/logs` → `{lines: [...]}`; 404 unknown.

## Desktop
`features/extensions/`: `queries.ts` (TanStack Query, refetch every 10 s while visible; mutations invalidate the
list), `ExtensionsPanel.tsx` (one card per extension: name, version, publisher, Built-in badge, state, tools, calls /
errors / busy time / last call, last error; switch on/off; Restart when failed or crashed; "Show log" disclosure that
loads the tail on demand), problems list, unavailable state. Registered in `panels.ts` after Health.
`api-client`: `ExtensionView`, `ExtensionsOverview` types and `extensions.{list, setEnabled, restart, logs}`.

## Security and privacy
Desktop mode only (404 on servers) and behind the local token. Log lines are the extension's own stderr on the
user's own machine; they are fetched only on request and never written to disk by the core. Disabling stops the
process, so its tools disappear from the agent at once (the agent lists only running tools).

## Tests
Settings validation of `disabled_extensions`; host: disabled extensions never start, `set_enabled` stops/starts,
restart refuses disabled, overview merges status + ledger + never-started; router: list, unavailable, toggle persists
to `config.toml` and calls the host, unknown id 404, restart 409 when disabled, logs, server mode 404; desktop panel:
renders cards and problems, toggle and restart call the API, log disclosure.

## Acceptance criteria
- [x] The page lists every extension with state, tools, call counts and errors, plus load problems.
- [x] Turning an extension off stops it and survives a restart of the app; turning it on starts it again.
- [x] A failed extension can be restarted from the page, and its recent log lines can be read there.

## Results
- 16 backend tests (`tests/test_extensions_page.py`), 5 panel tests (`ExtensionsPanel.test.tsx`).
- Real built-ins on this laptop, `health` saved as off: first use starts only `ai-usage` (2.8 s); turning `health` on
  starts it with `health_report`; turning `ai-usage` off stops it and removes its tools from `running()`; restart
  works; no load problems.
