# Gotchas: errors and traps worth remembering

Add an entry whenever something cost more than ~15 minutes or would silently break later. Format: **symptom →
cause → fix/rule**. Newest at the top of each section. Never delete an entry; mark it obsolete instead.

## Git and workflow
- **`git pull --rebase` refuses to run with unstaged edits** ("cannot pull with rebase"). Use `--autostash`, or
  commit first and pull right before pushing.
- **Local `main` has a stray merge commit** (content identical to `origin/main`). Never branch from local `main`;
  branch from `origin/*` or `build/desktop-v1`.
- **`gh pr merge --delete-branch` on the base of a stacked PR closes the stacked PR** instead of retargeting it.
  (We no longer use PRs; kept for history.)
- **Two sessions in one folder clobber each other's checkouts.** Every parallel session uses its own
  `git worktree` (RULEBOOK §7).
- **Two steps adding Alembic revisions at once → two heads.** Only one in-flight step with *Mig* ✔; after a rebase,
  re-check `down_revision`.

## Agents, LangGraph, HITL
- **`update_state` on a paused thread corrupts it.** Resume only with `Command(resume=...)` (CLAUDE.md rule 2).
- **Everything before `interrupt()` re-runs on resume.** Keep that code read-only.
- **Deleting messages to save tokens split tool calls from their results** and corrupted threads. Use
  `context_window()` to trim what the model sees; never delete history.
- **Substring approval parsing approved "no, don't do it".** Whole words, negatives win (`classify_approval`).
- **`create_agent`: recovered text tool calls need `"type": "tool_call"`.** Assigning `tool_calls` directly skips
  LangChain's validator and the new tool node rejects the call (D-38).
- **`create_agent` has its own 9,999 recursion limit**; it does not override our `RECURSION_LIMIT` (verified), but
  check again after any LangGraph upgrade.
- **Interrupts inside a worker only resume if the worker is a direct subgraph node** of the supervisor.
- **A duplicate resume executed side effects twice** → one run per thread (`thread_guard`, 409) and runs detached
  from the HTTP connection.

## Providers and evals
- **Groq free tier: 200k tokens/day per model, rolling 24 h.** Evals stop with exit 3 at the limit; re-run the same
  command next day. Compare runs only per case and per model (pinned primary, no fallback).
- **`langchain-anthropic` newer than 1.7.9 upgrades `langchain-core`** and invalidates the eval baseline (D-34).
  Upgrade the stack only in P0.7 with evals.
- **Current Claude models and OpenAI reasoning models reject `temperature`.** Providers send no sampling params
  (`temperature=None` = send none). Groq keeps 0.
- **OpenAI `insufficient_quota` is "out of credit", not a daily limit** → `ErrorKind.QUOTA`, never retried.

## Storage
- **psutil process scans are slow on Windows** (≈ 0.85 s idle, 3.5–5.5 s CPU under load for ~300 processes): about
  half the processes (services) deny the fast `OpenProcess` path and psutil then queries the whole system once per
  such process. System totals cost < 1 ms. Scan processes every 5 min, never every 30 s (D-40).
- **Sync checkpoint savers raise `NotImplementedError`** in the async app. Use the async savers opened in the lifespan.
- **Checkpoint writes locked the app's tables** when in the same SQLite file → checkpoints live in
  `<name>.checkpoints.db` (WAL).
- **Plain Redis fails `FT.INFO`** → `AsyncRedisSaver` needs Redis Stack; otherwise it falls back to memory.
- **Neon closes idle connections** → pool `max_idle=240`, connection check before use, `pool_pre_ping`.
- **Claude Code logs have ~2.3 lines per API reply** → key usage rows by message id, or totals double.
- **Stored ids are data, never renamed:** `agentos_new:` thread prefix, `ai_usage.source = "agentos"`,
  `local@agentos.desktop`, `agentos_thread_<user>` (D-31).
- **Desktop mode ignores `backend/.env`** (D-26). Settings come from env → `config.toml` → defaults; secrets only
  from the keychain.

## Desktop installer and tray testing
- **Automating the Windows 11 tray menu is flaky and intrusive**: the icon starts hidden in the overflow ("Show Hidden
  Icons"), UI Automation coordinates are physical pixels (call `SetProcessDPIAware()` first or clicks land in the
  wrong place), the Tauri/muda popup menu (`#32768`) does not expose its items by name and ignored synthetic clicks,
  and it closes when the calling process ends. Test tray Quit by hand (one click) and check processes from a script.
