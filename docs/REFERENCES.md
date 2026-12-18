# References: what we reuse instead of building

The verified reuse map for [FINAL_PLAN.md](FINAL_PLAN.md) §9. **Check here before building anything** (FINAL_PLAN
§12 rule 6). Every row says what to take, from where, under which license, and which [STEPS.md](STEPS.md) step uses
it. How to port and add dependencies: [RULEBOOK.md](RULEBOOK.md) §6. Attribution for ported code: [`NOTICE`](../NOTICE).

**Verified:** 2026-12-02 (step P0.4). Licenses come from the project's own `LICENSE` file (GitHub API
`repos/<owner>/<repo>/license`, or the file itself), cross-checked against the registry (crates.io API, `npm view`,
PyPI JSON). "Latest" = latest stable release on that date. **Re-check the version when you add a dependency** (RULEBOOK
§6: latest stable at the time of adding, pinned exactly). **P0.4b (2026-12-02):** transitive deps of `mcp==2.3.0`
audited in a clean venv (Python 3.14, Windows) and diffed against a dry-run resolve of `backend/requirements.txt`.

**Verdicts:** **DEP** add as a dependency · **PORT** copy single functions/modules (keep the header, list in `NOTICE`,
add tests here) · **ADAPT** rewrite following the reference closely (no code copied verbatim, or copied and then
substantially changed; still list in `NOTICE` if any code is copied) · **REF** read for design only, copy nothing ·
**NO** do not use.

## License red flags (read first)

| # | Item | Finding | Rule |
|---|---|---|---|
| 1 | OpenJarvis `frontend/src-tauri/Cargo.toml` | Says `license = "MIT"`; the repo `LICENSE` (root) and `pyproject.toml` say **Apache-2.0**. No `NOTICE` file upstream | Treat **all** ported OpenJarvis code (Rust included) as Apache-2.0: keep headers, list in `NOTICE` with "Copyright 2025 The OpenJarvis Authors" |
| 2 | **PyMuPDF** (`pymupdf`) | **AGPL-3.0** or commercial | **NO.** Never add it, directly or as an extra. PDF text: `pdfminer.six` (MIT) via markitdown, or `pypdf` (BSD-3) |
| 3 | **libjob** (named in FINAL_PLAN §6.6) | PyPI classifier **LGPL-3.0+**; GitHub repo `colinxu2020/libjob` returns 404 | **NO.** Windows Job Objects via `pywin32` (`win32job`) or `windows-sys` in Rust |
| 4 | **PyInstaller** | GPL-2.0+ **with Bootloader Exception**; run-time hooks and fake-modules are Apache-2.0 | Allowed **as a build tool only** (the exception lets us ship the frozen `orbaveld` under our license). Never vendor or modify PyInstaller source. Owner sign-off recommended as a decision entry since the blanket rule says "never GPL" |
| 5 | **pywin32** | PyPI metadata says "PSF"; the source file `win32/License.txt` is a **BSD-3-style** license (Mark Hammond). Also required transitively by `mcp` (`pywin32>=311; sys_platform == 'win32'`, so every Windows install gets it) and `docling-parse` on Windows. P0.4b: the 312 wheel's `licenses/` dir shows it also ships **`adodbapi` under LGPL-2.1**, `pythonwin` (BSD-3 + Scintilla HPND-style + IDLE PSF) and `isapi`. `mcp` imports only `win32api`, `win32con`, `win32job`, `pywintypes` (`mcp/os/win32/utilities.py`) | Allowed (BSD-3 per its own license file). Use only `win32*` modules, not `pythonwin` (bundles Scintilla). **Never import `adodbapi`**, and the frozen `orbaveld` (P1.4) must exclude `adodbapi`, `pythonwin`, `isapi` (PyInstaller `excludes`) so no LGPL code ships. Owner review still pending |
| 6 | **LiteLLM** | MIT, **except `litellm/enterprise/`** (separate license). 49.6 MB wheel | Never a dependency (FINAL_PLAN §3 rule 3). Its `model_prices_and_context_window.json` may be used only as a pricing **cross-check** (REF) |
| 7 | **MailPilot AI** | No repository with a license file found (checked `newsfriend/mailpilot-ai`, `Hamxa00/mailpilot-ai`, others) | **REF only** (ideas, never code): no license = all rights reserved |
| 8 | **Docling**, **sentence-transformers** | Licenses fine (MIT / Apache-2.0) but both pull **torch** (hundreds of MB) | License OK, **size not OK** for the bundled installer (RULEBOOK §6: justify > 5 MB). Prefer markitdown + Ollama/fastembed embeddings |
| 9 | `keyring` (Rust) **v4** | Latest is 4.2.0, restructured: v3 feature names (`windows-native`, `apple-native`, …) no longer exist | Use `keyring = "4"` with default feature `v1` (native stores on Win/macOS/Linux) or `keyring-core` + `windows-native-keyring-store`. See GOTCHAS |

