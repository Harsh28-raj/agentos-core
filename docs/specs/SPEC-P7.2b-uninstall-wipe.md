# SPEC-P7.2b: uninstaller "delete my data" runs `agentosd wipe --yes`

**Step:** P7.2b · **Status:** done (by-hand uninstall check: owner) · **FINAL_PLAN:** §4 "Also ships: … `wipe`" · **Builds on:** SPEC-P7.2 (wipe),
SPEC-P1.9 (NSIS installer, uninstall keeps `~\.agentos`), SPEC-P3.4 (code sandbox profile)

## Goal
Uninstalling from Windows Settings or the Start Menu offers one choice: keep my data (default) or delete it. Deleting
removes exactly what `agentos wipe` removes (`~\.agentos`, the shell's WebView folders, every keychain entry the app
wrote) plus the code sandbox's AppContainer profile. An update never deletes anything.

## Non-goals
- A new uninstaller page: Tauri's NSIS template already has the checkbox "Delete the application data"
  (`$DeleteAppDataCheckboxState`, also set by `/DELETEAPPDATA` for silent uninstalls). We reuse it.
- macOS / Linux uninstall (no uninstaller there; `agentos wipe` is the documented way).

## Design
- `apps/desktop/src-tauri/windows/hooks.nsh`, wired with `bundle.windows.nsis.installerHooks` in `tauri.conf.json`:
  `NSIS_HOOK_PREUNINSTALL` (runs before the files are deleted, so the sidecar still exists):
  1. only when `$DeleteAppDataCheckboxState = 1` and `$UpdateMode <> 1`;
  2. `CheckIfAppIsRunning` first (the template's own macro: offers to close the app), because `wipe` refuses while a
     file in `~\.agentos` is open;
  3. if `$INSTDIR\agentosd\agentosd.exe` exists: `nsExec::ExecToLog '"…agentosd.exe" wipe --yes'` (no console window,
     output in the uninstaller's details list); a non-zero exit code is shown as a detail line and the uninstall
     continues (the user can still run `agentos wipe` later). Tauri's own step then also deletes the WebView folders,
     which is harmless when wipe already removed them.
- `Platform.remove_code_sandbox() -> bool | Unsupported` (base: `Unsupported`; Windows: `win_sandbox.delete_profile()`,
  `DeleteAppContainerProfile`; `True` = deleted, `False` = there was none). `wipe.execute` calls it last and reports
  "code sandbox profile" when one was deleted; `Unsupported` is skipped silently, an error (`OSError`) is recorded in
  `failed`. It runs after the data folder was moved aside, so a running app still stops the wipe before any change.

## Security
The hook runs the uninstaller's own copy of `agentosd` from `$INSTDIR` (the folder it is about to delete), never a
program from PATH. Data is deleted only on an explicit tick. The default Tauri install mode is per-user, so the wipe
runs as the user whose data it is. An elevated per-machine uninstall by a different admin account would wipe that
account's data, not the user's, so we keep the per-user mode.

## Tests
- `tests/test_wipe.py`: `execute` removes the sandbox profile and reports it; `Unsupported` adds nothing; an error is
  recorded. Windows only: `win_sandbox.delete_profile` deletes a profile it created and returns `False` the second time.
- Static check: `tauri.conf.json` points at `windows/hooks.nsh`, the file exists, defines `NSIS_HOOK_PREUNINSTALL`,
  checks both `$DeleteAppDataCheckboxState` and `$UpdateMode`, calls `CheckIfAppIsRunning`, runs
  `agentosd\agentosd.exe" wipe --yes` through `nsExec`.
- Build: makensis compiles the hook (it fails on a broken macro); the full `tauri build --bundles nsis` in the
  owner's by-hand check.
- By hand (owner, steps in STATUS): uninstall without the tick keeps everything; with the tick removes it all.

## Acceptance criteria
- [x] The hook compiles: makensis 3.13 (Tauri's copy), warnings as errors, against a stub of the template's
  variables and `CheckIfAppIsRunning`. The full installer build is part of the owner's by-hand check (this machine
  had 0.8 GB free RAM and no release `target/` in the worktree).
- [ ] (owner, by hand) Ticked: `~\.agentos`, the WebView folders, the keychain entries and the sandbox profile are gone.
- [ ] (owner, by hand) Not ticked, or an update: nothing of the user's data is touched.
- [ ] (owner, by hand) A running app is closed (or the user is asked) before the wipe.

## Results
`tests/test_wipe.py` 20 passed (7 new: profile removed / none / unsupported / error recorded, base platform has
none, Windows create + delete twice, the hook's wiring and order). Found while building it: `DeleteAppContainerProfile` answers S_OK even
when there is no profile, so `delete_profile` checks `GetAppContainerFolderPath` first (0x80070002 = none).
