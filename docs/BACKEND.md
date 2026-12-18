# Backend (`backend/`)

FastAPI + LangGraph, Python 3.11+ (tested on 3.13; the desktop sidecar ships on 3.11, D-43). Entry point: `uvicorn app.main:app --port 10000`, or `orbavel serve` after `pip install -e .` (package metadata, the `orbavel` command and the ruff config are in `pyproject.toml`; runtime pins stay in `requirements.txt`).

## File map

### `app/`
| File | Responsibility |
|---|---|
| `cli.py` | The `orbavel` command: `--version`, `serve [--host 127.0.0.1] [--port] [--reload] [--handshake] [--exit-with-parent]` (the last two make it the desktop shell's sidecar, SPEC-P1.3; no access log then), `token`, `keys`, `usage [--period] [--by] [--json]` (desktop mode: migrates and reads the local database directly, creates the local user if needed, no server required), `doctor [--json]` (SPEC-P7.3), `wipe [--yes] [--dry-run]` (SPEC-P7.2), `ext-keygen` / `ext-sign` (SPEC-P3.2), internal `code-run <script>` (what the sandbox starts in the frozen app, `runpy` only, SPEC-P3.4). Later: `init` |
| `wipe.py` | `orbavel wipe` (SPEC-P7.2): `plan(platform, extensions)` → `WipePlan(homes, shell_dirs, secrets)` (core keychain names + each extension's declared secrets, computed before deleting); `execute()` moves every data folder (old product names too) aside first (`AppRunning` while the app holds a file, nothing changed), deletes keychain entries by name, removes the folders, then `Platform.remove_code_sandbox()` (SPEC-P7.2b) → `WipeReport(removed, failed)` |
| `doctor.py` | `orbavel doctor` (SPEC-P7.3): `CheckResult`, `DoctorEnv` (injected platform, paths, probes; `default_env()` reads env + `config.toml` defaults, never `app.core.config`), 11 checks in `CHECKS` (python, data folder, data folder name (after the rename), config, keychain, AI keys, databases, migrations, Ollama on loopback only, extensions, OS features), `run_checks` (parallel, a crash or timeout fails only that check), `render_text` / `as_json` (home shown as `~`), `exit_code` |
| `main.py` | Creates the app, CORS, includes routers, `GET /health` (liveness for the desktop shell). Lifespan: `init_db()`, opens the checkpointer and `background_jobs()` (`app.state.background`: scheduler + collectors, or None when `SCHEDULER_ENABLED` is off), builds `app.state.graph` (None → chat endpoints return 503) |

### `app/core/` — cross-cutting
| File | Responsibility |
|---|---|
| `brand.py` | The product name in one place (D-31): `NAME`, `DISPLAY_NAME`, `ENV_PREFIX`, `HOME_DIRNAME`, `KEYCHAIN_SERVICE`, `APP_IDENTIFIER`, `env_names()`; `LEGACY_*` = the names before the rename, read or deleted but never written (SPEC-P7.4); `FIRST_PARTY_PUBLISHER` = the extension signing identity, not the product name. Stored ids (`agentos_new:`, `ai_usage.source`, `local@agentos.desktop`) are deliberately not derived from it |
| `usage_sources.py` | Orbavel glue for `app/usage`: `sync_agentos()` copies new `turn_metrics` rows into `ai_usage` (source `agentos`, a stored value); `claude_code_enabled()` (desktop mode only, D-28); `refresh()` (sync + Claude Code import, commit; a race on the unique key is rolled back harmlessly); `summary()` / `format_text()` with this app's timezone, budgets and labels; `waste_summary()` / `format_waste_text()`. Used by `routers/usage.py` and `orbavel usage [--waste]` |
| `usage_jobs.py` | `usage_refresh_job()`: scheduler job `usage-refresh` (600 s, desktop): `refresh()` for the local user, in a thread (SPEC-P2.4) |
| `local_user.py` | `local_user_id(session)`: the desktop-mode local user outside requests (CLI, jobs, extension context), created on first use |
| `extension_context.py` | `build_context()`: the non-secret JSON for core-runtime built-ins (D-46) |
| `search_understanding.py` | `SearchUnderstanding(ask)`: plain-language search (SPEC-P4.4, D-55): `nlq.parse_rules` always, the model (`llm.ask_json`) only with `use_model` and a key, its checked answer cached 10 min; failures keep the rules |
| `file_search.py` | `FileSearch` / `open_file_search(platform)`: `search.db` over every fixed drive (registered once), `IndexWatcher` live updates, a first scan when empty (cancelled on shutdown), `search.rescan` job (6 h, full weekly); `search()`, `status()` (desktop + scheduler, SPEC-P4.5) |
| `search_paths.py` | `SEARCH_DB`, `CONTENT_DB`, `search_db_path()`, `content_db_path()`: shared by the core and the extension context |
| `content_search.py` | `ContentSearch` / `open_content_search(platform)`: `content.db`, `ExtractionPool` (1 worker), `OllamaEmbedder`; `search()`, `index_now()`, scheduler job `content-index` (30 min) over `search_folders` (desktop + scheduler, SPEC-P4.3) |
| `calendar_agenda.py` | Calendar agenda (SPEC-P5.4a): `parse_events(items, tz)` (Google items → `AgendaEvent`; skips cancelled/declined; all-day and transparent are not busy), `free_slots(events, start, end, min_minutes)`, `CalendarAgenda(fetch, timezone, clock).agenda(user_id, today|tomorrow)` (09:00-18:00, today from now rounded up to 5 min), `google_fetch` (primary calendar, single events). No config import |
| `mail_digest.py` | Mail (SPEC-P5.2a): `parse_message` (Gmail metadata → `MailMessage`), `classify(labels)` (spam / promo / important / fyi from Gmail labels), `is_uncategorised(labels)`, `MailDigest(fetch, clock, cache).digest(user_id, hours)` (counts, newest 50, spam not listed, subject + snippet through `redact_message`, snippets HTML-unescaped (`gmail_metadata.snippet_text`), `source` per item, cached 60 s) and `.codes(user_id, minutes=15)` (OTP card only: keyword needed, newest 3, expires 10 min after arrival), `gmail_fetch` (list + batched metadata get). No config import |
| `gmail_metadata.py` | `get_metadata(service, ids, headers)`: Gmail batch API, one HTTP request per 25 messages, order kept; requests Gmail rate-limits (429 / 403 `rateLimitExceeded`, common when Brief, Mail and Watches read at once) are retried after 0.5 / 1 / 2 s, any other failure is raised (30 messages: 17 s one by one → 0.5 s). Used by `mail_digest`, `watch_gmail` and the `search_emails` tool |
| `mail_triage.py` | Mail triage (SPEC-P5.2b): `MailTriage(ask, cache).triage(user_id, digest)`: one JSON-mode call per digest (`SYSTEM_PROMPT`, `build_prompt` numbers items, `decide` for `fallback` items), `parse_reply` keeps only decide numbers and caps + re-redacts the summary; failures → `triaged: false` (not cached); results cached 15 min per unchanged inbox. Input is the redacted digest only. No config import |
| `ttl_cache.py` | `TtlCache(ttl_s, max_items, clock)`: in-memory `get` / `put` with expiry and oldest-first eviction (mail digest 60 s, triage 15 min, Morning Brief) |
| `watches.py` | Watches, pure (SPEC-P5.3): `MatchRules` + `match` (thread → domain incl. subdomains → company word), `InboundMessage`, `ReplyClassifier(ask)` (interview / assignment / rejection / other on redacted text; failure → other), `priority`, `SentMessage` + `suggestions` (keywords, thread only), `SHARED_MAIL_DOMAINS`, `WATCHING`, `FOLLOWUP_AFTER` (7 days). No config import |
| `watch_store.py` | `WatchStore(sessions, clock)`: watches (list / watching / get / create / set_state / touch / thread_ids) and the Gmail history cursor, all scoped by `user_id`; `watch_view`, `since_of` |
| `notification_store.py` | `NotificationStore(sessions, clock)`: `add`, `unread`, `recent`, `mark_read`, `mark_all_read` (in-app notifications, SPEC-P5.3), scoped by `user_id` |
| `watch_gmail.py` | `GmailWatchApi`: `current_history_id`, `inbound_since` (`history.list` messageAdded on INBOX, ≤ 5 pages / 50 messages, `HistoryExpired` on 404), `sent_messages`, `answered_threads`, `create_draft` (never sends) |
| `watch_service.py` | `WatchService`: `poll` (no Gmail when nothing is watched; first run / expired cursor start from now; replies after the watch's start → `replied` + event + notification; 7 quiet days → `followup_due` + one notification), `list`, `create`, `stop`, `suggest`, `dismiss`, `followup_draft` |
| `morning_brief.py` | `MorningBrief(sources, stream, clock, budget_s)` (SPEC-P6.5): `card(user_id)` runs each `BriefSource` in a thread within `CARD_BUDGET_S` (2 s), late ones `pending` and finished in the background (in-flight work shared), ok sections cached per user and day, errors not cached; `refresh`; `summary(user_id, card)` streams the written brief over ok sections only plus the local `time` / `part_of_day()` (codes redacted, untrusted-data rule), cached per part of day + card fingerprint; `SourceUnavailable(status)` |
| `brief_sources.py` | Brief adapters over existing services: `CalendarSource` (today, ≤ 8 events, next free slot), `MailSource` (redacted digest, ≤ 5 important), `UsageSource` (today + week, budget status), `HealthSource` (`level` + ≤ 3 warnings), `WatchesSource` (replies in 48 h, follow-ups due) |
| `brief_jobs.py` | `build_brief(health_report)` (wires the sources), `brief-warm` job (15 min + 60 s jitter: refreshes the local user's card so the first open is a cache hit) |
| `watch_jobs.py` | `watch-poll` job (300 s + 30 s jitter, desktop + scheduler, local user; Google not connected → skipped); process-wide `watch_service()` / `notification_store()` |
| `app_usage_sources.py` | `PlatformSampler` (adapts `app.platform` to `AppSampler`), `title_key(data_dir)` (`app-usage.key`, 32 random bytes, created once), `app_usage_collector(platform)` (None where unsupported), `AppUsageSources(store, timezone).summary(day|week)`. Never imports config (runs in the `app-usage` extension too, SPEC-P6.4) |
| `health_sources.py` | `HealthSources(store, platform).report()`: last 30 min of collector data + OS facts (cached 10 min) → `app.health.build_report`. Never imports config (runs in the Health extension too, SPEC-P2.5) |
| `pricing.py` | Re-exports `app/usage/pricing.py` (prices live in the usage package, D-33) |
| `config.py` | **Every** environment variable, parsed once. Import `from app.core import config` |
| `fast_commands.py` | `FastCommands(platform)` (SPEC-P6.3): Start Menu + Store app catalog, `warm()` at app start in the background, cached 10 min (a stale list answers while one background refresh runs), `parse(text)`, `open_app(id)` (catalog ids only → `platform.open_packaged_app` / `open_path`; `KeyError` unknown, `AppsUnsupported`) |
| `google_desktop_auth.py` | Desktop Google sign-in (SPEC-P5.1b): `DesktopSignIn(make_flow, clock)`: `start(user_id, redirect_uri)` (32-byte state, PKCE S256, `access_type=offline`, at most 5 pending, 10 min) and `finish(state, code)` (single use; `SignInExpired`) → `(user_id, token info)`; `google_flow_factory` (installed-app client) |
| `google_tokens.py` | Google token storage (SPEC-P5.1): `GoogleTokenStore` (`load`, `save`, `delete`, `exists`), `DatabaseTokenStore` (server: Fernet rows in `user_tokens`), `KeychainTokenStore` (desktop: `google_token.<user id>`, user fields only, length-capped for Windows, migrates old rows), `token_store()` per mode |
| `security.py` | bcrypt hashing, JWT create/decode (random secret if `JWT_SECRET_KEY` unset), Fernet encrypt/decrypt for Google tokens |
| `deps.py` | `get_db`, `get_current_user` → `CurrentUser(id: str, email)`. The only source of user identity In desktop mode the local token (not a JWT) resolves to the one local user. `get_extension_caller` → `ExtensionCaller(extension, user)`: the extension host API's identity (D-48: `X-Extension-Token` → extension → local user) |
| `settings_store.py` | Desktop settings (SPEC-P1.6): `SETTINGS` registry (one entry per setting: parser, env name or `[app]` table), `values` / `effective` / `update` (validated, atomic write, unknown keys kept, `restart_required`), `first_run_complete`, minimal `toml_dumps` (refuses secret-looking keys), keychain `key_status` / `set_key` / `delete_key` via an injected platform |
| `sidecar.py` | Desktop shell sidecar (SPEC-P1.3): `handshake_line(port, token)` (the one stdout JSON line the shell waits for) and `watch_parent(stream, request_shutdown)` (stdin EOF → graceful uvicorn shutdown, hard exit after 5 s; on Windows EOF is polled with `PeekNamedPipe` every 0.25 s, never a blocking read: see GOTCHAS) |
| `desktop.py` | Desktop mode (`ORBAVEL_MODE=desktop`): `adopt_legacy_home()` (moves an old-named data folder, SPEC-P7.4), then `apply()` (config.toml defaults, SQLite default, keychain secrets → environment; called by `config.py`), `local_token()`, `token_matches()`, `host_allowed()`, `PROVIDERS` for `orbavel keys` |
| `hitl.py` | `classify_approval(text)` (chat reply → CONFIRM/REJECT/None) and `resolve_approval(resume_value)` (used inside tools) |
| `pricing.py` + `pricing.json` | Model list prices (USD per 1M tokens, source + check date); `call_cost(model, input, output, cache_read, cache_write)` → USD or `None` for unpriced models; `usage_parts(usage_metadata)` |

### `app/db/`
| File | Responsibility |
|---|---|
| `models.py` | SQLAlchemy models: `User`, `EpisodicLog`, `UserToken` |
| `postgres.py` | Normalises `DATABASE_URL` into async (asyncpg), sync (psycopg3) and libpq URLs; SSL except for localhost; SQLite supported for tests. `init_db()` enables pgvector (separate transaction, sets `PGVECTOR_AVAILABLE`), then applies Alembic migrations. `log_episodic_event()` |
| `migrate.py` | `migrate(connection)`: adopts a pre-Alembic database at baseline `0001`, then `alembic upgrade head` (called by `init_db()`) |
| `migrations/` | Alembic: `env.py` (own tables only, `render_as_batch=True`), `baseline.py` (schema of `0001`), `versions/`. CLI config: `backend/alembic.ini` |
| `sqlite_tuning.py` | Settings for every SQLite connection (SPEC-P0.3): `install(engine)` on the `connect` event (WAL, `synchronous=NORMAL`, `busy_timeout=5000`, `foreign_keys=ON`, `temp_store=MEMORY`), `tune_aiosqlite(conn)` for the checkpointer, `optimize_async` / `optimize_aiosqlite` (`PRAGMA optimize` on shutdown). Standard library + SQLAlchemy only, so collectors and search can reuse it |
| `vector_store.py` | Lazy long-term memory store (FastEmbed `bge-small-en-v1.5`): PGVector on Postgres, `LocalVectorStore` (`memory_chunks` + numpy cosine, per user) on SQLite. `add_to_memory(text, user_id)` / `search_memory(query, user_id)`; always filtered by user; raise on failure; the model lives in `EMBEDDING_CACHE_DIR`; `warm_up()` loads the store ahead of a write and never raises |

### `app/ai/`
| File | Responsibility |
|---|---|
| `llm.py` | `get_llm()`, `get_vision_llm()`, `get_json_llm()` (JSON mode + fallbacks; the router uses it), `ask_json(system, user)` (one JSON call outside the agents, SPEC-P5.2b), `stream_text(system, user)` (plain text chunks outside the agents, SPEC-P6.5), `now_context()` (date/timezone line for prompts), `context_window()` (safe history tail), `AgentContext` (`create_agent` middleware: system prompt + history window for every worker model call) |
| `llm_wrapper.py` | `FallbackLLMWrapper`: converts tool calls that small Llama models print as JSON text into real tool calls (only for names of tools bound to that model) |
| `checkpointer.py` | `open_checkpointer()` → AsyncPostgresSaver / AsyncRedisSaver / AsyncSqliteSaver (`<name>.checkpoints.db`) / MemorySaver, with fallback to memory |
| `redaction.py` | `redact_message(subject, text)` (each redacted with the other as context: use it for any email), `redact_codes(text, context="")`: replaces OTP-like codes (4–8 digits near "OTP", "code", "verification", …) with `[REDACTED_CODE]` before email text reaches a model; `find_codes(text, context)` returns the same matches (one definition of a code, shared `_near_keyword`) for the OTP card only |
| `agents/supervisor.py` | `build_supervisor_graph(checkpointer, llm=None, worker_llm=None)`, router prompt, hop limit, `MEMBERS` |
| `agents/*_agent.py` | `build_<name>_agent(llm=None)` → `create_agent` with tools + `AgentContext` middleware |
| `tools/__init__.py` | `web_search_tool` (Tavily, lazy), `remember_fact` (approval), `recall_fact` (user-scoped), re-exports calculator/weather |
| `tools/gmail.py` | `search_emails`, `read_email_content` (both redact one-time codes in subject/snippet/body), `get_my_email_address` (the connected account, for "email me"), `draft_email`, `send_email` (**interrupt**), `extract_body()` |
| `tools/calendar_tools.py` | `check_calendar_availability`, `create_calendar_event` (**interrupt**) |
| `tools/google_auth.py` | Loads/refreshes a user's Google credentials through `core/google_tokens.token_store()`; `gmail_service`, `calendar_service`, `is_connected`, `user_id_from(config)` |
| `tools/code_interpreter.py` | `python_code_interpreter` — disabled unless `ENABLE_CODE_INTERPRETER`; approval of the exact code. Server: no secrets in env, rlimits incl. process count, capped output files, process-group kill. Desktop: only through `Platform.run_sandboxed`, `NO_SANDBOX` text when unsupported (SPEC-P3.4) |
| `tools/sandbox_runtime.py` | `sandbox_command(script, runtime_root)` → argv + folders the sandbox must read: frozen `orbaveld code-run`, checkout a stdlib-only Python copy under `<data dir>/sandbox-runtime/pythonX.Y` (made once, `.complete` marker) |
| `tools/vision.py` | `analyze_image(file_name)` — only files in `UPLOAD_DIR/<user_id>/`; `describe_image_bytes()` sends `shrink_image()`'s copy (longest side ≤ 1568 px, JPEG q85 or PNG with transparency, EXIF-upright; small images unchanged); the vision model gives up after 2 retries / 30 s (`llm.get_vision_llm`) |
| `tools/calculator.py` | AST-based safe arithmetic with exponent/magnitude caps |
| `tools/weather.py` | wttr.in current weather |

### `app/extensions/` — extension manifests, discovery and runtime (FINAL_PLAN §5, [EXTENSIONS.md](EXTENSIONS.md))
May import only `app.platform`, `app.core.brand`, the standard library, pydantic and the MCP SDK (`mcp`, `anyio`;
imported lazily) — no `app.ai`, `app.db`, routers. Exceptions, enforced per file by `tests/test_extension_manifest.py`:
`gateway.py` imports `langgraph.types.interrupt` and `app.core.hitl.resolve_approval`; `output_filter.py` imports
`app.ai.redaction`; `signing.py` uses `cryptography`, `registry.py` (lazily) and `host_client.py` `httpx`.

| File | Responsibility |
|---|---|
| `manifest.py` | Pydantic v2 schema of `manifest.json` (`extra="forbid"`, frozen): `ExtensionManifest`, `Permission` (closed enum), `CoreRange.accepts()`, `RequiredSecret` (names only), `PythonServer` / `ExecutableServer`, `UiEntry`, `SemVer` (semver §11 ordering); derived `full_trust`. Imports nothing from the app |
| `loader.py` | `discover(roots, core_version=, cache=)` → `DiscoveryResult(extensions, problems)`: folder = id, core range, referenced files exist inside the folder, duplicates (first root wins, built-ins first), one bad extension never hides the others. `default_roots(builtin_dir)`, `user_extensions_dir()` (via `app.platform`), `current_core_version()`, `ManifestCache` (by path + mtime + size). Pure: no processes, no network |
| `envs.py` | `default_uv()` (bundled next to the frozen `orbaveld`, else PATH); `EnvManager(uv=, venvs_root=, run=).ensure(ext)` → the venv python (`None` for executables): `uv venv --clear` + `uv pip install -r`, skipped while the sha256 marker matches `requirements.txt`; one lock per venv. `run_command` (minimal env, bounded output, kill on timeout), `EnvError` |
| `runner.py` | `McpRunner(launch)`: one stdio MCP connection via the official SDK — `start()` (spawn + initialize + tools/list, 20 s), `call_tool(..., timeout_s=)`, `wait_exited()`, `stop()` (SDK: close stdin, 2 s, kill the process tree), `stderr_tail()` (bounded `StderrTail`). `build_launch` / `child_env`: allow-listed env + declared secrets only (never the AI key), cwd = extension folder. Own value types `ToolInfo`, `ToolResult` |
| `supervisor.py` | `Supervisor(envs, secrets, runner_factory, options)`: start/start_all (≤ 4 in parallel)/stop/stop_all/restart, `status`/`statuses` (`ExtensionState` + last error + stderr tail), `tools()` by extension id, `call_tool`. Crash → back-off restart (`BackoffPolicy`), gives up after 5 restarts in 5 min; per-extension locks, so one extension never affects another. No approval/redaction decisions (P2.3) |
| `gateway.py` | `Gateway(supervisor, lookup).call(ext_id, tool, args)` → `GatewayOutcome(approved, result)`: running tool + bounded JSON args, `interrupt()` with a full preview unless `needs_approval()` is false (built-in, not full trust, declared read-only: D-45), edit = `arguments_json` only, safe `GatewayError`s, filtered result, accounting |
| `output_filter.py` | `filter_result(ToolResult)`: OTP redaction of every string with result-wide code context, non-text/binary omitted, bounded |
| `usage.py` | `UsageLedger`: per-extension calls, approvals, denials, tool errors, failures, time spent (no content) |
| `host_api.py` | SPEC-P5.4b / D-48: `HostTokens` (`issue` per start, `resolve` by SHA-256, `revoke`), `HostAccess(tokens, base_url)`, `host_env(access, ext)` (URL + token only for `MEDIATED` permissions: gmail, calendar, notifications); env names `HOST_URL_ENV` / `HOST_TOKEN_ENV`, header `TOKEN_HEADER`. The supervisor (`SupervisorOptions.host`) adds the env at launch and revokes on stop/crash |
| `host_client.py` | Extension side of the host API (SPEC-P5.4b): `HostClient.from_env()` (URL + token from the env, httpx, 15 s), `get(path, params)`; `HostUnavailable` with plain messages. Used by the `calendar` and `mail` built-ins; never imports config |
| `permissions.py` | SPEC-P3.1: `PERMISSION_INFO` + `describe()` (shown), `require()` / `PermissionDenied` (core-mediated checks), `KeychainSecrets` (declared secrets from `ext.<id>.<NAME>` keychain entries; set / delete / is_set), `secret_key()` |
| `signing.py` | Release signing (SPEC-P3.2, D-47): `ReleaseStatement`, `TrustedKeys` (from the shipped `trusted_keys.json`), `verify_statement()`, `verify_release()` (signature, then sha256), publisher tooling `generate_keypair()`, `sign_statement()`; CLI `ext-keygen` / `ext-sign` |
| `views.py` | `ExtensionView` + `build_view()`: what the Extensions page shows per extension; `problem_dict()` (folder name only); `registry_entry_dict()` (install prompt) |
| `registry.py` | SPEC-P3.3: `RegistryEntry` / `RegistryIndex.parse()` (format 1, bad entries skipped), `RegistryClient(url, fetcher).index(refresh=)` (10 min cache) / `.download()`, `HttpxFetcher` (https only, also after redirects, capped bodies), `safe_url()` |
| `archive.py` | SPEC-P3.3: `safe_extract(zip, dest, limits)` (no traversal / drive / `\\` / symlinks / duplicates / `.venv`, bounded entries, size, ratio), `remove_tree()` (read-only files too) |
| `installer.py` | SPEC-P3.3: `ExtensionInstaller(InstallerDeps, HostControl)`: `install` / `update` / `uninstall` (stage in `.staging-*`, verify with shipped keys, approved permissions only (D-49), env, swap with rollback via `.trash-*`, delete secrets); `InstallError(kind)`; `default_installer(host, url)` |
| `host.py` | `open_extension_host(roots, core_context=, disabled=, host_access=)`: discovery, `reload()` / `load(id)` / `unload(id)` / `installed(id)` for the installer (SPEC-P3.3), `start_all` on first use (`ensure_started`), `stop_all` on exit; `ExtensionHost.gateway`, `running()` (enabled extensions with tools), `statuses()`; Extensions page ops `overview()`, `set_enabled()`, `restart()`, `logs()` (SPEC-P2.6); `default_builtin_dir()` (repo or frozen bundle); builds the `CoreLaunch` only when a built-in needs the core runtime |
| `core_runtime.py` | `CoreRuntime` (interpreter, frozen?, import root): `module_args()` (`-m` or `ext-run`), `python_path()`; `CONTEXT_ENV` (D-46) |

### `app/platform/` — every OS-specific call (vision §4.1.8, §4.2)
| File | Responsibility |
|---|---|
| `__init__.py` | `current()` → the `Platform` for this OS (cached); `for_os(sys_platform)` |
| `data_home.py` | Which data folder and database file to use after a product rename, and the one-time move (SPEC-P7.4) |
| `base.py` | `Platform`: `home_dir()` (`~/.orbavel`, or `~/.agentos` while it has not been moved), `adopt_legacy_home()` (the one-time move), `data_homes()` (every data folder, for `wipe`), `data_dir()`, `config_file()`, `ensure_dirs()`; OS keychain `get_secret` / `set_secret` / `delete_secret` (service `orbavel`, via `keyring`; entries of the old service `agentos` are read, copied forward and deleted too); `foreground_window()` → `ForegroundWindow(app, title)` and `idle_seconds()` (SPEC-P6.4); `shell_data_dirs()` (the shell's WebView folders, for `wipe`); `start_menu_shortcuts()`, `packaged_apps()`, `open_packaged_app(aumid)` (SPEC-P6.3); `open_url(url)` (SPEC-P5.1b; Windows `os.startfile`); `run_sandboxed(SandboxRun)` (SPEC-P3.4) and `remove_code_sandbox()` (SPEC-P7.2b); stubs for autostart, startup apps, OS updates, battery health. Anything not supported returns `Unsupported` (falsy), never raises |
| `windows.py` | `startup_apps()` (Run keys + Startup folders, minus Task-Manager-disabled entries) and `battery_health()` (`powercfg /batteryreport`, full-charge / design %); helpers `parse_battery_report`, `is_disabled_flag` (SPEC-P2.5); `shell_data_dirs()` (`%LOCALAPPDATA%` / `%APPDATA%` + `brand.APP_IDENTIFIER`); `start_menu_shortcuts()` (`.lnk` / `.url` in the user's then the machine's Start Menu); `packaged_apps()` (Store apps from `Get-StartApps`, `[]` on failure) and `open_packaged_app()` (`explorer.exe shell:AppsFolder\<id>`); `foreground_window()` (`GetForegroundWindow` + psutil process name) and `idle_seconds()` (`GetLastInputInfo`, tick wrap handled) (SPEC-P6.4); `run_sandboxed` → `win_sandbox` |
| `sandbox.py` | `SandboxRun` (argv, workdir, stdout / stderr files, timeout, readable dirs, memory / disk caps), `SandboxResult` (returncode, timed_out, disk_limit_hit), `SandboxError` (setup failed, user-safe text) |
| `win_sandbox.py` | Code sandbox (D-50, ctypes only): AppContainer profile `<brand.NAME>.code-sandbox` with no capabilities, scratch folder granted to the container SID, readable dirs granted to `ALL APPLICATION PACKAGES` once, Job Object (kill on close, 512 MiB, 4 processes, UI limits), `PROC_THREAD_ATTRIBUTE_HANDLE_LIST` with the two output handles, env from scratch, timeout / disk cap → `TerminateJobObject`; `create_profile` / `delete_profile` (existence via `GetAppContainerFolderPath`) |
| `macos.py` / `linux.py` | Per-OS subclasses (filled in v1.2 / v1.3). `tests/test_platform.py` fails if OS-specific modules (`winreg`, `win32*`, `AppKit`, `dbus`, …) are imported anywhere else in `app/` |

### `app/providers/` — LLM providers with fallback, backoff and a circuit breaker (vision §4.3, D-17, D-27)
Not wired into the agents yet: `app/ai/llm.py` still builds `ChatGroq` directly. Wiring follows the `create_agent` migration, with an eval run.

| File | Responsibility |
|---|---|
| `base.py` | `Provider` (builds chat models with SDK retries off, classifies errors into `ErrorKind`: transient / daily limit / quota (out of credit) / unavailable / auth / request); `ResilientChat`: tries candidates in order, retries transient errors (max 3 attempts, 1 s doubling with jitter, cap 30 s, `Retry-After` wins, a longer wait skips to the next candidate), never retries daily limits; `CircuitBreaker` per provider/model (opens after 3 failures or a daily limit, until the reset time or 60 s, then one half-open trial). Streaming falls back only before the first chunk. `bind_tools` / `bind` / `with_structured_output` keep the same rules and breaker |
| `openai_compat.py` | `OpenAICompatProvider`: any OpenAI-style API (base URL + key) via `ChatOpenAI` |
| `groq.py` | `GroqProvider`: thin wrapper; still builds `ChatGroq` (same client as today), parses Groq's TPM/RPM vs TPD/RPD limits and "try again in …" |
| `ollama.py` | `OllamaProvider`: Ollama's OpenAI-compatible endpoint (`localhost:11434/v1`), no key, no daily limit, 120 s timeout |
| `openai.py` | `OpenAIProvider`: thin wrapper (OpenAI base URL); sends no `temperature` (reasoning models reject it); `insufficient_quota` → QUOTA, "requests per day" → daily limit |
| `anthropic.py` | `AnthropicProvider` via `ChatAnthropic`: no sampling params (current Claude models reject them), `max_tokens` 16000, 120 s timeout; 429 → transient with `Retry-After` or the soonest `anthropic-ratelimit-*-reset`; "credit balance is too low" → QUOTA; 529 → transient |
| `messages.py` | Friendly texts: `notice_message` ("Groq (…) daily limit reached …, resets in 2 h 14 min. Using Ollama (…) until then.") and `exhausted_message` (reasons, soonest reset, how to add a provider) |

### `app/usage/` — AI usage tracker: a self-contained package (vision §6.2, D-6, D-28, D-33)
Imports only itself (relative), the standard library and SQLAlchemy (`tests/test_package_boundaries.py`); settings come
in as arguments. Published on its own after v1.0. Orbavel's glue is `app/core/usage_sources.py`.

| File | Responsibility |
|---|---|
| `models.py` | Its own `metadata` with `AIUsage` (`ai_usage`) and `AIUsageFile` (`ai_usage_files`); the app merges it via `app.db.models.all_metadata()` |
| `pricing.py` + `pricing.json` | Model list prices and `call_cost()` (cache reads at `cache_read` or the discount; 5-minute vs 1-hour cache writes); `usage_parts()` for LangChain usage metadata. `app/core/pricing.py` re-exports it |
| `store.py` | `upsert(session, user_id, source, rows)`: insert, or update a row with the same `external_id` when the new one has more tokens; `CLAUDE_CODE` source name |
| `claude_code.py` | `import_claude_code(session, user_id, root)`: reads `root/**/*.jsonl` (default `~/.claude/projects`) incrementally (bytes read per file in `ai_usage_files.bytes_read`, complete lines only, truncated files re-read without duplicates). Keeps model, tokens, timestamp, session id, project (`cwd`) and message id only; one row per API reply with its final counts; skips `<synthetic>` and API-error lines |
| `report.py` | `summary(session, user_id, period, by, now, *, timezone, budgets, source_labels)` (totals, breakdown, cache savings, linear forecast, budget status) and `format_text(data, empty_note)` |
| `waste.py` | Waste detector (D-35): `detect(session, user_id, start, end, source_labels, limit)` runs `bloated_context` (sessions resending > 100k tokens of context per request), `low_cache` (≥ 4k-token prompts with < 30% cache hits), `unused_cache_writes` (cache writes read back < 2×), `big_model_small_job` (≤ 30k in / ≤ 100 out on a model whose `pricing.json` entry names a `cheaper` one); each insight = detector, title, evidence, tokens and USD wasted (upper bound), fix |

### `app/fast/` — fast commands without AI: a self-contained package (FINAL_PLAN §2, D-33, SPEC-P6.3)
Standard library only. `math_expr.py`: `evaluate(text) -> MathAnswer | None` (`ast` allow-list, never `eval`; percent
forms, `^`, grouping commas; exponent ≤ 1000 and |result| ≤ 1e100). `apps.py`: `AppCatalog.from_paths(shortcuts, packaged)`
(Store apps as `(name, AppUserModelID)`, ids pattern-checked; uninstallers, help and manual links left out), `match()`
(exact > prefix > word prefix > substring), ids = sha256 of the path or AppUserModelID. `commands.py`: `parse(text, catalog) -> FastResult(math, apps)` (`open|launch|start|run <app>`). The app's
glue is `app/core/fast_commands.py`.

### `app/health/` — laptop health rules: a self-contained package (FINAL_PLAN §6.2, D-33, SPEC-P2.5)
Stdlib only. `rules.py`: `disks_full`, `ram_high` (15-min average), `cpu_hogs` (same process ≥ 25 % for ≥ 5 min), `startup_heavy` (> 8), `battery_worn` (< 80 %) → `Finding(rule, severity, title, evidence, fix)`; inputs are structural `Protocol`s. `report.py`: `HealthInputs` → `build_report()` (status, metrics, top processes, findings). Orbavel's glue is `app/core/health_sources.py`.

### `app/scheduler/` — the one core scheduler per process (SPEC-P1.8)
| File | Responsibility |
|---|---|
| `scheduler.py` | `Job` Protocol (`async run()`), `Scheduler(sleep=, uniform=)`: `register(name, job, interval_s, jitter_s)`, `start()`, `stop(timeout_s)`, `jobs()` → `JobState(runs, failures, skipped, is_running)`. First run after `uniform(0, jitter_s)`, then every `interval_s + uniform(0, jitter_s)`; each run in its own task, a tick during an active run is skipped, a raising job is logged and runs again next tick. No app imports |
| `lifespan.py` | `background_jobs(db_path=None, *, system=None, processes=None)` (used by `main.py` only when `SCHEDULER_ENABLED`): creates the sync engine for `<data dir>/collectors.db`, `sqlite_tuning.install()`, `CollectorsRuntime.open()`, registers its jobs, starts; on exit stops the scheduler, flushes, `PRAGMA optimize`, disposes. Yields `Background(scheduler, collectors)` |

### `app/collectors/` — host metrics: a self-contained package (FINAL_PLAN §3 rule 7, D-33, D-40)
Imports only itself, the standard library, SQLAlchemy, anyio and psutil (`tests/test_package_boundaries.py`). Owns
`collectors.db` (its own `metadata`, no Alembic); the app injects the tuned engine.

| File | Responsibility |
|---|---|
| `base.py` | `Collector` Protocol (`name`, `async collect() -> T | None`), `ScheduledJob(name, job, interval_s, jitter_s)` (what the host schedules) |
| `models.py` | Tables `system_samples`, `process_samples` and `app_usage` (`ts`, `end_ts`, `app`, `title_hash`; all indexed on `ts`, Unix seconds UTC); dataclasses `SystemSample`, `DiskUsage`, `ProcessSnapshot`, `ProcessUsage` |
| `system.py` | `SystemCollector` (CPU, RAM, fixed drives, battery) and `ProcessCollector` (top N by CPU ∪ top N by memory, CPU normalised to the machine). psutil injected or lazily imported, read in `anyio.to_thread`; the first call only primes the CPU counters (returns None) |
| `app_usage.py` | `AppUsageCollector(sampler, key)`: every 5 s, foreground app + keyed title hash (HMAC-SHA256, 16 hex) merged into `AppInterval`s; idle ≥ 5 min or no window closes the interval, intervals close after 5 min; `summarize(intervals, start, end, tz)` (screen time, top apps with share and sessions, per-day totals; SPEC-P6.4) |
| `writer.py` | `BatchPolicy(max_rows, max_age_s, max_buffered)`, `BatchWriter(sink, policy, clock)`: flush at N items or when the oldest is T s old; keeps items on failure (bounded, oldest dropped) |
| `store.py` | `CollectorStore(engine)`: writes serialised by one lock in a thread (`insert_system_samples`, `insert_process_snapshots`, `purge_older_than` in batches of 5,000, `optimize`); blocking reads `latest_system_sample`, `system_samples_between`, `latest_process_snapshot`, `process_snapshots_between` (half-open, oldest first); `insert_app_intervals`, `app_intervals_between` |
| `jobs.py` | `CollectorOptions`, `CollectJob`, `RetentionJob`, `CollectorsRuntime.open(engine, *, system, processes, options, app_usage=None)`: jobs `system.sample` (30 s), `system.processes` (5 min), `app.usage` (5 s, when given), `collectors.retention` (daily, 30 days); `aclose()` writes the open app interval, then flushes |

### `app/search/` — filename + path index of whole drives: a self-contained package (FINAL_PLAN §6.3, D-33, SPEC-P4.1)
Imports only itself and the standard library (`tests/test_package_boundaries.py`); the host injects the `search.db`
path, deny-list, clock and drive listing. Not wired into the app yet (P4.1b scheduler job + watchdog, P4.5 UI). Details:
[SEARCH.md](SEARCH.md).

| File | Responsibility |
|---|---|
| `index.py` | `FileIndex(db_path, *, deny, clock, scandir, batch_rows, flush_seconds, max_workers, query_cap, query_budget)`: roots CRUD (`add_root` / `roots` / `remove_root`), `scan(roots, full, progress, cancel)` (one thread per root, blocking), `rebuild()`, `query()`, `stats()`, `close()` (`PRAGMA optimize`). One scan at a time (`ScanBusy`) |
| `db.py` | `connect()` with the SPEC-000 pragmas (copied), `require_trigram()`, schema v1 (`roots`, `files`, `dir_state`, FTS5 trigram `files_fts` on names, external content + triggers), `migrate()` with a numbered migration hook, `wipe_files()` |
| `scanner.py` | `RootScanner`: iterative `os.scandir` walk, incremental by directory mtime (racy-safe), deny-list, no symlink/junction following + inode loop guard, errors counted not raised, cancellable; `ProgressTracker` / `Progress` |
| `writer.py` | `BatchWriter`: the single writer thread; bounded queue of ordered ops (upsert, delete path/subtree, dir/root done), commits every N rows or T seconds, failure surfaces in the producers |
| `query.py` | `search()`: tiers exact name → name prefix → name contains (FTS) → path contains (matching folders' subtrees), bm25 on capped rows only, recency tiebreak, time budget; `SearchResult` with highlights + snippet. Filters: ext list, `modified_after` / `modified_before`; no words + filters → newest-first `_listing` (own 0.25 s budget, SPEC-P4.4) |
| `nlq.py` | Plain-language queries (SPEC-P4.4): `TYPE_GROUPS`, `parse_rules(text, today)` → `SearchIntent` (types, extensions, one time range, name words), `model_prompt` / `from_model` (strict check of a model answer), `intent_dict` |
| `denylist.py` | `DenyList` (names, path globs, file patterns; `extended()`), `DEFAULT_DENYLIST`: FINAL_PLAN §6.3 secrets + system/noise folders |
| `results.py` | `file_result_dict()`, `content_hit_dict()`: one JSON shape for the API and the `search` extension (SPEC-P4.5) |
| `extract/` | Content extraction of chosen folders (P4.2), see SEARCH.md |
| `rank/` | Content index (`content.db`), Ollama embedder, BM25 + cosine + RRF hybrid search, bounded indexer (SPEC-P4.3); stdlib + numpy + httpx |
| `drives.py` | `discover_roots(list_drives=None)` (Windows fixed drives via `os.listdrives`/`GetLogicalDrives`, else `/`), `normalize_root()` |

### `app/routers/`
| File | Endpoints (all under `/api/v1`) |
|---|---|
| `auth.py` | `POST /auth/register`, `POST /auth/login`, `GET /auth/me` |
| `chat.py` | `POST /chat`, `POST /chat/stream`, `POST /chat/approve`, `GET/DELETE /chat/history/{thread_id}`. Helpers: `session_key`, `graph_config`, `thread_guard` (one run per thread → 409), `run_detached`, `pending_interrupts`, `resume_command`, `pause_payload`, `TokenGate`, `tool_failed`, `iter_events`, `run_turn`, `resolve_input` |
| `upload.py` | `POST /upload` (PDF/image → memory; images saved for the vision agent; the memory store warms up while the file is read) |
| `logs.py` | `GET /logs/{thread_id}` (+ legacy `/api/logs/{thread_id}`) |
| `system.py` | `GET /system/status` (real tool availability for the dashboard) |
| `settings.py` | Desktop settings (SPEC-P1.6, 404 in server mode): `GET/PATCH /api/v1/settings`, `POST /settings/first-run`, `PUT/DELETE /settings/keys/{provider}`; platform injected via `get_platform` |
| `search.py` | Search (desktop only, SPEC-P4.5): `GET /api/v1/search/files` (+ `exts` / `after` / `before`, SPEC-P4.4), `/understand` (`get_understanding` dependency), `/content`, `/status`, `POST /search/open` (open / reveal; never programs, never deny-listed paths; `get_denylist` dependency) |
| `extensions.py` | Extensions page (desktop only, SPEC-P2.6): `GET /api/v1/extensions`, `PUT /extensions/{id}/enabled`, `POST /extensions/{id}/restart`, `GET /extensions/{id}/logs`; on/off saved to `config.toml` before the host acts; registry list / install / update / uninstall (SPEC-P3.3, `get_installer`) |
| `fast.py` | Fast commands (desktop only, SPEC-P6.3): `POST /api/v1/fast/parse` `{text}` → math + app matches, `POST /fast/open-app` `{id}` → 204; `get_fast_commands` dependency; not an agent tool |
| `ext_host.py` | Extension host API (SPEC-P5.4b, D-48, desktop only): callers from `deps.get_extension_caller`; `GET /api/v1/ext-host/calendar/agenda` after `require(ext, calendar)` (403 otherwise), shares `calendar.agenda_for`; `GET /api/v1/ext-host/gmail/digest` and `/gmail/triage` after `require(ext, gmail)`, share `mail.digest_for` / `mail.triage_for` (no codes endpoint); `/watches` list + writes (`_allow_write`: `gmail` and `HostTokens.in_approved_call`, D-52) |
| `calendar.py` | `GET /api/v1/calendar/agenda?day=today|tomorrow` (SPEC-P5.4a): `get_agenda()` (overridable dependency) in a thread; not connected → `connected: false`; Google errors → 502 without details |
| `mail.py` | `GET /api/v1/mail/digest?hours=1..72` and `GET /api/v1/mail/triage` (both modes, SPEC-P5.2b: `get_triage()` with `ask_json`; `triage_for` shared with the host API) and `GET /api/v1/mail/codes` (desktop only, `no-store`, error logged without traceback) (SPEC-P5.2a); `get_mail()` overridable; `digest_for` shared with the host API |
| `watches.py` | `/api/v1/watches` (desktop only, SPEC-P5.3): list, create (`WatchCreate`, refuses shared mail domains), stop, suggestions, dismiss; `create_watch` / `stop_watch` shared with the host API |
| `notifications.py` | `/api/v1/notifications` (desktop only): unread / recent, read one, read all |
| `brief.py` | `/api/v1/brief` (desktop only, SPEC-P6.5): the card and `/summary` (SSE; model errors → one plain `error` frame, details only in the log); `get_brief` reads `app.state.brief` (503 without background jobs) |
| `app_usage.py` | `GET /api/v1/app-usage/summary?period=day|week` (desktop only, SPEC-P6.4): `app.state.app_usage.summary()` in a thread, or `available: false` with a reason when collection is off |
| `health.py` | `GET /api/v1/health/report` (desktop only, SPEC-P2.5): `app.state.health.report()` in a thread, or `status: unknown` with a reason when collection is off |
| `usage.py` | `GET /api/v1/usage/summary` (usage report) and `GET /api/v1/usage/waste` (waste insights) for the caller, run in a thread on the sync session |
| `integrations.py` | Google OAuth: `GET /integrations/google/status`, `POST .../authorize`, `GET .../callback` (stores nothing), `POST .../complete` (stores tokens for the signed-in user who started the flow), `DELETE /integrations/google`; desktop `/status` reports the desktop client |
| `google_desktop.py` | Desktop only (SPEC-P5.1b): `POST /integrations/google/desktop/start` (opens Google's URL via `Platform.open_url`), `GET .../callback` (no auth; single-use state → tokens saved with `token_store()`, fixed HTML page) |

### Other
| File | Purpose |
|---|---|
| `tests/` | pytest suite, see [TESTING.md](TESTING.md) |
| `scripts/build_sidecar.py` | Builds the desktop sidecar `orbaveld` (PyInstaller one-dir, `packaging/orbaveld.spec`), copies it to `apps/desktop/src-tauri/binaries/orbaveld/`, smoke-tests it (SPEC-P1.4). See [DESKTOP.md](DESKTOP.md#packaging-the-backend-sidecar-orbaveld) |
| `scripts/generate_token.py` | Local OAuth flow writing `backend/token.json` (dev only). Run from `backend/`: `python scripts/generate_token.py` |
| `scripts/migrate_token.py --email you@x.com` | Store `token.json` for one Orbavel user (fallback to the in-app Connect Google button) |
| `requirements.txt` / `requirements-dev.txt` | Pinned runtime / test dependencies |
| `.env.example` | Template of all env vars |

## Conventions

- **Identity**: never accept `user_id` from a request. Use `user: CurrentUser = Depends(get_current_user)`.
- **Thread key**: always `session_key(user, thread_id)`; `thread_id` must match `^[A-Za-z0-9_-]{1,64}$`.
- **Tools** get the user from `config["configurable"]["user_id"]` (add a `config: RunnableConfig = None` parameter; LangChain injects it and hides it from the model).
- **Side effects** that need approval: call `interrupt({...payload...})` *before* the side effect, then
  `approved, edits = resolve_approval(value)`. Anything before `interrupt()` re-runs on resume, so keep it read-only.
- **Async everywhere** in routers; blocking work (PDF parsing, vision call, Google SDK) goes through `run_in_threadpool` or runs inside tools (LangGraph runs sync tools in a thread).
- **Errors to users**: `friendly_error()` in `chat.py`; never return raw exception text from chat endpoints.
- **Logging**: `logging.getLogger(__name__)`, not `print` (a couple of startup warnings still print).
