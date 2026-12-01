# SPEC-P2.1: Extension manifest schema + loader

**Step:** P2.1 · **Status:** done · **FINAL_PLAN:** §5 (extension system), §3 rule 6, §12 rule 6 · **Decisions:** D-31, D-33

## Goal
The core can find every extension folder (built-in folder + `~/.<name>/extensions/<id>/`), validate its
`manifest.json` against one strict schema, and get back the extensions it may use plus a readable list of problems.
Later steps (runner, gateway, permissions, Extensions page) build on these models and never parse JSON themselves.

## Non-goals
- Starting MCP servers, `uv` environments, restarts → P2.2. Gateway (`interrupt()`, OTP redaction, cost) → P2.3.
- Enforcing permissions / handing out secrets → P3.1. Signatures and checksums → P3.2. Install/uninstall → P3.x.
- An HTTP endpoint for the list → P2.6. Where the built-in folder lives (repo vs. PyInstaller bundle) → P2.2/P2.4.

## User flows (end to end)
1. Core starts (P2.2 wiring) → `discover(default_roots(builtin_dir), core_version=current_core_version())` →
   `DiscoveryResult(extensions, problems)` → runner starts each loaded extension; problems are logged and later shown
   on the Extensions page (P2.6).
2. Failure paths, each one a `Problem(id, folder, reason)` that never stops the other extensions: folder without
   `manifest.json`; file > 64 KiB, not UTF-8 or not JSON; schema violation (first 5 errors, never the input
   values, so a pasted secret is not echoed into logs); folder name ≠ `id`; core version out of range; a referenced
   file missing or resolving outside the folder (symlink); duplicate id in a later root; root is not a folder.
   A missing root is not a problem (the user folder may not exist yet).

## CRUD matrix
| Entity | Create | Read | Update | Delete | Who / scope |
|---|---|---|---|---|---|
| `manifest.json` | extension author / installer (P3) | loader (this step) | reinstall | uninstall (P3) | one desktop user; files under their data root |
| parse cache | loader | loader | on mtime/size change | `ManifestCache.clear()` | per process, in memory |

## Contract
`app/extensions/manifest.py` (pydantic v2, `extra="forbid"`, frozen):

| Field | Type / rule |
|---|---|
| `manifest_version` | `1` (required; a newer format fails with a clear message) |
| `id` | 3-64 chars `[a-z0-9-]`, starts and ends with a letter/digit, not a Windows device name (`con`, `nul`, `com1`, …); equals the folder name |
| `name` | 1-64 chars, not blank |
| `version` | semver 2.0 (`1.2.0`, `1.2.0-beta.1`, `+build` ignored for ordering) |
| `publisher` | 1-64 chars, not blank |
| `description` | ≤ 500 chars, default `""` |
| `core` | `{"min": "X.Y.Z", "max": "X.Y.Z"?}` both inclusive, plain releases, `min ≤ max` |
| `permissions` | unique subset of `files.read`, `files.write`, `gmail`, `calendar`, `network`, `shell`, `notifications` |
| `secrets` | unique `[{"name": "UPPER_SNAKE", "description": "…"}]`; any `value`/`default`/`secret` key is rejected |
| `server` | `{"type": "python", "module": "pkg.mod", "root": "server", "requirements": "server/requirements.txt"}` or `{"type": "executable", "path": "server/x.exe"}` |
| `ui` | optional `{"module": "ui/index.js", "slot": "panel" \| "radial"}` (`.js`/`.mjs`) |
| `read_only_tools` | unique MCP tool names (`[A-Za-z0-9_.-]{1,64}`); a hint only, the core still pauses unless it can verify |

Paths are relative, forward slashes, no empty/`.`/`..` segments, no `:` or `\`. Derived: `full_trust` (permission
`shell` or an executable server), `semver`, `CoreRange.accepts(core)`. `SemVer` implements semver §11 ordering.

`app/extensions/loader.py`: `ExtensionRoot(path, builtin)`, `LoadedExtension(manifest, folder, builtin)`,
`Problem(id, folder, reason)`, `DiscoveryResult(extensions, problems).get(id)`,
`discover(roots, *, core_version, cache=None)`, `default_roots(builtin_dir, platform=None)` (built-ins first),
`user_extensions_dir(platform=None)` (= `Platform.home_dir() / "extensions"`), `current_core_version()`,
`parse_core_version(text)`, `ManifestCache`.

## Data model
No tables, no migration. Reads `<root>/<id>/manifest.json` only. In-memory cache keyed by resolved path, valid
while `(st_mtime_ns, st_size)` is unchanged; stores failures too, so a broken manifest is not re-parsed each time.

## Design
- `manifest.py`: pure validation, imports only stdlib + pydantic (usable by a future registry/packaging tool).
- `loader.py`: file system walk + checks; may import `app.platform` and `app.core.brand` only (no `app.ai`,
  `app.db`, routers). Roots, core version and cache are injected (D-33 style); `default_roots` resolves the user
  folder via `app.platform`, never a hard-coded path.
- Core version comes from the installed package metadata (pyproject is the single source); only the release part
  counts (`0.1.0.dev0` → `0.1.0`), so dev builds accept extensions written for that release. Not installed → `None`
  → range not enforced.
- Duplicates: the folder name claims the id in root order (built-ins first), even if that folder turns out broken,
  so a user-folder copy can never shadow a built-in.
- Reuse check (§12 rule 6): OpenJarvis `operators/types.py`, `operators/loader.py`, `skills/loader.py`
  (Apache-2.0, 2e3203b) are unvalidated dataclasses read from TOML that swallow errors; nothing ported. The size
  cap on manifest files mirrors its `_MAX_EXTERNAL_JSON_BYTES` idea.

## Concurrency, caching, performance
Synchronous and cheap (a few stat calls per extension); callers in async code run it via `anyio.to_thread`. Cache
guarded by a lock. Budget: re-discovery of 20 unchanged extensions = stat calls only, no JSON parsing.

## Security and privacy
Manifests are untrusted input: strict schema, size cap, path traversal and symlink escape rejected, secret values
rejected and never echoed in problem texts. `full_trust` is derived by the core, never declared by the extension.
`read_only_tools` never skips approval by itself (FINAL_PLAN §5; enforced in P2.3).

## Tests (`tests/test_extension_manifest.py`)
Valid manifest; every rejected field (bad id incl. device names, bad semver, unknown/duplicate permission, unknown
field top-level and nested, path traversal variants, secret value present, bad secret name, `manifest_version` 2,
min > max, pre-release range); semver ordering; core range checks incl. dev core version; full-trust derivation;
loader: valid, folder/id mismatch, duplicates (built-in wins), one broken among good ones, missing referenced file,
symlink escape, incompatible core, unknown core, missing/file root, hidden folders skipped, BOM, size cap, error
text never contains the secret value, mtime cache (hit, change, broken-then-fixed); default roots via an injected
platform; import boundaries.

## Acceptance criteria
- [x] Every manifest field validated as in the contract; unknown fields rejected
- [x] One bad extension never hides the good ones; each problem names the folder and a reason
- [x] Built-in wins on duplicate ids; the other copy is reported
- [x] Core range enforced on the release part; unknown core version does not block
- [x] Repeated discovery of unchanged folders does not re-parse
- [x] No processes, no network, no imports from `app.ai` / `app.db` / routers
