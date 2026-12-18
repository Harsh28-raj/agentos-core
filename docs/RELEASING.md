# Releasing the desktop app

How a new version gets from the repo to the download site. One command bumps the version, one tag push does the rest.

## Where things live

| What | Where |
|---|---|
| Installers (Windows, macOS, Ubuntu) | GitHub Releases of this repo, **only the newest two versions** (current + previous) |
| Download site | `site/` → GitHub Pages: https://harsh28-raj.github.io/agentos-core/ |
| Build + publish + clean-up | `.github/workflows/release.yml` (runs on a pushed tag `v*`) |
| Site deploy | `.github/workflows/pages.yml` (runs when `site/` changes) |
| Version bump | `scripts/bump_version.py` |

Releases, not Actions artifacts: artifacts expire after at most 90 days and need a GitHub sign-in to download, so a
website cannot link to them. Releases are public, permanent and free for a public repository.

## Release a new version

```bash
python scripts/bump_version.py            # shows the current version in every file (they must agree)
python scripts/bump_version.py 0.2.0      # sets 0.2.0 everywhere
git commit -am "Release v0.2.0"
git tag v0.2.0
git push origin HEAD v0.2.0               # the tag starts the release build
```

- The version must be `MAJOR.MINOR.PATCH` (optionally `-suffix`), without a leading `v`. The tag adds the `v`.
- Do not put `[skip ci]` in the tagged commit's message: it also skips the release build.
- The script sets the version in `apps/desktop/src-tauri/tauri.conf.json`, `apps/desktop/src-tauri/Cargo.toml`,
  `apps/desktop/src-tauri/Cargo.lock` and `apps/desktop/package.json`. Editing by hand works too, but missing
  `Cargo.lock` breaks the `--locked` builds. The backend's own version (`backend/pyproject.toml`) is separate.

## What the workflow does

1. **Create the release** as a draft; fails at once if the tag is not `v` + the `tauri.conf.json` version.
2. **Build** on three runners in parallel, each: freeze the backend sidecar with PyInstaller and smoke-test it
   (`backend/scripts/build_sidecar.py`), then `tauri build` with the sidecar and upload the installers to the draft.

   | Runner | Files |
   |---|---|
   | `windows-latest` | `AgentOS_<v>_x64-setup.exe` (NSIS) |
   | `macos-latest` | `AgentOS_<v>_aarch64.dmg` (Apple silicon) |
   | `ubuntu-22.04` | `AgentOS_<v>_amd64.deb`, `AgentOS_<v>_amd64.AppImage` |

   The smoke test runs the backend in desktop mode, which needs the OS keychain: the workflow gives macOS a throwaway
   unlocked keychain (and keeps the runner's real `HOME`, where macOS looks for keychains) and Ubuntu a private D-Bus
   session with an unlocked `gnome-keyring`. Idle memory over 200 MB fails the Windows build and only warns on macOS
   (~210 MB measured) and Ubuntu (~170–190 MB). If the backend hangs, the log shows every thread's stack.
3. **Publish** the draft as the latest release, then **delete every older release and its tag**, keeping two.
   If any build fails, nothing is published and the draft stays for a look; delete it before tagging again.

If the repository secrets `TAURI_SIGNING_PRIVATE_KEY` and `TAURI_SIGNING_PRIVATE_KEY_PASSWORD` exist, the build also
signs updater files and uploads `latest.json` for in-app updates (key set-up: [DESKTOP.md](DESKTOP.md) "Releases and
updates"). Installers are not code-signed yet: Windows SmartScreen and macOS Gatekeeper warn on first launch; the
site explains how to open them.

## Retry a failed release

```bash
gh release delete v0.2.0 --cleanup-tag --yes   # the draft and the remote tag
git tag -d v0.2.0                              # the local tag, if still there
# fix, commit, push, then tag and push again
```

## The download site

Static files in `site/`, in the app's look (tokens from `apps/desktop/src/theme/desktop.css`). `site/app.js` reads
the newest two published releases from the GitHub API in the browser, so a release needs no site redeploy. It groups
files by OS, highlights the visitor's OS and points the main button at its installer. Change the repository in the
`REPO` constant there (and in `release.yml`'s users of `$GITHUB_REPOSITORY`, which follow automatically) after a rename.

One-time set-up, already done: Pages source "GitHub Actions"; the `github-pages` environment allows deploys from
`build/desktop-v1` and `main`.

## Where the installed app finds its backend

The installers carry the frozen backend as the resource folder `agentosd/`. The shell looks for it next to its exe
(Windows), in `Contents/Resources` (macOS) and in `../lib/AgentOS` (Linux `.deb` and AppImage):
`apps/desktop/src-tauri/src/sidecar/command.rs` `resource_dirs`.
