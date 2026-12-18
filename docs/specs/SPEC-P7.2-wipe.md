# SPEC-P7.2: `wipe` (delete all local data and keychain entries)

**Step:** P7.2 · **Status:** done · **FINAL_PLAN:** §4 "Also ships: … `wipe` (deletes all local data + keychain
entries)" · **Architecture:** SPEC-P1.9 (uninstall keeps `~\.orbavel`), P3.1 (extension secrets)

## Goal
One command removes everything Orbavel stored on this machine: `~/.orbavel` (databases, config, uploads, logs, user
extensions, the app-usage key), the shell's WebView data, and every keychain entry it wrote. It refuses while the app
is running, so a wipe is never half done, and it asks before deleting.

## Non-goals
- The uninstaller's "also delete my data" option calling `wipe`: **P7.2b** (an NSIS `installerHooks` file; it needs an
  installer build and a by-hand uninstall, so it is checked separately with the owner). Done:
  [SPEC-P7.2b](SPEC-P7.2b-uninstall-wipe.md), which also deletes the code sandbox profile.
- Data outside the app's folders (Claude Code logs it reads, files the user indexed): never touched.
- Keychain entries of extensions that are no longer installed (the keychain can't be listed portably); see Results.

## Design
- Since the rename (SPEC-P7.4) the plan also covers the old product name: `homes` instead of `home`.
- `app/core/brand.py`: `APP_IDENTIFIER = "dev.orbavel.desktop"` (the Tauri `identifier`; a test keeps them equal).
- `Platform.shell_data_dirs() -> list[Path]`: base `[]`; Windows `%LOCALAPPDATA%\<id>` and `%APPDATA%\<id>`.
- `app/wipe.py`:
  - `WipePlan(home: Path, shell_dirs: tuple[Path, ...], secrets: tuple[str, ...])`; `plan(platform, extensions)`:
    the core entries (`desktop.KEYCHAIN_SECRETS` values, `GENERATED_SECRETS` values, `LOCAL_TOKEN_SECRET`) + every
    declared secret of the discovered extensions (`permissions.secret_key`), computed **before** anything is deleted
    (user extensions live inside `~/.orbavel`). Only existing folders are listed.
  - `execute(plan, platform) -> WipeReport(removed, failed)`:
    1. Rename `~/.orbavel` to a sibling `.orbavel.wipe-<random>`; on `OSError` (Windows: a file is open because the
       app is running) stop with `AppRunning` and change nothing.
    2. Delete each keychain entry (missing = fine; a keychain error is recorded, the rest go on).
    3. Remove the renamed folder and each shell folder (`shutil.rmtree`, errors recorded per path).
  - Only paths from the plan are removed; `plan` refuses a home folder that isn't named `brand.HOME_DIRNAME`.
- CLI `orbavel wipe [--yes] [--dry-run]`: prints the plan (paths with home as `~`, the number of keychain entries);
  `--dry-run` stops there; without `--yes` it asks for the word `wipe` (no terminal → refuse, exit 2); app running →
  exit 1 with "Quit Orbavel first (tray → Quit)"; any recorded failure → exit 1 and the list.

## Security
Secret values are never read or printed, only names counted. Nothing outside the plan's paths is deleted. The rename
first makes the operation all-or-nothing for the data folder on Windows.

## Tests
Plan: core names + extension secret names, missing folders left out, wrong home name refused. Execute: everything
removed, secrets deleted via the platform, keychain error recorded and the rest continue, rename failure → `AppRunning`
and nothing touched, a shell folder that can't be removed is recorded. CLI: `--dry-run` deletes nothing, no `--yes`
and a wrong answer deletes nothing, `--yes` wipes. Identifier equals `tauri.conf.json`.

## Acceptance criteria
- [x] `orbavel wipe` removes `~/.orbavel`, the shell data and all keychain entries the app wrote, after confirmation.
- [x] It refuses while the app is running and never deletes outside its plan.

## Results
- 13 tests (`tests/test_wipe.py`): plan, all-or-nothing execution, keychain failures recorded, CLI confirmation,
  identifier = `tauri.conf.json`.
- `agentos wipe --dry-run` on the owner's machine: `~\.agentos`, `~\AppData\Local\dev.agentos.desktop`, 7 keychain
  entries (4 provider keys, 2 generated secrets, the local token; the built-ins declare no secrets). A real wipe was
  not run on the owner's machine.
- Known gap: secrets of an extension that was removed before the wipe are not found (the keychain can't be listed
  portably); P3.3 uninstall should delete an extension's secrets when it removes the extension.