- **Never call a Tauri menu/tray setter from a background thread while the main thread may block.** Off the main
  thread, `MenuItem::set_text` (and the other menu setters) waits for the main thread; `RunEvent::Exit` blocks the
  main thread on `supervisor.stop()`, whose final `Stopped` status went through the sink to `set_text`: tray → Quit
  hung forever (0 % CPU, hidden window so Windows still says "Responding"). Queue UI updates from background code
  with `app.run_on_main_thread(...)` (fire-and-forget). Unit tests can't see this: only a real Quit does.
- **The installed app uses the real `~\.agentos` and keychain**, not a test folder: only program files go into the
  install folder.

## Extensions
- **Python's `zipfile` on Windows turns `\` in entry names into `/`, when writing and when reading** (`ZipInfo`
  uses `os.sep`). A zip-slip test with `a\b.py` passes on Linux and fails on Windows; test `..\evil.py`, which
  every OS must refuse (SPEC-P3.3).
- **A new third-party import in `app/extensions/` fails `test_extension_manifest.py`'s boundary test** (CI went red
  on cc3345f for `httpx` in `host_client.py`). Add the file to `_FILE_LIBRARIES` with a reason, and run that test
  whenever the package changes.
- **Every extension is a process, and the idle-RAM budget counts the whole tree**: starting the AI Usage built-in at
  boot took the frozen sidecar from ~180 to 281 MB (core 195 + extension 84; the core also pays ~18 MB for importing
  the MCP client). Extensions start on first use (`ExtensionHost.ensure_started()`); keep it that way.
- **A test or script run from another folder doesn't see `backend/` on `sys.path`** (Python puts the script's own
  folder first): run scratch scripts with `PYTHONPATH=.` from `backend/`.
- **The `backend/.venv` here is Python 3.14 and misses runtime packages** (`openai`, `watchdog`): run the full suite
  with a complete Python 3.11 env (D-43), e.g. a worktree's `.venv`.

## Search (filename index)
- **A worker that answers and then exits still looks alive for a moment**: reusing its pipe gives EOF on the next
  request. A worker that must die (after `MemoryError`) answers `fatal`, and the parent disposes it at once.
- **`ProcessPoolExecutor` cannot stop one stuck task or cap memory**: use own spawned workers with a pipe,
  `conn.poll(timeout)` and kill/replace; cap memory with a Job Object (Windows) assigned before sending any data.
- **Concurrent initialization can make SQLite WAL setup return `database is locked` immediately**, and separate
  schema PRAGMA reads can see different commits. The content cache retries transient setup locks with a deadline and
  reads schema identity in one snapshot; never apply cache pragmas before checking database identity.
- **NTFS `DirEntry.stat()` mtimes of folders are stale**: the copy in the parent's listing is updated lazily, so an
  unchanged folder looked changed on every rescan (485/494 re-listed). Read a folder's mtime with `os.stat(folder)`.
- **FTS5 `ORDER BY bm25()` ranks every match**: ~300 ms per 200k matches for a broad word. Rank only capped rows
  (`ORDER BY rowid DESC LIMIT n`, then sort), and never combine `MATCH` with `rowid IN (…)` (53 s in a test).
