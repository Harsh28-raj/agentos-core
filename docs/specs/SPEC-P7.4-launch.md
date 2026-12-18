# SPEC-P7.4: Launch: rename, docs, eval numbers, demo

**Step:** P7.4a (prep) and P7.4b (rename) · **Status:** P7.4a done; P7.4b: renamed to Orbavel (D-56); the
final eval run and the demo video are open · **FINAL_PLAN:** §7 phase 7 (docs, launch kit, demo video, eval numbers in README) ·
**Decision:** D-31 (one name constant), D-20 (launch kit)

## Goal
The repository is ready for a public v1.0: the README says what the desktop app does and how to install it, and the
rename to the final product name is a mechanical, checkable change rather than a hunt through the repo.

## Non-goals
Choosing the name or logo (owner); recording the demo video (owner); running the evals (P0.2 / P0.7); renaming
stored identifiers (D-31: thread-key prefix, `ai_usage.source`, the desktop user's email, browser keys).

## P7.4a: prep (this commit)
- `backend/scripts/brand_places.py`: the rename inventory outside `backend/app` (which `tests/test_brand.py`
  guards). Every tracked file that contains `brand.NAME` must match one `Place(pattern, category, note)`;
  categories: `brand` (set the new name), `build` (sidecar / image / binary names, renamed together), `stored`
  (keep), `repo` (only if the GitHub repository is renamed), `prose`. Docs, Markdown, tests, migrations and the
  lock file are skipped. `python scripts/brand_places.py` prints the checklist and exits 1 on an unlisted file.
- `tests/test_brand_places.py`: the real repo has no unlisted file; an unlisted file is reported; skipped paths,
  binaries and missing files are ignored.
- Desktop shell: `brand::DISPLAY_NAME` for the tray's "Show …" item and the window error messages (they were the
  only literal names left in the shell).
- README rewritten for v1.0: desktop first (features, install, how it is built, evals, build from source), server
  mode second. The agent eval table sits between `<!-- eval-numbers -->` markers for P0.2 / P0.7.
- CONTRIBUTING: desktop / pnpm setup and checks.

## P7.4b: rename and launch
Names: display **Orbavel**; CLI, package, folder and keychain service `orbavel`; sidecar `orbaveld`; env prefix
`ORBAVEL`; identifier `dev.orbavel.desktop`. The GitHub repository and the extension publisher (`agentos`,
`brand.FIRST_PARTY_PUBLISHER`) keep their names. Logo sources: `assets/brand/` (the app icons are made from
`orbavel-icon.png` with `pnpm --filter desktop tauri icon`; keep only the files `tauri.conf.json` lists).

1. Owner picks the name (display name, lower-case CLI / folder name, env prefix) and the logo. Done (D-56).
2. Run `python scripts/brand_places.py`; change every `brand` and `build` place, then `backend/app/core/brand.py`
   (add the old prefix to `LEGACY_ENV_PREFIXES`); keep `stored` ones. Rebuild the sidecar and the installer.
3. Existing installs keep their data: see "Existing data" below.
4. Search and replace the display name in docs, except the decision log and the Done log (history).
5. Final eval numbers between the README markers (P0.2 rerun, P0.7); the demo video link in the README.
6. `python scripts/brand_places.py --name agentos` then lists only `stored` and `repo` places (`LEGACY_PLACES`).

## Existing data
An install from before the rename has `~/.agentos`, keychain entries under the service `agentos`, WebView folders
`dev.agentos.desktop` and perhaps `AGENTOS_*` variables. Nothing of it may be lost, merged or silently replaced by an
empty start. The old names are the `LEGACY_*` constants in `brand.py`.

**Data folder** (`app/platform/data_home.py`). "Holds data" = has `data/` or `config.toml`. `home_dir()` decides from the
disk alone, so the daemon, the CLI and `doctor` agree: the new folder if it holds data, else the old one if it holds
data, else the new one. Desktop mode tries the move once per start, before any file is opened:

| On disk | What happens |
|---|---|
| only the old folder | renamed to `~/.orbavel` as a whole (one same-volume rename: complete or not at all; nothing is copied or deleted) |
| the rename fails (a process holds a file, no permission) | the old folder stays in use, a warning is logged, the next start tries again |
| both hold data | the new one is used, the old one is left as it is, a warning is logged |
| the old one holds data, the new one exists without data | the old one stays in use, a warning is logged |
| a path setting points into the old folder (`DATABASE_URL`, `UPLOAD_DIR`, `EMBEDDING_CACHE_DIR` in the environment, any value in `config.toml`) | not moved, the old one stays in use, a warning is logged |
| `config.toml` can't be read | not moved; the start then reports the broken file as before |

There is no setting for the data folder itself; the three path settings above keep winning over the defaults.
`doctor` ("data folder name") warns about an unmoved or a second folder, because few people see the log.

**Database file.** The name comes from the product name, so a new install gets `orbavel.db`. A moved one keeps
`agentos.db` (`data_home.database_file`): `-wal`, `-shm` and `agentos.checkpoints.db` are found by that name, and
renaming them one by one could stop half-way and lose the newest writes.

**Keychain.** Read: the new service, then the old one; a value found there is copied to the new service (the old entry
stays). An error while reading the old one is an error, not "nothing stored": otherwise a new encryption key would be
generated over the real one. Write: the new service. Delete: the old one first, then the new one, so a deleted secret
can't come back.

**Environment.** `AGENTOS_*` is read when `ORBAVEL_*` is not set (backend and shell). The shell passes `ORBAVEL_MODE` to
the backend; a test compares the names on both sides.

**Desktop shell.** The new identifier means new WebView storage: small browser settings (the orb on/off choice) start at
their defaults. Windows sees a new product, so the old app stays installed next to it: see DESKTOP.md "Coming from
AgentOS".

**`wipe`** deletes both names: every data folder, keychain service, WebView folder and code sandbox profile. If one
folder is in use, the ones already moved aside go back and nothing is deleted.

Limit: only Windows refuses to rename a folder with open files. Before a macOS or Linux release the move needs its own
check that no older version is running.

## Tests
`tests/test_brand_places.py`, `tests/test_brand.py`, `tests/test_data_home.py` (every row above, a WAL database, a real
desktop start), keychain cases in `tests/test_platform.py`, old names in `tests/test_wipe.py` and `tests/test_doctor.py`; `cargo clippy` / `cargo test` for the shell.

## Acceptance criteria
- [x] Every file outside `backend/app` that holds the name is listed with what a rename does with it; a new one
  fails a test.
- [x] The shell's user-facing strings read `DISPLAY_NAME`.
- [x] README and CONTRIBUTING describe the v1.0 desktop app.
- [x] Renamed (P7.4b, D-56).
- [x] Data and secrets of an install from before the rename are kept, and `wipe` removes them.
- [ ] Sidecar and installer rebuilt and checked by hand with the new name.
- [ ] Final eval numbers and demo in the README (P7.4b).
