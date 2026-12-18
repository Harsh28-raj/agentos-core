# Extensions

An extension is a folder (later a signed zip) with a `manifest.json`, an MCP server and an optional UI module
(FINAL_PLAN §5). Built-ins use exactly the same format. Code: `backend/app/extensions/` · spec:
[specs/SPEC-P2.1-extension-manifest.md](specs/SPEC-P2.1-extension-manifest.md).

## Folder layout

```
<root>/<id>/                       root = the built-in folder, or ~/.<name>/extensions/ (brand.HOME_DIRNAME)
├── manifest.json                  must exist; the folder name must equal "id"
├── server/                        MCP server: Python package + requirements.txt, or an executable
│   ├── requirements.txt
│   └── ai_usage/server.py
└── ui/index.js                    optional prebuilt JS module (panel or radial slice)
```

Folders starting with `.` are ignored (installers stage downloads there).

## `manifest.json`

```json
{
  "manifest_version": 1,
  "id": "ai-usage",
  "name": "AI Usage",
  "version": "1.0.0",
  "publisher": "agentos",
  "description": "Tracks what your AI tools cost and where tokens are wasted.",
  "core": { "min": "0.1.0", "max": "1.9.0" },
  "permissions": ["files.read", "notifications"],
  "secrets": [{ "name": "OPENROUTER_KEY", "description": "Optional: import OpenRouter usage" }],
  "server": { "type": "python", "module": "ai_usage.server", "root": "server", "requirements": "server/requirements.txt" },
  "ui": { "module": "ui/index.js", "slot": "panel" },
  "read_only_tools": ["usage_summary", "usage_waste"]
}
```

Unknown fields are rejected everywhere (`extra="forbid"`).