## 1. OpenJarvis reuse map

Source: `open-jarvis/OpenJarvis` at commit **`2e3203b`**, local read-only clone `E:\agentos-refs\OpenJarvis` (never run
its scripts, installers or package managers; never import it). License: Apache-2.0
([LICENSE](https://github.com/open-jarvis/OpenJarvis/blob/main/LICENSE)). Paths below are relative to that clone;
`lib.rs` = `frontend/src-tauri/src/lib.rs` (4,492 lines, one file; we split it per RULEBOOK §2: `sidecar.rs`,
`tray.rs`, `shortcut.rs`, `secrets.rs`, `lib.rs` wiring only).

### Phase 1: desktop shell

| Path (lines) | What it does | Size | External deps | Verdict | Step |
|---|---|---|---|---|---|
| `lib.rs` 395–482: `ChildHandle`, `spawn_owned_child`, `BackendManager::stop_all`, `start_managed_boot` | Owns child processes; `kill_on_drop(true)` so an aborted boot never leaks a child; one tracked boot task, aborted and awaited before children are killed | ~90 | `tokio` | **PORT** | P1.3 |
| `lib.rs` 536–705: `wait_for_url`, `JarvisStartResult`, `spawn_jarvis_stderr_drainer`, `read_jarvis_stderr_tail`, `wait_for_jarvis_health` | Health wait that tells **Ready / 503 degraded / early exit (+stderr tail) / timeout** apart; `try_wait()` catches a crashed child in ~500 ms; stderr drained into a 16 KB rolling tail so the pipe never blocks the child | ~170 | `reqwest`, `tokio` | **PORT** | P1.3 |
| `lib.rs` 1021–1047: `port_owner_hint`, `format_port_unavailable`, `check_jarvis_port_available` | Friendly "port in use" messages | ~25 | — | **ADAPT** (we pick a free port, so only the message helpers) | P1.3 |
| `lib.rs` 1370–1420 | Policy when something already listens on the port: attach if healthy, never kill a foreign process (#455) | ~50 | `reqwest` | **REF** | P1.3 |
| `lib.rs` 3496–3508: `run()` `RunEvent::ExitRequested` | Stops all children on app exit | ~12 | `tauri` | **PORT** | P1.3 |
| `lib.rs` 4255–4372 (tests) | Abort-boot-kills-child, port-squatter-never-gets-key, abort tracked boot task | ~120 | `tokio` | **PORT** the tests with the code | P1.3 |
| **Process-tree kill** | **Not in OpenJarvis.** It calls `child.kill()` (direct child only) | — | — | **Build ourselves:** Windows Job Object with `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE` (`windows-sys`); POSIX process group. See GOTCHAS (PyInstaller one-file) | P1.3 |
| `lib.rs` 3391–3395 | `tauri-plugin-single-instance`: second launch focuses the main window | 5 | plugin | **PORT** | P1.3 |
| `lib.rs` 3398–3434 | Tray: Show/Hide toggle, disabled "Health: …" status item, Quit | ~40 | `tauri` (`tray-icon` feature) | **PORT** | P1.5 |
| `lib.rs` 3442–3458 | Global shortcut registration (`Cmd+Shift+Space`, `Modifiers::META`), toggles the overlay; logs on failure | ~17 | `tauri-plugin-global-shortcut` | **ADAPT** (META = Win key on Windows; choose our default, make it configurable) | P1.5 |
| `lib.rs` 3384–3387 | Autostart plugin with `--hidden` launch arg | 4 | `tauri-plugin-autostart` | **PORT** | P1.5 |
| Close-to-tray | **Not in OpenJarvis** | — | — | Build: `WindowEvent::CloseRequested` → `prevent_close()` + hide | P1.5 |
| `frontend/src-tauri/capabilities/default.json` | Tauri 2 permission list (shortcut, autostart, updater, process, shell sidecar) | 30 | — | **ADAPT** (drop `shell:allow-execute` with `args: true`; allow only our sidecar with fixed args) | P1.1, P1.3 |
| `lib.rs` 2169–2310: `validate_cloud_key_name`, `secure_store_get/set`, `InferenceCredentialStore` trait | Keychain get/set/delete with name validation; trait so tests use an in-memory store (`MemoryCredentialStore`, tests 3540–3570) | ~140 | `keyring` v3 | **PORT** (move to keyring v4 API) | P1.3 (local token), P1.6 |
| `lib.rs` 2604–2870: `PendingInferenceRollback` & co. | Transactional first-run key save: new key staged in its own slot, promoted only after the backend is confirmed healthy, rolled back on `Drop` | ~270 | `keyring` | **REF** (idea for the wizard; ours saves via the backend) | P1.6 |
| `lib.rs` 26–108, 707–810 | Pick a local Ollama model that fits RAM; list/pull Ollama models; `:latest` name matching; skip embedding-only models | ~190 | `reqwest` | **ADAPT** into Python (backend `providers`/settings), not Rust | P1.6 |
| `frontend/src/components/InferenceSourceSetup.tsx` (385), `components/setup/SetupWizard.tsx` (119) | First-run provider/key wizard UI | ~500 | React, zustand, lucide | **REF** | P1.6 |
| `frontend/src/lib/sse.ts` (110) | Async-generator SSE parser over `fetch` (OpenAI-compatible stream) | 110 | — | **REF** (our SSE events differ; P1.2 owns the parser) | P1.2 |
| `frontend/src/components/ApprovalBell.tsx` (265) | Pending-approval indicator | 265 | React | **REF** | P1.7 |
| `src/openjarvis/scheduler/scheduler.py` (341), `store.py` (167) | Thread-based cron/interval/once scheduler with SQLite store | ~500 | stdlib | **REF** (ours is asyncio per SPEC-000; reuse only the next-run/cron math if cron jobs appear) | P1.8 |
| `src/openjarvis/connectors/embeddings.py` 19–25 | Lazy `numpy` import so a slow/broken numpy can't break startup | — | — | **REF** (pattern for lazy imports) | P1.4 |
| `frontend/src-tauri/src/lib.rs` 1053–1748 `boot_backend` | git clone + `uv sync` + Rust extension build of a dev checkout | ~700 | — | **NO** (we ship a frozen sidecar) | — |
| `desktop/src-tauri/binaries/ollama-aarch64-apple-darwin` | Bundled 74 MB macOS Ollama binary | 74 MB | — | **NO** (Ollama stays a user install) | — |

### Phase 2–3: extensions

| Path (lines) | What it does | Size | External deps | Verdict | Step |
|---|---|---|---|---|---|
| `src/openjarvis/mcp/protocol.py` (145) | JSON-RPC 2.0 request/response/notification/error dataclasses | 145 | stdlib | **REF** (the official `mcp` SDK covers it) | P2.2 |
| `src/openjarvis/mcp/transport.py` 61–257 `StdioTransport` | Stdio MCP transport: reader thread, per-request deadline, stderr drain thread, clean close | ~200 | stdlib | **REF / ADAPT** (supervisor details: stderr drain, timeouts, close). Default client = official `mcp` SDK (DEP below); decide in SPEC-P2.2 | P2.2 |
| `src/openjarvis/mcp/client.py` (154), `loader.py` (164) | `initialize` / `list_tools` / `call_tool`; config-driven server loading | ~320 | stdlib | **REF** | P2.2 |
| `tests/mcp/test_transport.py`, `test_client.py`, `test_protocol.py` | Transport/client tests | — | pytest | **REF** (test cases to mirror) | P2.2 |
| `src/openjarvis/security/credential_stripper.py` (31) | Regex redaction of API keys / bearer tokens | 31 | stdlib | **ADAPT** into our existing `app/ai/redaction.py` (OTPs already there) for extension output | P2.3 |
| `src/openjarvis/security/signing.py` (132) + `tests/security/test_signing.py` | Ed25519 keygen / sign / verify (raw + base64), load public key | 132 | `cryptography` (already pinned, 51.0.1) | **PORT** | P3.2 |
| `src/openjarvis/security/subprocess_sandbox.py` (127) | Env-filtered subprocess, POSIX `setsid`/`killpg` | 127 | stdlib | **REF** (POSIX only; Windows needs Job Objects) | P3.4 |
| `src/openjarvis/sandbox/runner.py` (361) | Docker container runner | 361 | Docker | **NO** (no Docker on the desktop) | — |

### Phase 4: search

| Path (lines) | What it does | Size | External deps | Verdict | Step |
|---|---|---|---|---|---|
| `src/openjarvis/connectors/chunker.py` (398) + `tests/connectors/test_chunker.py` | Type-aware chunker: heading → paragraph → sentence → force split; hard cap on **tokens and chars**; fixed overlap; never splits a code point | 398 | stdlib | **PORT** (use the `document`/`note` path; drop email/message types unless P5 needs them) | P4.2 |
| `src/openjarvis/tools/storage/chunking.py` (178) | Simpler fixed-size chunker | 178 | stdlib | **REF** (fallback if the above is too much) | P4.2 |
| `src/openjarvis/connectors/embeddings.py` (186) + `tests/connectors/test_embeddings.py` | `OllamaEmbedder` (`nomic-embed-text`, 768-d): batch embed, `is_available()`, returns `None` instead of raising when Ollama is down; float32 BLOB encode/decode | 186 | `requests`, lazy `numpy` | **PORT** (swap `requests` → `httpx`, already pinned) | P4.3 |
| `src/openjarvis/connectors/embedding_store.py` (179) + test | SQLite store of chunk embeddings | 179 | `sqlite3` | **ADAPT** (our `search.db` schema, injected path, pragmas from SPEC-000) | P4.3 |
| `src/openjarvis/connectors/hybrid_search.py` (778): `_quote_fts` (151), `HybridSearch` core ranking, brute-force cosine | Metadata filter → BM25 (FTS5) + dense cosine → weighted RRF (k=60, recall 200) | ~150 of 778 relevant | `numpy` | **PORT** `_quote_fts` + ranking/fusion; **NO** for the KnowledgeStore/calendar/person coupling | P4.3 |
| `src/openjarvis/tools/storage/hybrid.py` 12–68 `reciprocal_rank_fusion` + `tests/memory/test_hybrid.py` | Pure weighted RRF over ranked lists | 57 | — | **PORT** | P4.3 |
| `src/openjarvis/tools/storage/embeddings.py` (173) | `Embedder` ABC, SentenceTransformer + Ollama embedders | 173 | optional `sentence-transformers` | **REF** (interface shape) | P4.3 |
| `hybrid_search.py` `_build_filters`, time-range helpers (191–280) | Person / time range / source filters from a query | ~120 | — | **REF** | P4.4 |
| `frontend/src/components/CommandPalette.tsx` (586) | Keyboard command palette | 586 | React, lucide | **REF** | P4.5, P6.3 |

### Phase 6–7 and v1.1

| Path (lines) | What it does | Size | External deps | Verdict | Step |
|---|---|---|---|---|---|
| `lib.rs` 2953–3340 `mod native_overlay` | **macOS-only** NSPanel + WKWebView overlay via `objc` (always on top, non-activating) | ~390 | `objc`, `dispatch` | **NO** for Windows; Windows overlay = transparent always-on-top Tauri window | P6.2 |
| `frontend/src-tauri/src/overlay.html` (450) | Self-contained overlay chat panel: transparent, streaming, markdown re-render throttled to ~30 fps, abortable | 450 | none (vanilla JS) | **REF** (UI/UX; ours is React in `apps/desktop`) | P6.2 |
| `frontend/src-tauri/tauri.conf.json` `plugins.updater` | Updater pubkey + `latest.json` on GitHub Releases | 10 | `tauri-plugin-updater` | **REF** (note: upstream has `createUpdaterArtifacts: false`; we need `true` + a signing key) | P7.1 |
| `scripts/install/jarvis-uninstall.sh` (133) | Removes data dir; explicit confirmation unless `--yes` | 133 | bash | **REF** | P7.2 |
| `src/openjarvis/cli/doctor_cmd.py` (542) + `tests/cli/test_doctor_cmd.py` | `CheckResult` dataclass, checks run in parallel (`ThreadPoolExecutor`), table or `--json` output; checks Python version, config parse, engine reachability (loopback-aware), models, optional deps | 542 | `click`, `rich` | **ADAPT** (keep `CheckResult` + runner + `--json`; our CLI is `argparse`, so drop click/rich) | P7.3 |
| `deploy/windows/install.ps1` (626) | `irm … \| iex` installer: winget bootstrap, PATH refresh from registry, env-var flags because `iex` can't pass params, uv install | 626 | PowerShell | **ADAPT** (ours is much shorter: install uv → `uv tool install <name>`) | no STEPS row yet (FINAL_PLAN §4); add one in Phase 7 |
| `scripts/install/install.sh` (847) | `curl … \| bash`: resumable steps via a state file, `need()` tool checks, OS/arch detection, uv install | 847 | bash, curl | **ADAPT** (drop git clone, Rust build, analytics beacon) | no STEPS row yet (FINAL_PLAN §4) |
| `deploy/windows/jarvis-service.ps1` (208) | Runs the daemon as a scheduled task | 208 | PowerShell | **REF** | no STEPS row yet |
| `src/openjarvis/speech/_stubs.py` (62), `faster_whisper.py` (186), `openai_whisper.py` (69), `voice_io.py` (150); `lib.rs` 2082–2142 `transcribe_audio` | Speech-to-text backend interface + faster-whisper / OpenAI implementations; desktop command posts recorded audio to the backend | ~470 | `faster-whisper` (MIT) → `ctranslate2` (MIT), `onnxruntime`, `av` | **PORT** `_stubs.py` + `faster_whisper.py` when Voice is scheduled | v1.1 Voice (not in STEPS yet) |

## 2. Dependencies (DEP)

| Name | URL | License (source) | Latest stable | Size | Verdict | Step |
|---|---|---|---|---|---|---|
| tauri (crate) / @tauri-apps/api, @tauri-apps/cli | https://github.com/tauri-apps/tauri | Apache-2.0 OR MIT (LICENSE-APACHE-2.0, crates.io, npm) | 2.13.0 (crate + npm), tauri-build 2.8.0 | api 943 kB | **DEP** | P1.1 |
| tauri-plugin-single-instance | https://github.com/tauri-apps/plugins-workspace | Apache-2.0 OR MIT | 2.5.5 | small | **DEP** | P1.3 |
| tauri-plugin-shell (sidecar spawn) | same | Apache-2.0 OR MIT | 2.6.0 / npm 2.6.0 | small | **DEP** (or plain `tokio::process` + Job Object; decide in SPEC-P1.3) | P1.3 |
| tauri-plugin-global-shortcut | same | Apache-2.0 OR MIT | 2.4.1 / npm 2.4.1 | small | **DEP** | P1.5, P6.1 |
| tauri-plugin-autostart | same | Apache-2.0 OR MIT | 2.7.0 / npm 2.7.0 | small | **DEP** | P1.5 |
| tauri-plugin-notification | same | Apache-2.0 OR MIT | 2.8.1 / npm 2.8.1 | small | **DEP** | P2.5, P5.3 |
| tauri-plugin-dialog | same | Apache-2.0 OR MIT | 2.9.0 / npm 2.9.0 | small | **DEP** | P1.6 (folder picker) |
| tauri-plugin-process | same | Apache-2.0 OR MIT | 2.4.0 / npm 2.4.0 | small | **DEP** | P7.1 (relaunch) |
| tauri-plugin-updater | same | Apache-2.0 OR MIT | 2.14.1 / npm 2.14.1 | small | **DEP** | P7.1 |
| keyring (Rust) | https://github.com/open-source-cooperative/keyring-rs | MIT OR Apache-2.0 (LICENSE-APACHE, crates.io) | 4.2.0 (`keyring-core` 1.1.0, `windows-native-keyring-store` 1.1.0) | small | **DEP** (see red flag 9) | P1.3 |
| windows-sys | https://github.com/microsoft/windows-rs | MIT OR Apache-2.0 | 0.101.0 | small | **DEP** (Job Object for tree kill) | P1.3 |
| reqwest / tokio | https://github.com/seanmonstar/reqwest · https://github.com/tokio-rs/tokio | MIT OR Apache-2.0 / MIT | 0.13.5 / 1.54.1 | — | **DEP** (health wait) | P1.3 |
| keyring (Python) | https://github.com/jaraco/keyring | MIT (`pyproject.toml` `license = "MIT"`; no LICENSE file at repo root) | 25.7.0 (already pinned) | 0.1 MB | **DEP** (in use) | — |
| Alembic | https://github.com/sqlalchemy/alembic | MIT (LICENSE) | 1.20.1 (already pinned) | 2.1 MB | **DEP** (in use) | — |
| psutil | https://github.com/giampaolo/psutil | BSD-3-Clause (LICENSE) | 7.2.2 | 0.5 MB | **DEP** | P1.8 |
| watchdog | https://github.com/gorakhargosh/watchdog | Apache-2.0 (LICENSE) | 7.1.1 | 0.3 MB | **DEP** | P4.1 |
| markitdown (`[pdf,docx,pptx,xlsx]` extras only) | https://github.com/microsoft/markitdown | MIT (LICENSE) | 0.1.9 | 0.1 MB + extras; core pulls `magika` (Apache-2.0) → `onnxruntime` (MIT, ~28 MB) | **DEP** (never `[all]`: pulls Azure SDKs, audio, YouTube) | P4.2 |
| ↳ pdfminer.six / pdfplumber / mammoth / python-pptx / openpyxl | PyPI | MIT / MIT / BSD-2-Clause / MIT / MIT (PyPI metadata) | 20260107 / 0.11.11 / 1.13.0 / 1.0.2 / 3.1.5 | — | **DEP** (via markitdown extras) | P4.2 |
| Docling | https://github.com/docling-project/docling | MIT (LICENSE) | 2.155.0 | `docling-slim[standard]` pulls `torch`, OCR models | **NO** for the bundled build (size); optional later | P4.2 |
| sentence-transformers | https://github.com/huggingface/sentence-transformers | Apache-2.0 (LICENSE) | 6.3.0 | pulls `torch` + `transformers` | **NO** for the bundled build (size) | P4.3 |
| Ollama | https://github.com/ollama/ollama | MIT (LICENSE) | v0.40.19 | user-installed | **DEP** (external runtime: local models + `nomic-embed-text` embeddings; not bundled) | P0.5, P4.3 |
| ollama (Python client) | https://pypi.org/project/ollama/ | MIT (PyPI) | 0.6.4 | 0.1 MB | Optional (our providers call HTTP directly) | P0.5 |
| fastembed | https://github.com/qdrant/fastembed | Apache-2.0 (LICENSE) | 0.9.1 | 0.2 MB + `onnxruntime` | Candidate: bundled small embedding model without torch, if Ollama is absent | P4.3 |
| sqlite-vec | https://github.com/asg017/sqlite-vec | Apache-2.0 OR MIT (LICENSE-APACHE) | 0.1.9 (pre-1.0) | 0.3 MB | Candidate for vectors in `search.db` (brute-force numpy is fine below ~50k chunks) | P4.3 |
| pywin32 | https://github.com/mhammond/pywin32 | BSD-3-style (`win32/License.txt`); PyPI says PSF | 312 (2026-06-04) | 7 MB wheel | **DEP** (Windows only; red flag 5) | P2.5, P3.4 |
| mcp (official Python SDK) | https://github.com/modelcontextprotocol/python-sdk | MIT (LICENSE) | 2.3.0 | 4.2 MB wheel; deps mostly already ours (starlette, uvicorn, pydantic, anyio, httpx2, opentelemetry-api, truststore, PyJWT) + the new ones below. Resolves against `requirements.txt` with **no version changes** to existing pins (P0.4b) | **DEP** (MCP client for the runner; also the server side for built-in extensions) | P2.2, P2.4 |
| ↳ new transitive deps of mcp 2.3.0 (P0.4b) | PyPI (`pip show` / `pip-licenses`, license files in the wheel) | mcp-types MIT · jsonschema MIT · jsonschema-specifications MIT · referencing MIT · rpds-py MIT · sse-starlette BSD-3-Clause · pywin32 BSD-3-style (Windows only, red flag 5) | 2.3.0 · 4.26.0 · 2025.9.1 · 0.37.0 · 2026.9.1 · 3.7.1 · 312 | ~3 MB installed (+ pywin32 ~20 MB installed, ~7 MB wheel) | **DEP** (via mcp); all permissive except `adodbapi` inside pywin32 (LGPL-2.1, excluded) | P2.2 |
| uv (`uv.exe` in the installer) | https://github.com/astral-sh/uv | Apache-2.0 OR MIT (LICENSE-APACHE, PyPI) | 0.13.11 | ~20 MB | **DEP** (bundled binary, FINAL_PLAN §4) | P1.9, P2.2 |
| PyInstaller | https://github.com/pyinstaller/pyinstaller | GPL-2.0+ with Bootloader Exception (COPYING.txt) | 6.22.3 | build-time only | **DEP (build tool only)**, red flag 4 | P1.4 |
| cryptography | https://github.com/pyca/cryptography | Apache-2.0 OR BSD-3-Clause (PyPI) | 51.0.1 (already pinned) | 5.5 MB | **DEP** (in use; Ed25519) | P3.2 |
| faster-whisper | https://github.com/SYSTRAN/faster-whisper | MIT (LICENSE) | 1.2.1 | 1.1 MB + `ctranslate2` (MIT) + models | **DEP** (when Voice is scheduled) | v1.1 |
| ray-menu (npm) | https://github.com/agmmnn/ray-menu | MIT (LICENSE, npm) | 0.1.6 (pre-1.0) | 369 kB | **DEP candidate** (radial menu UI; pin exactly, check maintenance in SPEC-P6.1) | P6.1 |
| @tanstack/react-query / @tanstack/react-virtual | https://github.com/TanStack/query · https://github.com/TanStack/virtual | MIT (npm) | 5.108.5 / 3.14.31 | 1.8 MB / 65 kB | **DEP** (RULEBOOK §5 caching; virtualized lists) | P1.2, P4.5 |

## 3. ADAPT / REF projects

| Name | URL | License (source) | Latest / activity | Verdict | Step |
|---|---|---|---|---|---|
| radialsan | https://github.com/uboar/radialsan | MIT (LICENSE) | Tauri v2 + Svelte radial launcher; last push 2026-05-14, 0 ★ | **REF** (cursor-positioned overlay window, hotkey → menu) | P6.1 |
| Tauri v2 Python sidecar example | https://github.com/dieharders/example-tauri-v2-python-server-sidecar | Apache-2.0 (LICENSE) | 126 ★, last push 2025-08-02 | **REF** (PyInstaller sidecar + `externalBin` wiring) | P1.3, P1.4 |
| vue-tauri-fastapi-sidecar-template | https://github.com/AlanSynn/vue-tauri-fastapi-sidecar-template | Apache-2.0 (LICENSE) | 17 ★, active 2026-12-01 | **REF** | P1.3, P1.4 |
| tauri-python-sidecar (Windows, supervised restart with back-off) | https://github.com/matshoppenbrouwers/tauri-python-sidecar | MIT (LICENSE) | 0 ★, 2026-11-22 | **REF** (restart/back-off on Windows) | P1.3 |
| DeskSearch | https://github.com/wshuai190/desksearch | MIT (LICENSE) | Python, 4 ★, last push 2026-03-28 | **REF**, not DEP (small, low adoption, inactive since March; FINAL_PLAN §6.3 asked to evaluate it first: rejected as a dependency) | P4.1–P4.3 |
| Kensaku | https://github.com/yjid/kensaku | MIT (LICENSE) | Rust, 1,978 ★, active 2026-11-30 | **REF** (local launcher: OCR, semantic search, MCP access; UX and index design) | P4.x |
| ccusage | https://github.com/ccusage/ccusage | MIT (LICENSE, npm) | 20.1.2 | **REF** (Claude Code JSONL parsing; we already ship our own) | P2.4 |
| TokenSense | https://github.com/SahilSelokar/Tokensense | MIT (LICENSE) | 10 ★ | **REF** (cost observability/routing ideas). Several unrelated repos share the name: this is the best match, not confirmed | v1.1 Optimizer |
| ActivityWatch (`activitywatch`, `aw-server-rust`, `aw-watcher-window`, `aw-client`) | https://github.com/ActivityWatch/activitywatch | MPL-2.0 (LICENSE / LICENSE.txt in each repo) | v0.14.3; `aw-client` 0.5.15 | **REF**; optional data source via `aw-client` (MPL-2.0 is allowed; file-level copyleft: modified MPL files must stay MPL) | P6.4 |
| Atticus | https://github.com/SaarthurR/atticus-mac | MIT (LICENSE) | 907 ★, macOS voice assistant | **REF** (voice hotkey UX). Best match for FINAL_PLAN §1 "Atticus", not confirmed | v1.1 Voice |
| MailPilot AI | (no licensed repo found) | **unverifiable** | — | **REF ideas only**, red flag 7 | P5.2 |
| LiteLLM pricing JSON | https://github.com/BerriAI/litellm | MIT except `litellm/enterprise/` | 1.111.1 | **REF** (pricing cross-check only), red flag 6 | P2.4 |

## 4. Not in §9 but used by planned steps (verify in that step)

- **NSIS 3.13** (Tauri's Windows installer backend, downloaded by `tauri build`): [upstream license](https://nsis.sourceforge.io/License)
  says the main code uses zlib/libpng; its LZMA module uses Common Public License 1.0 with a linking exception.
  Tauri's generated installer uses LZMA. Neither license is on RULEBOOK §6's explicit allow-list; owner license review
  is needed before release. Do not infer approval from the exception.
- **P4.2 Office parsing:** the `lxml==6.2.1` wheel's `LICENSES.txt` reports bundled iconv (LGPL-2.1), so neither
  it nor its dependent `python-docx` / `python-pptx` may be added under RULEBOOK §6. `openpyxl==3.1.5` is MIT but
  its `et-xmlfile==2.0.0` dependency includes Python-standard-library code under the Python license
  (`LICENCE.python` in the source archive), which is outside the explicit allow-list. Do not add these unreviewed.
- **Windows Job Objects**: Win32 API through `windows-sys` (Rust) and `ctypes` (Python, `app/search/extract/isolation.py`). No extra library.

## Updating this file

Add a row **before** you add a dependency or port a file, with the license checked at the source. When a ported file
lands, list it in [`NOTICE`](../NOTICE) in the same commit. Mark rows obsolete instead of deleting them.
