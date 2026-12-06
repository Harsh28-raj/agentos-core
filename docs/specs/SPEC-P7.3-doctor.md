# SPEC-P7.3: `doctor` diagnostics

**Step:** P7.3 · **Status:** done · **FINAL_PLAN:** §4 "Also ships", §9 (OpenJarvis `doctor`: design reference)

## Goal
`agentos doctor` answers "why doesn't it work?" in one command, without the daemon or the app running: each check
prints ok / warn / fail with a one-line fix. The output is safe to paste into a bug report: no secret values, no window
titles, no file contents, and the home folder is shown as `~`.

## Non-goals
- Fixing things automatically (doctor only reports; the fix line says what to run).
- Probing remote services (a remote Ollama or provider API): no requests leave the machine.
- A doctor page in the desktop app (later; the JSON output is the contract it would use).

## Design
- `app/doctor.py` (design from OpenJarvis `cli/doctor_cmd.py`: one result per check, checks in parallel, table or
  JSON; no code copied):
  - `CheckResult(name, status: ok|warn|fail, message, fix=None)`.
  - `DoctorEnv` (frozen): `platform`, `config_file`, `data_dir`, `database_url`, `ollama_base_url`, `extension_roots`,
    `http_ok(url, timeout) -> bool`, `disk_free(path) -> int`. Built by `default_env()` from the platform, the
    environment and `config.toml` defaults (`desktop.toml_defaults`): it never imports `app.core.config`, so doctor
    still runs when the daemon could not start (e.g. no keychain).
  - Checks (each `Callable[[DoctorEnv], CheckResult]`, listed in `CHECKS`):
    1. `python`: 3.11–3.13 (fail otherwise).
    2. `data folder`: exists and writable (a temp file is created and removed); free space < 500 MB fail, < 2 GB warn.
    3. `config`: missing → ok (defaults); TOML error → fail with the line; an invalid app setting → warn naming the key.
    4. `keychain`: readable (fail: desktop mode can't start without it).
    5. `AI keys`: which providers have a key (environment or keychain), names only; no Groq key → warn (chat off).
    6. `databases`: `agentos.db` (when SQLite), `collectors.db`, `search.db`, `content.db`: missing → "not created
       yet"; opened read-only, schema read; unreadable / not a database → fail.
    7. `migrations`: `alembic_version` of `agentos.db` vs the head: behind → warn (applied at next start); unknown
       revision → fail (database from a newer version).
    8. `Ollama`: loopback only, `GET /api/tags` (2 s): down → warn (content search keyword-only).
    9. `extensions`: discovery over the roots: load problems → warn listing `id: reason`.
    10. `OS features`: foreground window, idle time, startup apps: unsupported ones → warn (those panels are empty).
  - `run_checks(checks, env, timeout_s=15) -> list[CheckResult]`: parallel threads, order kept; an exception or a
    timeout becomes a fail result for that check only.
  - `render_text(results)` (`[ok]` / `[warn]` / `[FAIL]`, ASCII only for any console) and `as_json(results)`
    `{ok, checks: [{name, status, message, fix}]}`; `exit_code(results)` 1 if any fail.
- CLI: `agentos doctor [--json]`.

## Privacy
Paths under the home folder print as `~/...`. Key checks report set / not set only. The foreground-window check only
looks at whether the call is supported; the title is never read into the output.

## Tests
Each check: ok / warn / fail paths with a fake platform and tmp dirs (python version injected; disk free injected;
damaged TOML; invalid setting; keychain Unsupported; no keys / env key; corrupt and valid SQLite files; alembic behind /
unknown / head; Ollama up / down / remote not probed; extension problems; unsupported OS features). Runner: order,
exception → fail, timeout → fail. Render: home → `~`, JSON shape, exit code. CLI: `doctor --json` runs end to end on
a temp home.

## Acceptance criteria
- [x] `agentos doctor` reports every check with a fix line and exits 1 only on a failure.
- [x] It runs without the daemon and when desktop setup fails, and its output holds no secrets.

## Results
- 27 tests (`tests/test_doctor.py`), all ten checks with ok / warn / fail paths; whole run < 2 s.
- On the owner's machine (desktop mode, from the checkout): 9 ok, 1 warn (Ollama not installed), exit 0, home folder
  shown as `~`, no key values or titles in the output.
- The frozen sidecar takes the same command (`agentosd doctor`, `packaging/agentosd.py` calls `app.cli.main`); not run
  from an installed build yet.