| Field | Required | Rule |
|---|---|---|
| `manifest_version` | yes | `1`. A newer format fails with a clear message instead of "unknown field" |
| `id` | yes | 3-64 chars of `a-z`, `0-9`, `-`; starts and ends with a letter or digit; not a Windows device name (`con`, `nul`, `com1`, …). Equals the folder name. Never changes after release |
| `name` | yes | 1-64 chars, shown to people |
| `version` | yes | [semver 2.0](https://semver.org) (`1.2.0`, `1.2.0-beta.1`); build metadata (`+…`) is ignored for ordering |
| `publisher` | yes | 1-64 chars (P3.2 ties it to a signing key) |
| `description` | no | ≤ 500 chars |
| `core.min` / `core.max` | min yes | Plain `X.Y.Z`, both **inclusive**, `min ≤ max`; no `max` = no upper bound. Only the release part of the core version is compared, so a `0.1.0.dev0` core accepts `min: 0.1.0` |
| `permissions` | no | Unique values from `files.read`, `files.write`, `gmail`, `calendar`, `network`, `shell`, `notifications` |
| `secrets` | no | `[{name, description}]`, names `UPPER_SNAKE` (2-64). **Names only:** a `value`, `default` or `secret` key is rejected. Values live in the OS keychain |
| `server` | yes | `{"type": "python", "module", "root" = "server", "requirements" = "server/requirements.txt", "runtime" = "isolated"}` runs `python -m <module>` with `<root>` on the path; `<root>/<module path>.py` or `<root>/<module path>/__main__.py` must exist. `"runtime": "core"` (built-ins only, no requirements file, see below). Or `{"type": "executable", "path"}` |
| `ui` | no | `{"module": "*.js" or "*.mjs", "slot": "panel" or "radial"}`. `radial`: the extension gets a slice in the radial menu (its name; it opens Chat with "Using <name>: "). The module itself is not loaded yet (D-53) |
| `read_only_tools` | no | Unique MCP tool names (`[A-Za-z0-9_.-]{1,64}`). **A hint only:** the core still pauses for approval unless it can verify a tool is read-only |

**Paths** are relative to the extension folder, use `/`, and may not contain empty, `.` or `..` segments, `:` or
`\`. The loader also checks that each referenced file exists and resolves inside the folder (symlinks included).

**Full trust** is derived by the core, never declared: an extension is "full trust" when it asks for `shell` or ships
an executable server. The UI labels it so (FINAL_PLAN §5).

## Discovery (`app.extensions.loader`)

```python
from app.extensions import default_roots, discover, current_core_version

result = discover(default_roots(builtin_dir), core_version=current_core_version())
result.extensions   # tuple[LoadedExtension(manifest, folder, builtin)], built-ins first
result.problems     # tuple[Problem(id, folder, reason)]; also logged as warnings
```

- Roots are searched in order; the first folder with a given name claims that id, **even if it is broken**, so a
  user-folder copy never shadows a built-in. The other copy is reported as a duplicate.
- One bad extension never hides the others. Problems: no `manifest.json`, > 64 KiB, not UTF-8 (a BOM is fine), not
  JSON, schema errors (field paths and messages only, never the values, so a pasted secret is not logged), folder ≠
  id, core version out of range, referenced file missing or outside the folder, unreadable root. A missing root is
  not a problem.
- `current_core_version()` reads the installed package version (pyproject.toml). From a checkout that was never
  `pip install`ed it is `None` and the range is not enforced.
- Parsed manifests (and parse failures) are cached by path while mtime and size are unchanged; pass your own
  `ManifestCache()` to isolate tests.
- Pure and synchronous: no processes, no network. Call it via `anyio.to_thread` from async code.

## Runtime (`envs`, `runner`, `supervisor`)

Spec: [specs/SPEC-P2.2-mcp-runner.md](specs/SPEC-P2.2-mcp-runner.md). Every extension runs as its own process and
speaks MCP over stdio through the official SDK (`mcp==2.3.0`).

```python
from app.extensions import EnvManager, Supervisor, discover, default_roots, current_core_version

supervisor = Supervisor(EnvManager(), secrets=lambda ext: {...})   # secrets: declared name → value (P3.1: keychain)
await supervisor.start_all(discover(default_roots(builtin_dir), core_version=current_core_version()).extensions)
supervisor.tools()                      # {"ai-usage": (ToolInfo(name, title, description, input_schema), ...)}
await supervisor.call_tool("ai-usage", "usage_summary", {}, timeout_s=30)   # → ToolResult(content, structured, is_error)
supervisor.statuses()                   # {"ai-usage": ExtensionStatus(state, last_error, stderr_tail, ...)}
await supervisor.stop_all()             # shutdown
```

- **Environment:** Python extensions get their own venv: `<extension>/.venv`, or `<venvs_root>/<id>` for read-only
  built-ins in the installed bundle. `uv venv --clear` + `uv pip install -r <requirements>` run only when the sha256 of
  `requirements.txt` changed (marker `.requirements.sha256`, written last). Executables need none. `uv` is found on
  PATH for now; P1.9 bundles it.
- **Launch:** `<venv python> -m <module>` with `PYTHONPATH=<server root>` (or the executable), cwd = the extension
  folder. The child gets the SDK's minimal allow-list (`PATH`, `SYSTEMROOT`, `TEMP`, profile dirs), a few Python
  settings and **only the secrets its manifest declares**. The core's AI key never reaches an extension. Write logs to
  **stderr** (stdout is the protocol): the last 200 lines are kept in the status.
- **States:** `stopped → starting → running`; a crash (or a failed start) → `crashed` → restart after 1, 2, 4, 8,
  16 s; a 6th crash within 5 min → `failed`. A `uv` failure → `failed` at once. `restart()` clears the history.
  `stop()` closes stdin, waits 2 s, then kills the whole process tree (Job Object on Windows).
- **Timeouts:** start (spawn + handshake + tool list) 20 s; tool calls 60 s by default (`ToolTimeout`, the server
  keeps running).
- **Built-in folder:** `<repo>/extensions/` in a checkout, `<bundle>/_internal/extensions/` when frozen
  (`default_builtin_dir()`; `orbaveld.spec` ships the folder as data).
- **Core-runtime built-ins (D-46, [SPEC-P2.4](specs/SPEC-P2.4-ai-usage-extension.md)):** `"runtime": "core"` runs a
  built-in on the core's own interpreter and packages: `<core python> -m <module>` with
  `PYTHONPATH=<server root>;<backend>` in a checkout, `orbaveld ext-run <module>` when frozen. No `uv`, no
  requirements file. Refused outside the built-in root. The child gets `<ENV_PREFIX>_EXTENSION_CONTEXT` (JSON:
  `database_url`, `user_id`, `timezone`, `display_name`, `source_labels`, `usage_budgets`, `claude_code`,
  `collectors_db`), built by
  `app/core/extension_context.py`; it never loads config, `.env` or the keychain. Isolated extensions never get it.
- The supervisor makes **no approval, redaction or cost decisions**: every call comes through the gateway (below).

## Gateway and host (P2.3, [spec](specs/SPEC-P2.3-extension-gateway.md))

Every extension tool call goes through **`Gateway.call(extension_id, tool, arguments)`** (`gateway.py`):
1. The extension and tool must be running (`supervisor.tools()`); arguments must be a bounded JSON object (32 KB,
   depth 20, finite numbers).
2. **Approval:** `interrupt()` with a full preview (extension name/id/built-in or user, tool, tool description,
   the exact `arguments_json`) unless `needs_approval()` is false: only a built-in, non-full-trust extension's
   declared `read_only_tools` skip it (D-45). Reject → the extension is never called. Edit → only `arguments_json`,
   re-validated.
3. Calls the supervisor with exactly the approved arguments. Any failure becomes a safe `GatewayError` (no
   arguments, output or extension internals).
4. **Output filter** (`output_filter.py`): every string goes through the core OTP redaction, with code wording
   anywhere in the result as context; non-text blocks and binary-looking fields are omitted; size and depth bounded.
5. **Accounting** (`usage.py`, `UsageLedger`): per extension calls, approvals, denials, tool errors, failures,
   time spent. Never arguments or results.

**Host** (`host.py`): `open_extension_host(default_roots(default_builtin_dir()))` runs in the app lifespan when
`EXTENSIONS_ENABLED` (desktop mode only): discovery at startup, `start_all` **on first use** (`ensure_started()`, called by
the agent's extension tools; P2.6's page will call it too), `stop_all` on shutdown. Lazy because every extension is a
process of its own (the AI Usage built-in costs ~84 MB): an idle app stays within the 200 MB budget (SPEC-P2.4). The agent graph then gets an **`extensions_agent`** worker with two tools:
`list_extension_tools` (what is running now) and `call_extension_tool` (through the gateway). Its output reaches the
model marked as data, truncated to 8,000 characters.

## Built-in extensions

| Id | Runtime | Tools | Notes |
|---|---|---|---|
| `search` | core | `search_files(query, limit, ext)`, `search_content(query, limit)` (read-only) | Same JSON as `GET /api/v1/search/files` and `/content`; reads `search.db` and `content.db` (paths and the Ollama address in the context: `search_db`, `content_db`, `ollama_base_url`, `embedding_model`). Panel: `features/search/` |
| `app-usage` | core | `app_usage_summary(period)` (read-only) | Same JSON as `GET /api/v1/app-usage/summary`: screen time, top apps, per-day totals (SPEC-P6.4); reads `collectors.db` and `timezone` from the context. Panel: `features/app-usage/` |
| `calendar` | core | `calendar_agenda(day)` (read-only) | Today / tomorrow events and free slots; asks the core host API (`/api/v1/ext-host/calendar/agenda`, permission `calendar`, D-48), never sees Google tokens (SPEC-P5.4b). Panel: `features/calendar/` |
| `mail` | core | `mail_digest(hours)`, `mail_summary(hours)` (read-only) | The past day's Gmail by class, login codes `[REDACTED_CODE]`; `mail_summary` adds the model's Important / FYI for uncategorised mail and a written summary; asks the core host API (`/api/v1/ext-host/gmail/digest` and `/gmail/triage`, permission `gmail`, D-48) (SPEC-P5.2a, P5.2b). Panel: `features/mail/` with the OTP card |
| `watches` | core | `watch_list` (read-only), `watch_create`, `watch_stop`, `watch_followup_draft` (approval) | "Tell me when they reply": watches over the core host API (permission `gmail`, writes only inside the approved call, D-50); the follow-up is a Gmail draft with exactly the approved to / subject / body (SPEC-P5.3). Panel: `features/watches/` |
| `health` | core | `health_report()` (read-only) | Same JSON as `GET /api/v1/health/report`: status, metrics, top processes, findings (SPEC-P2.5); reads `collectors.db` (path in the context: `collectors_db`). Panel: `features/health/` |
| `ai-usage` | core | `usage_summary(period, by)`, `usage_waste(period)` (read-only) | Same JSON as `GET /api/v1/usage/summary` and `/waste`; reads the `ai_usage` table the core refreshes every 10 min (`usage-refresh` job). Desktop panel: `apps/desktop/src/features/usage/` |

## Extensions page (P2.6)
Desktop panel `features/extensions/` over `routers/extensions.py` (API.md): every extension with state, tools, call
counts (the gateway's `UsageLedger`) and last error; folders that failed to load; on/off switch (saved as
`disabled_extensions` in `config.toml`; a turned-off extension never starts and its tools leave the agent at once);
Restart for `failed`/`crashed`; "Show log" fetches the stderr tail on demand. Host API: `ExtensionHost.overview()`,
`view(id)`, `problems()`, `disabled()`, `set_enabled(id, on)`, `restart(id)`, `logs(id)` (`views.ExtensionView`).

## Permissions and secrets (P3.1, [spec](specs/SPEC-P3.1-extension-permissions.md))
`app/extensions/permissions.py`. **Shown:** `describe(manifest)` gives each permission a label, a plain description
and a risk (`PERMISSION_INFO`), with "Full trust" first for `shell` or executable servers; the Extensions page lists
them. **Enforced where the core mediates:** every core API an extension calls runs `require(ext, permission)` →
`PermissionDenied` if undeclared (full trust implies nothing). **Secrets:** `KeychainSecrets` is the supervisor's
secret source: only declared names, read from the extension's own keychain entries `ext.<id>.<NAME>`; the page sets
or removes them (`PUT/DELETE /api/v1/extensions/{id}/secrets/{name}`), and a running extension restarts to pick them
up. Values are never returned or logged. **Not enforceable yet:** what an extension process does directly as the
user (its own files or network); hence only first-party extensions install (FINAL_PLAN §5) until the sandbox.

## Signing (P3.2, [spec](specs/SPEC-P3.2-extension-signing.md), D-47)
`app/extensions/signing.py`: a release is the `ReleaseStatement(id, version, publisher, sha256)`; the publisher signs
its canonical JSON with ed25519. `verify_release(statement, signature, zip, TrustedKeys.shipped())` checks the
signature against `app/extensions/trusted_keys.json` (shipped, `{"format": 1, "publishers": {name: [base64 key]}}`),
then the zip's sha256; any failure raises `SignatureError` with a user-safe reason. The file ships **without keys**
(fail closed). Publisher tooling:
```
orbavel ext-keygen publisher.pem          # creates the private key (never overwrites), prints the public key
orbavel ext-sign ai-usage-1.0.0.zip --key publisher.pem --id ai-usage --version 1.0.0 --publisher agentos
                                          # prints {id, version, publisher, sha256, signature} for index.json
```

## Core host API (P5.4b, [spec](specs/SPEC-P5.4b-extension-host-api.md), D-48)
Extensions reach Gmail / Calendar only through the core. `app/extensions/host_api.py`: an extension that declares a
mediated permission (`gmail`, `calendar`, `notifications`) gets `<ENV_PREFIX>_EXTENSION_HOST_URL`
(`http://127.0.0.1:<PORT>`) and its own `<ENV_PREFIX>_EXTENSION_HOST_TOKEN` (random, new on every start, in memory
only, revoked on stop/crash; `HostTokens`). It sends the token as `X-Extension-Token` to `/api/v1/ext-host/...`;
`deps.get_extension_caller` maps it to the extension and the local user, and each endpoint runs
`require(ext, permission)` (403 if undeclared). Extensions without a mediated permission get no token. Endpoints:
`GET /calendar/agenda?day=` (P5.4b, `calendar`), `GET /gmail/digest?hours=` (P5.2a, `gmail`; codes redacted, no
codes endpoint), `GET /gmail/triage?hours=` (P5.2b, `gmail`), `GET /watches` and the writes `POST /watches`, `/watches/{id}/stop`,
`/watches/{id}/followup-draft` (P5.3, `gmail`). **Writes are accepted only inside a tool call the user approved**
(D-52): the gateway opens `HostTokens.approved_call(ext_id)` around an approved call (never around a call that
needed no approval), and the write endpoints check `in_approved_call`. `HostClient.post` sends writes.