- **Phrase queries need `detail=full`** with the trigram tokenizer (`detail=column/none` → "phrase queries are not
  supported"), and 1–2 character words match nothing: fall back to a name prefix.
- **Trigram on full paths is huge**: every file repeats its folders' path (+375 B/row). Index names; answer "path
  contains" through matching folders.
- **`LIKE … ESCAPE` disables the LIKE index optimisation**; use a range on a NOCASE column (`name >= q AND name < q ||
  char(0x10FFFF)`) for prefixes.
- **The planner drove an exact-name lookup with the ext index** when an ext filter was present (0.4 → 60 ms). Write
  post-filters with a unary `+` (`+f.ext IN (…)`).

- **watchdog delivers events once per emitter read timeout (1 s default)**: event→row was 1.5 s with a 0.5 s debounce.
  Create observers with `Observer(timeout=0.2)`.
- **On Windows watchdog reports a deleted folder as `FileDeletedEvent`** and emits synthetic events for every child of
  a created/moved folder. Reconcile dirty paths with the disk instead of trusting event types.

- **`nomic-embed-text` needs task prefixes**: documents as `search_document: …`, queries as `search_query: …`;
  without them meaning search ranks noticeably worse. Vectors are cached per model id, so a model change re-embeds.
- **A Windows path written into TOML with Python `repr` keeps doubled backslashes** (single-quoted TOML strings are
  literal). Write paths with `json.dumps` (a valid TOML basic string) or forward slashes.

- **pytest's temp folders are deny-listed**: they live under `AppData\Local\Temp`, a noise path. Tests of code that
  checks `DEFAULT_DENYLIST` on whole paths must inject a secrets-only `DenyList` (see `routers/search.get_denylist`).

## Desktop shell (Tauri / Rust / packaging)
- **`bundle.resources` / `externalBin` in `tauri.conf.json` break every `cargo build` and `tauri dev`** when the files
  don't exist yet: `tauri-build` copies them in its build script and fails on a missing path. Keep the sidecar in
  `tauri.sidecar.conf.json` and merge it with `tauri build --config` for release builds only.
- **PyInstaller one-file leaves its unpacked copy in `%TEMP%` when it is killed** (the bootloader deletes it only after
  a normal exit; seen: a 68 MB `_MEI…` folder after a Job Object kill) and can take > 10 s to exit while deleting it.
  The sidecar is one-dir (SPEC-P1.4).
- **Windows trims the working set of an idle process under memory pressure**: `rss` of the idle sidecar read 2 MB
  once. Budget checks use private committed memory (`memory_info().private`) on Windows.
- **`googleapiclient` ships discovery documents for every Google API (~110 MB)**; the frozen app keeps only Gmail v1
  and Calendar v3 (filtered in `agentosd.spec`). Add a document there when the app builds a new Google API.
- **A folder named `backend/packaging/` must not get an `__init__.py`**: `backend/` is on `sys.path` in tests, so it
  would shadow the PyPI `packaging` library (pip, pytest and PyInstaller import it).
- **The first start of a freshly copied sidecar folder is slow** (71 s on a loaded machine) while Defender scans 966
  new files; later starts are warm. Re-measure after a real install (P1.9).
- **Timing measurements are meaningless while other sessions build or test** (CPU at 90-100 %, 300 MB free RAM:
  `/health` went from 2 s to 12-38 s and `rustc` was killed). Check `LoadPercentage` first; compare variants
  interleaved under the same load. Build Rust with `cargo -j 2` when memory is short.
- **A child's stdout can hit EOF a moment before Windows reports its exit status.** Wait briefly on `child.wait()`
  before writing the failure reason, or it says "closed its output" instead of "exited (code 3)".
- **uvicorn writes access logs to stdout.** A sidecar whose stdout is a pipe nobody reads blocks once the pipe
  fills. The shell drains stdout after the handshake, and `--handshake` turns the access log off.
- **`agentos` is usually not on PATH on a dev machine** (pip's Scripts folder isn't). Debug builds of the shell run
  `python -m app.cli` from the repo's `backend/` instead; release builds use the bundled `agentosd` (P1.4).
- **`tauri::generate_context!` fails to compile when `frontendDist` (`../dist`) doesn't exist.** Run
  `pnpm --filter desktop build` before `cargo clippy` / `cargo test` (CI does).
- **crates.io's newest `tauri` is a 3.0 alpha**; `cargo search` shows it. Pin the latest stable 2.x (2.13.0).
- **Two packages providing a `tsc` bin (`typescript` 6 and the `typescript7` alias) clash in `.bin`.** The
  `typecheck` script calls `node node_modules/typescript7/bin/tsc -b` directly (pnpm always links direct deps there).
- **`keyring` (Rust) 4.x is restructured** (latest 4.2.0): the v3 features `windows-native` / `apple-native` /
  `sync-secret-service` are gone. Default feature `v1` enables the native stores; apps that want control depend on
  `keyring-core` + `windows-native-keyring-store`. The v3 entry below only applies when porting OpenJarvis code as-is.
- **OpenJarvis has no process-tree kill.** Its `BackendManager` calls `child.kill()` (direct child only) plus
  `kill_on_drop(true)`. Porting it does not give us tree kill; add the Job Object ourselves (P1.3).
- **OpenJarvis's overlay is macOS-only** (`native_overlay` = NSPanel via `objc`; the shortcut only toggles it on macOS).
  Only `overlay.html` is reusable as a UI reference; the Windows overlay is a transparent always-on-top Tauri window.
- **`keyring` v3 enables no backend by default** and silently uses an in-memory mock, so keys vanish on restart.
  Enable `windows-native` / `apple-native` / `sync-secret-service` per target (seen in OpenJarvis `Cargo.toml`).
- **PyInstaller one-file: child processes don't die with the bootloader PID.** Kill the whole process tree on exit
  (Windows: Job Object with `KILL_ON_JOB_CLOSE`); prefer one-dir builds (also faster startup).
- **OpenJarvis `src-tauri/Cargo.toml` says `license = "MIT"` while the repo `LICENSE` is Apache-2.0.** Treat ported
  code as Apache-2.0: keep headers, list in `NOTICE`.

## Extensions
- **`import mcp` takes ~1.5 s warm (2-3 s cold) on Windows** (`mcp_types` builds pydantic models for every protocol
  version). Import it lazily, only when an extension starts; every SDK-based child pays it again on start.
- **The SDK's `stdio_client` always merges its own env allow-list** (`get_default_environment()`: PATH, SYSTEMROOT,
  TEMP, profile dirs) under what you pass. Pass only extras; secret names that collide with those are dropped.
