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
| `server` | yes | `{"type": "python", "module", "root" = "server", "requirements" = "server/requirements.txt"}` runs `python -m <module>` with `<root>` on the path; `<root>/<module path>.py` or `<root>/<module path>/__main__.py` must exist. Or `{"type": "executable", "path"}` |
| `ui` | no | `{"module": "*.js" or "*.mjs", "slot": "panel" or "radial"}` |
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

## Coming next

| Step | Adds |
|---|---|
| P2.2 | MCP runner: start/stop/restart each loaded extension as its own process, one `uv` env per extension built from `requirements`; decides where the built-in folder lives (repo `extensions/` vs. the PyInstaller bundle) |
| P2.3 | Core gateway: every extension tool call goes through the core; `interrupt()` with a full preview before any call not verified read-only; OTP redaction on all output; cost per extension |
| P2.6 | Extensions page + `routers/extensions.py`: list, problems, enable/disable built-ins, status, logs |
| P3.1 / P3.2 | Permission enforcement and secrets handed out only as declared; ed25519 publisher signatures + sha256 |