## Registry and install (P3.3, [spec](specs/SPEC-P3.3-extension-registry.md), D-49)
The registry is the GitHub repo `<name>-extensions`; `EXTENSIONS_REGISTRY_URL` points at its `index.json`:
```json
{"format": 1, "extensions": [{"id": "notes", "name": "Notes", "version": "1.0.0", "publisher": "agentos",
  "description": "...", "url": "https://github.com/.../notes-1.0.0.zip", "sha256": "<64 hex>", "signature": "<b64>",
  "permissions": ["files.read"], "full_trust": false, "size": 12345}]}
```
`id`, `version`, `publisher`, `sha256`, `signature` come from `orbavel ext-sign` (P3.2); `permissions` / `full_trust`
are what the install prompt shows. The release zip has `manifest.json` at its root (no `.venv`, no symlinks).

`app/extensions/installer.py` (`ExtensionInstaller`), one operation at a time:
- **install:** fresh index → the approved version must still be offered → download into
  `~/.<name>/extensions/.staging-<random>/` → `verify_release` with the shipped keys (signature, then sha256) →
  `safe_extract` → the loader's checks as a user extension (so `runtime: core` is refused) → the manifest's id, version
  and publisher must equal the signed ones and its permissions must be a subset of the approved ones (full trust only
  if approved) → move to `<id>/` → `uv` env (`default_uv()`: bundled next to `orbaveld`, else PATH) → host `reload()` +
  `load(id)` (starts now unless turned off). Any failure leaves no folder behind.
- **update:** the same, staged while the old version runs; then stop, old folder to `.trash-<random>/`, new folder in,
  env; any failure puts the old folder back and starts it again.
- **uninstall:** stop, move to `.trash-*` (gone from discovery at once), delete, delete its declared keychain secrets;
  the router drops it from `disabled_extensions`. Built-ins cannot be uninstalled or updated.

## Coming next

| Step | Adds |
|---|---|
