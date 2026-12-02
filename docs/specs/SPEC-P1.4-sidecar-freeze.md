# SPEC-P1.4: Freeze the backend as `agentosd`

**Step:** P1.4 · **Status:** done · **FINAL_PLAN:** §4, §11 · **Decisions:** D-43, D-44 · **Arch:** SPEC-000, SPEC-P1.3

## Goal
A Windows build of the desktop app can ship the backend without Python installed: `agentosd` is the backend frozen
with PyInstaller, bundled next to the shell, and found by the shell's existing launcher (SPEC-P1.3).

## Non-goals
The NSIS installer and its CI artifact (P1.9). Code signing (later, FINAL_PLAN §4). macOS/Linux bundles (the build
script runs there, but only Windows is built and checked). Trimming idle RAM further (already within budget).

## Decision: one-dir, not one-file (measured, Windows 11, Python 3.11.9, PyInstaller 6.22.3)

| | one-dir (chosen) | one-file |
|---|---|---|
| Size on disk | 140 MB, 966 files | 76.5 MB, 1 file (+ 140 MB unpacked to `%TEMP%` on every start) |
| Start to `/health`, quiet machine | 2.9 s first run, 2.0 s warm | not measured quietly (see next row) |
| Same load, runs interleaved (CPU 89–100 %) | 12.4 s, 19.9 s | 24.1 s |
| Idle memory (private commit, whole tree) | 135 MB | 157 MB RSS (bootloader + child) |
| Exit after stdin closes | 0.5 s quiet, 3–4 s loaded | one run still alive after 10 s (bootloader deleting its unpacked copy) |
| Killed by the shell's Job Object | nothing left behind | the unpacked folder stays in `%TEMP%` (seen: 68 MB `_MEI…` left after the kill) |

One-file unpacks the whole app on every start and can only clean up if it exits normally; the shell kills the tree
when it crashes or after `stop()` times out (SPEC-P1.3), so orphans would pile up in `%TEMP%`. One-dir starts faster
and leaves nothing behind. Its cost: Tauri `externalBin` takes one file, so the folder ships as a **resource**.

First launch right after the folder is copied took 71 s on the loaded machine: Defender scans the new files once.
This is inside the shell's retry window (first attempt times out at 60 s, the retry is warm), but P1.9 must
re-measure it after a real install on a quiet machine.

## Contract
- **Build:** from `backend/` in a Python 3.11 venv with `packaging/requirements-build.txt` and `pip install --no-deps
  -e .`: `python scripts/build_sidecar.py` → PyInstaller (`packaging/agentosd.spec`) → `build/sidecar/dist/agentosd/`
  → copied to `apps/desktop/src-tauri/binaries/agentosd/` (gitignored) → smoke test. `--no-build` re-tests the last
  build. Exit 0 only if every check passes and idle memory is under 200 MB.
- **Smoke test** (what the shell does): `agentosd serve --port N --handshake --exit-with-parent` with
  `AGENTOS_MODE=desktop` and a throwaway `HOME`/`USERPROFILE` (data root), handshake line valid (event, port, token),
  `GET /health` 200, 10 s idle, memory of the process tree, close stdin, exit code 0 within 10 s.
- **Bundle:** `src-tauri/tauri.sidecar.conf.json` maps `binaries/agentosd` → `agentosd` (`bundle.resources`); merged
  only for release builds: `pnpm --filter desktop tauri build --config src-tauri/tauri.sidecar.conf.json`. It is not in
  `tauri.conf.json` because `tauri-build` fails every `cargo build` / `tauri dev` when a resource is missing.
- **Shell:** `bundled_sidecar(exe)` = `<shell folder>/agentosd/agentosd.exe` (resolution order unchanged:
  `AGENTOS_SIDECAR` → bundled → dev checkout (debug) → `agentos` on PATH).

## Design
| File | Responsibility |
|---|---|
| `backend/packaging/agentosd.py` | Entry: `multiprocessing.freeze_support()` (process-pool workers re-run the exe) → `app.cli.main()` |
| `backend/packaging/agentosd.spec` | Analysis: all `app.*` submodules (uvicorn loads `app.main:app` by name), Alembic migrations as source files (loaded by path), `app/usage/pricing.json`, `agentos` dist metadata (`--version`); excludes dev tools, GUI toolkits, pywin32's LGPL/third-party parts (REFERENCES red flag 5) and the server-only Postgres/Redis stack; drops Google discovery documents except Gmail v1 and Calendar v3 (110 MB) |
| `backend/packaging/requirements-build.txt` | `requirements.txt` + exact PyInstaller pins (build tool only, REFERENCES red flag 4) |
| `backend/scripts/build_sidecar.py` | freeze → install folder → smoke test → report; pure helpers are unit-tested |
| `.github/workflows/ci.yml` job `sidecar` | windows-latest, Python 3.11: build + smoke test, uploads `binaries/` as artifact `agentosd-windows` (14 days) |

`backend/packaging/` has no `__init__.py`: with `backend/` on `sys.path` a regular package named `packaging` would
shadow the PyPI `packaging` library.

## Security
The frozen app is the same code and has the same rules (127.0.0.1, local token, Host check). Nothing secret is
bundled: the build reads no `.env`, and desktop mode reads secrets from the keychain at run time. The smoke test uses
the real keychain (the local token is the one the app uses) and a temporary data root.

## Tests
- `tests/test_packaging.py`: sidecar name equals `brand.rs`; the sidecar config maps the folder the shell looks in and
  `tauri.conf.json` does not require it; executable path inside a build; install replaces a stale build and refuses a
  folder without the executable; handshake parsing (valid + 5 invalid lines); size; smoke env (desktop mode,
  throwaway home); build files present, no `packaging/__init__.py`; PyInstaller pinned exactly.
- Rust: `bundled_sidecar_is_the_one_dir_build_next_to_the_shell`.
- Real freeze + smoke test: `scripts/build_sidecar.py` locally and in the CI `sidecar` job (not part of pytest).

## Acceptance criteria
- [x] `agentosd` builds from a clean Python 3.11 venv and passes the smoke test (handshake, `/health`, clean exit).
- [x] Idle memory 135 MB < 200 MB (FINAL_PLAN §11).
- [x] One-dir vs one-file decided with numbers (table above).
- [x] The shell finds the bundled build; `cargo build` / `tauri dev` still work without it.
- [x] CI builds and uploads it on Windows; binaries are never committed (`.gitignore`).
