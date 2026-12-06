# SPEC-P7.1: auto-update (Tauri updater, signed `latest.json`)

**Step:** P7.1 · **Status:** done (key + by-hand update: owner) · **FINAL_PLAN:** §4 "Also ships: auto-update", §3 (the shell owns the updater) ·
**Decisions:** D-51 · **Builds on:** SPEC-P1.9 (NSIS installer), SPEC-P1.3 (sidecar supervisor)

## Goal
The installed Windows app finds a newer release, says so in Settings, and installs it when the user agrees: download,
verify the minisign signature against the public key built into the app, stop the backend cleanly, run the new NSIS
installer in passive mode, start again. A release that is not signed with the owner's key is never installed.

## Non-goals
- macOS / Linux updates (v1.2 / v1.3), delta updates, release channels, a forced update.
- Hosting: the owner publishes `latest.json` and the installer on GitHub Releases by hand (steps below); a release
  workflow can come later.
- Silent install without asking: v1 always asks (the backend restarts and chats in progress stop).

## Design
**Configuration (release builds only).** `src-tauri/tauri.updater.conf.json`, merged with `--config` like the sidecar
file: `bundle.createUpdaterArtifacts: true` (the bundler writes `<installer>.sig`, signing with
`TAURI_SIGNING_PRIVATE_KEY` / `_PASSWORD` from the environment) and `plugins.updater`: `pubkey` (the owner's public
key, committed: it is public), `endpoints` (`https://github.com/<owner>/<repo>/releases/latest/download/latest.json`),
`requireSignedVersion: true` (the signed trusted comment must carry the announced version: a crafted `latest.json`
can't pair a higher version with an older signed installer), `windows.installMode: "passive"`. The repository ships
`pubkey: ""`.

**Shell (`src-tauri/src/updater.rs`).**
- `is_configured(plugin_config)`: true only for a non-empty `pubkey` and at least one endpoint. Otherwise the plugin is
  not registered (the plugin fails to start without a key), and the commands answer `disabled`. Dev builds and the
  repo's own config are therefore never able to update.
- `UpdateInfo { state: "disabled" | "upToDate" | "available", current, version?, notes? }`.
- Background check (configured builds only): 60 s after start, then every 6 h. A found update is kept in managed state
  (`PendingUpdate`) and announced with the event `update://available` (payload `UpdateInfo`). Errors are logged, never
  shown as a pop-up.
- Commands: `update_check` (check now, same state), `update_install`: take the pending update (or check again),
  download, **stop the supervisor** (the plugin's own exit hook does not run our `RunEvent::Exit`), then `install`
  (Windows: starts the installer and exits). On a download or verification error the backend keeps running and the
  error text goes back to the UI.

**UI.** `src/lib/tauri.ts`: `checkForUpdate()`, `installUpdate()`, `onUpdateAvailable()` (no-ops outside Tauri).
Settings → "Updates" section (`features/settings/UpdatesSection.tsx`): current version, "Check for updates", and when
one is available its version + notes and "Install and restart" (asks first: chats in progress stop). `disabled` shows
"Updates are not set up in this build".

**Owner steps (keys and releases)** are in DESKTOP.md "Releases and updates": create the key pair once
(`pnpm --filter desktop tauri signer generate -w %USERPROFILE%\.tauri\agentos-updater.key`), keep the private key and
its password out of the repo (password manager + an offline copy), commit the public key in
`tauri.updater.conf.json`, build with the two env vars set, write `latest.json` from the `.sig`, upload both.

## Security
The private key never enters the repo or CI logs (a test fails if a file named like a minisign private key or one
containing `untrusted comment: rsign encrypted secret key` is committed under `apps/`). HTTPS endpoints only (the
plugin's default; `dangerousInsecureTransportProtocol` stays off). Signature check before install, signed version
required. Losing the private key means users must reinstall by hand once; a leaked key means shipping a new public key
in a release signed with the old one before the attacker does: keep it offline.

## Tests
- Rust (`updater.rs`): `is_configured` for missing / empty key / no endpoints / complete; `UpdateInfo` serialises with
  camelCase and without empty fields.
- Static (`backend/tests/test_release_config.py`): the updater config file has `requireSignedVersion: true`, HTTPS
  endpoints, passive mode, `createUpdaterArtifacts`; `tauri.conf.json` itself has no updater section (dev builds can't
  update); no private key under `apps/`; the capability file grants no updater permission to the web view (the UI
  goes through our two commands only).
- UI (`UpdatesSection.test.tsx`): disabled text; up to date; available → confirm → install called; install error shown.
- By hand (owner): two signed releases, install the older, update from Settings.

## Acceptance criteria
- [ ] (owner, by hand) With the owner's key and endpoint, the app finds, verifies and installs a newer signed release.
- [ ] (owner, by hand) An unsigned or wrongly signed installer, or a mismatched signed version, is refused; the app keeps running.
- [ ] (owner, by hand) The backend is stopped before the installer starts.
- [x] Without configuration nothing is checked and Settings says so (Rust `is_configured` tests, `test_release_config`, UI test).

## Results
Rust: 23 lib tests green (3 new in `updater.rs`), clippy clean (`-j 2`). Desktop `pnpm check`: 79 tests (6 new in
`UpdatesSection.test.tsx`), lint, typecheck and build green. `tests/test_release_config.py`: 4 passed. Not run here: a
signed release build and a real update (needs the owner's key; steps in DESKTOP.md "Releases and updates").