- **`stdio_client(errlog=...)` needs a real file descriptor** (it becomes the child's stderr), not an in-memory
  stream. Use `os.pipe()` + a drain thread, and close your copy of the write end right after the spawn or EOF never
  comes.
- **A server that hangs in the handshake ignores a graceful stop** (the connection waits for `initialize`). Cancel the
  task instead; the SDK's shielded shutdown still kills the process tree (Job Object on Windows).
- **The SDK exposes no process handle**, so there is no exit code. End of the stdout stream is the crash signal (relay
  between the transport and `ClientSession`).
- **`uv venv` into an existing folder** warns now and will require `--clear` later; always pass `--clear` when
  rebuilding. `uv pip install --python <venv python>` needs no `VIRTUAL_ENV`.
- **A non-JSON line on a server's stdout is logged by the SDK with a full traceback** (`Failed to parse JSONRPC
  message`). It is noise from that extension, not a core error; extensions must log to stderr only.
- **The package version is PEP 440 (`0.1.0.dev0`), not semver**, and there is no package metadata at all in a checkout
  that was never `pip install`ed. Extension core ranges compare only the release part; an unknown core version skips
  the check (otherwise every built-in fails in CI).
- **Pydantic's `str(ValidationError)` includes the input values.** For untrusted files (manifests) report
  `errors(include_input=False)` locations and messages only, or a pasted secret ends up in the logs.
- **Symlink tests skip on Windows without Developer Mode** (`os.symlink` needs extra rights); CI's Linux/macOS run them.
## Licenses and dependencies
- **Registry license metadata can disagree with the project's own license file.** pywin32 says "PSF" on PyPI but
  `win32/License.txt` is BSD-3-style; OpenJarvis `Cargo.toml` says MIT while its `LICENSE` is Apache-2.0;
  `jaraco/keyring` has no root LICENSE file (MIT only in `pyproject.toml`). Check the source file, record it in
  REFERENCES.md.
- **Some licenses hide in transitive deps or extras.** PyMuPDF is AGPL (never); `libjob` is LGPL (never);
  `markitdown[all]` pulls Azure SDKs; Docling and sentence-transformers pull `torch`; the `mcp` SDK requires `pywin32`
  on Windows. Inspect `requires_dist` before adding.

## Frontend
- **A semi-transparent card looked milky and blurred** → its neon border was a `border-box` gradient layer under the
  `padding-box` surface, and the gradient shows through any surface that is not opaque. Draw the edge as a masked ring
  (`::before` with `mask: … exclude`, `.glass-panel` in `apps/desktop/src/theme/desktop.css`), never as a layer below.
- **pnpm 12 adds packages newer than its minimum release age to `minimumReleaseAgeExclude` in
  `pnpm-workspace.yaml` when they are installed.** Commit that file together with `pnpm-lock.yaml`, or a frozen
  install in CI can refuse the lockfile.
- **typescript-eslint 8.x requires `typescript <6.1`** and TS 7 has a native `tsc` with no JS compiler API. Keep
  `typescript@6` for eslint/tooling and run the typecheck with `typescript7` (`npm:typescript@7`), RULEBOOK §6.
- **Tailwind v4 drops colours written with the v3 `<alpha-value>` placeholder** (invalid CSS, no error). Define
  tokens as plain colours and use `bg-accent/12`.
- **Contexts must live in separate `*Value.ts` files** from provider components (react-refresh lint rule).
- **Tailwind only generates classes it finds in scanned files.** A class used only inside a workspace package
  (`packages/chat-ui`, `packages/shared`) needs an `@source "../../packages/<pkg>/src"` in the app's CSS, or the
  shared component renders unstyled with no error (web `frontend/src/index.css`, P1.2b).
- **Vercel builds `frontend/` as its root directory** but the workspace lockfile is at the repo root, and the Vercel
  image's own pnpm is older than `packageManager`. `frontend/vercel.json` pins the install
  (`npx --yes pnpm@12.25.1 install --frozen-lockfile --filter "frontend..."`); keep it in step with `packageManager`.
- **A type predicate (`x is T`) narrows the `false` branch too**: `outOfQuota(usage) ? … : usage.field` made `usage`
  `never` in the else branch. Use a plain boolean when the else branch still reads the value.

## Windows dev machine
- **Debug desktop app: "backend exited before the handshake (exit code: 1)"** → debug builds run `python -m app.cli`
  with the first `python` on PATH; started from a tool with its own PATH, that can be a Python without the backend's
  packages (seen: no `keyring`). Read "Technical details" on the status card, then start the app from a normal terminal
  or set `AGENTOS_SIDECAR`.
- **Windows paths in PYTHONPATH tests break on POSIX**: `C:/repo` split on `os.pathsep` (`:` there) becomes two
  entries. Use a real absolute path (`Path(__file__).resolve()...`) in tests that join or split path lists.
- **The owner's locale groups digits the Indian way** (`toLocaleString()` → `1,20,000`): never assert a
  locale-formatted number as a fixed string in UI tests.
- **An endpoint that answers 204 has no JSON**: call it with `http.send`, not `http.post` (which parses the body).
- **numpy 2.5 requires Python >= 3.12** (`requirements.txt` pinned 2.5.5 while the project says 3.11+), so the backend
  did not install on 3.11 at all. Pinned numpy 2.4.6, the newest release for 3.11 (D-43). Check `Requires-Python`
  of every new pin against 3.11.
- **A shell heredoc with an unmatched apostrophe ("system's", "can't") fails to parse in the Bash tool**, even
  with a quoted `<<'EOF'`, and nothing is written. Write such files with the Write tool.
- **Python `open(p, "w")` on Windows writes CRLF** (text mode translates `\n`): a quick doc-editing script turned
  LF files into CRLF (git warns "CRLF will be replaced by LF"). Pass `newline=""` when rewriting repo files.
  Some working copies here are CRLF already (`git ls-files --eol` shows `i/lf w/crlf`), so an exact-match edit
  with `\n` fails: normalise with `sed -i 's/\r$//' <file>` first (the index stays LF).
- **Git Bash converts `/tmp/...` and `/c/...` only in arguments**, not inside scripts or heredocs. Use relative or
  `C:/...` paths in code.
- **Isolated extension children run with `PYTHONNOUSERSITE=1`.** Packages that pip put in the *user* site-packages
  (the default here: `C:\Python314` is read-only) are invisible to them; they use their own venv. Core-runtime
  built-ins do **not** get the flag: they import the core's packages, and with a `--user` install those live in the
  user site (before this fix every built-in crashed with `No module named 'mcp'` in `tauri dev`).
- **A dependency that has no wheel / breaks on Python 3.14 → use Python 3.11** (`py -3.11`, installed; RULEBOOK §6).
- **Git Bash turns `icacls` switches into paths** (`/grant` → `C:/Program Files/Git/grant`, also `/remove:g`). Use
  `MSYS_NO_PATHCONV=1 icacls ...` or call icacls from Python / PowerShell.
- **An inheritable ACE on a folder walks every file below it**: granting `ALL APPLICATION PACKAGES` on a full dev
  Python took ~4 min (87k files) and changed the user's install. Grant only small folders you own (the code sandbox
  uses a stdlib-only copy, SPEC-P3.4).
- **AppContainer `CreateProcess` with a custom environment fails with error 203** unless it has `USERPROFILE`,
  `LOCALAPPDATA`, `APPDATA`, `HOMEDRIVE`, `HOMEPATH`, `USERNAME`.
- **Python 3.13 in an AppContainer on the GitHub Windows runner prints "Failed to find real location of
  ...python.exe" on stderr** (start-up path resolution; the code still runs). Not seen on the owner's machine. Tests
  compare the output part only. Check `Platform.has_code_sandbox()` before preparing a run: the stdlib runtime copy
  is Windows-shaped (`Lib/`) and crashes on Linux / macOS.
- **Loopback from an AppContainer without capabilities fails as a timeout, not `WSAEACCES` (10013)**: tests must
  accept both and use a short timeout.
- **`os.scandir` sizes are stale on NTFS for files still being written**: poll with `os.stat` (the disk cap).
- **Opening a handle number the child did not inherit aborts Python** (`os.fdopen` / `msvcrt.open_osfhandle` on a
  bad handle). In tests, probe with `GetFinalPathNameByHandleW` instead.
- **`DeleteAppContainerProfile` returns S_OK even when the profile does not exist**: check with
  `GetAppContainerFolderPath` (0x80070002 = no profile) when you need to know.
- **Tauri's `NSIS_HOOK_PREUNINSTALL` runs before the template's `CheckIfAppIsRunning`**: a hook that needs the app
  closed must insert that macro itself. Check a hook quickly with Tauri's `makensis -WX` and stubs, no Rust build.
- **The Tauri updater's exit hook does not fire `RunEvent::Exit`**: `install()` runs `cleanup_before_exit` and then
  exits, so stop the backend yourself first. It also does not enforce HTTPS for the download URL (only for
  endpoints): check `download_url.scheme()`.
- **The updater plugin refuses to start without `plugins.updater.pubkey`**: register it only when the config has
  one, or every dev build panics at start.
- **Local Python is 3.14; CI runs 3.11+ on three OSes.** Don't use 3.12+-only syntax in backend code without
  checking `requires-python`.
- **Tailwind v4 skips `node_modules`, where pnpm links the workspace packages.** An app's CSS must `@source` every
  shared package it renders (`packages/chat-ui/src`, `packages/shared/src`), or classes used only there are never
  generated: the desktop thread list lost `absolute` / `group-hover:` and its rename / delete icons spilled over the
  rows until `apps/desktop/src/index.css` got the same `@source` lines as `frontend/` (2026-12-13).
- **Never leave a blocking read on the sidecar's stdin (Windows).** A synchronous pipe handle serializes every call
  on it: while `--exit-with-parent` waited in `stdin.read()`, a DLL whose C runtime checks the standard handles while
  loading (numpy's OpenBLAS) waited too, holding the loader lock, so every later thread start hung and even
  `/health` stopped answering (the first memory upload froze the app; numpy at startup made every start loop).
  `sidecar._wait_for_eof` polls with `PeekNamedPipe` on Windows. Diagnose a frozen backend with `py-spy dump --pid`.

- **Keep the shortcut wheel geometry in the window's logical pixels.** The SVG wedge and CSS hit area share the
  same path. If the native 320 px window changes size, update their shared coordinate mapping so the label,
  pointer and visible edge still agree on high-DPI monitors (SPEC-P1.10d).

- **A grid with no `grid-cols-*` spills on long truncated text.** Without explicit columns, a grid gets one implicit
  `auto` column, which grows to its widest unwrapped child; a long title with `truncate` (`white-space: nowrap`)
  then pushes the column, and the whole card, past its panel instead of showing an ellipsis. Give the grid a
  `minmax(0, 1fr)` column (`grid-cols-[minmax(0,1fr)]`, or `grid-template-columns` in CSS). Destination pages get
  it from a base rule in `theme/workspace.css`; the chat history sets it in `chat-workspace.css`.
  `e2e/workspace-overflow.spec.ts` fails if either goes (SPEC-P1.10d, 2026-12-18).
