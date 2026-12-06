# SPEC-P3.3: Extension registry, install / update / uninstall

**Step:** P3.3 · **Status:** done · **FINAL_PLAN:** §5 "Registry", "Install", "Uninstall" · **Decisions:** D-45, D-46,
D-47, D-48, D-49 · **Builds on:** SPEC-P2.1 (loader), SPEC-P2.2 (envs, supervisor), SPEC-P3.1 (permissions, secrets),
SPEC-P3.2 (signing), SPEC-P5.4b (host API). **UI:** P3.5.

## Goal
The core can list the extensions offered by the registry, install one the user approved, update it to a newer signed
release and uninstall it, all without restarting the app. Only releases signed by a publisher key shipped with the app
install (FINAL_PLAN §5: only first-party extensions until a sandbox exists).

## Non-goals
- The Extensions page buttons and the permission prompt (P3.5). An "allow unverified" setting (needs a sandbox).
- Shipping `uv.exe` inside the installer: the core finds `uv` next to `agentosd` (bundle) or on `PATH`; bundling it is
  an installer task (Hand-off). Without `uv` a Python extension fails to install with a clear message.
- Several versions per id in the index, downgrades, background auto-update of extensions.

## User flows
1. **Browse:** page → `GET /api/v1/extensions/registry` → the core fetches `index.json` (cached 10 min) → each entry
   with described permissions, full-trust flag, installed version, `update_available`. Registry unreachable or
   malformed → `{available: false, reason}` and an empty list (the installed extensions keep working).
2. **Install:** the page shows the entry's permissions → the user accepts → `POST /api/v1/extensions/install`
   `{id, version, permissions, full_trust}` (exactly what was shown) → download (https, ≤ 50 MiB) → verify the signature
   with the shipped keys, then the sha256 → unpack into a staging dot-folder → the unpacked manifest must have the
   signed id, version and publisher, pass the loader's checks, and ask for **no permission the user did not accept**
   (and not be full trust unless accepted) → move into `~/.<name>/extensions/<id>/` → build its `uv` env → rediscover
   → start → the extension's view. Any failure before the move leaves nothing behind; a failing env build removes
   the new folder.
3. **Update:** same as install for a newer version of an installed user extension: stop it → move the old folder
   aside → move the new one in → env → start. Any failure puts the old folder back and starts it again.
4. **Uninstall:** `DELETE /api/v1/extensions/{id}` → stop → delete the folder → delete its keychain secrets
   (`ext.<id>.<NAME>`) → drop it from `disabled_extensions` → rediscover. Built-ins cannot be uninstalled (409).

## CRUD matrix
| Entity | Create | Read | Update | Delete | Who / scope |
|---|---|---|---|---|---|
| Registry index | — | `GET /extensions/registry` | — | — | desktop local user |
| User extension folder | `POST /extensions/install` | `GET /extensions` (P2.6) | `POST /extensions/{id}/update` | `DELETE /extensions/{id}` | desktop local user; built-ins read-only |
| Extension secrets (keychain) | P3.1 | P3.1 | P3.1 | with the uninstall | `ext.<id>.<NAME>` |

## Contract
- `index.json`: `{"format": 1, "extensions": [Entry]}` (≤ 1 MiB, unknown entry fields ignored for forward
  compatibility). `Entry`: `id`, `name`, `version` (semver), `publisher`, `description` (≤ 500), `url` (https),
  `sha256`, `signature` (P3.2 `registry_fields`), `permissions` (manifest values), `full_trust` (bool, default false),
  `size` (bytes, ≤ 50 MiB). One entry per id. A malformed entry is skipped (logged by id), not the whole index.
- Release zip: `manifest.json` at the zip root; ≤ 2,000 entries, ≤ 200 MiB unpacked, compression ratio per entry ≤ 200;
  entry names relative, `/`-separated, no `..`/empty segments, no drive letters, `:` or `\`, no symlinks, no
  duplicates (case-insensitive), nothing under `.venv/`.
- HTTP (desktop only, `Depends(get_current_user)`):
  - `GET /api/v1/extensions/registry?refresh=false` → `{available, reason, entries: [{id, name, version, publisher,
    description, permissions: [{id, label, description, risk}], full_trust, installed_version, update_available,
    builtin}]}`.
  - `POST /api/v1/extensions/install` `{id, version, permissions: [..], full_trust}` → 201 + the extension view.
  - `POST /api/v1/extensions/{id}/update` `{version, permissions, full_trust}` → 200 + the view.
  - `DELETE /api/v1/extensions/{id}` → 204.
  - Errors: 401 no token; 404 not in the registry / not installed; 409 built-in, already installed, not newer,
    registry changed since the prompt (version differs), asks for more than approved; 422 body; 502 registry or
    download failure; 400 verification failed (bad signature, checksum, archive, manifest); 503 `uv` missing or the
    env build failed; 409 when extensions are off.
- Env var `EXTENSIONS_REGISTRY_URL` (default: the `<name>-extensions` GitHub repo's raw `index.json`).

## Design (`backend/app/extensions/`)
- `registry.py`: `RegistryEntry`, `RegistryIndex.parse(bytes)`, `RegistryClient(url, fetcher, ttl_s, clock)` with
  `index(refresh)`; `Fetcher` Protocol (`get(url, max_bytes)`, `download(url, dest, max_bytes)`); `HttpxFetcher`
  (https only, redirects only to https, timeouts, streamed with a byte cap).
- `archive.py`: `safe_extract(zip, dest, limits)` → raises `ArchiveError` (pure, no app knowledge).
- `installer.py`: `ExtensionInstaller(client, keys, root, envs, host, secrets)`: `install`, `update`, `uninstall`;
  `Approval(permissions, full_trust)`; `InstallError(kind, message)` with `kind` in `not_found`, `conflict`,
  `unapproved`, `verification`, `download`, `environment`; one `asyncio.Lock` (one operation at a time). Blocking
  steps (hashing, unzip, rename, rmtree) run in a thread.
- `host.py`: `ExtensionHost.reload()` (rediscover, gateway lookup follows), `unload(id)` (stop if running),
  `load(id)` (start if enabled) — the installer's `HostControl` Protocol.
- `envs.default_uv()`: `uv.exe` next to the frozen `agentosd`, else `PATH`, else `"uv"` (fails as `EnvError`).
- Router: `routers/extensions.py` gets the four endpoints; the installer is built once per app from the host
  (dependency `get_installer`, overridable in tests). `app/main.py` is not changed.

## Security
- Only shipped keys (`TrustedKeys.shipped()`), never keys or hashes from the registry alone (D-47). Signature before
  hash; hash before unzip; the manifest inside the zip (covered by the signed hash) is the authority for permissions:
  the index's `permissions` / `full_trust` are only what the prompt shows, and the install refuses a manifest asking
  for more (D-49).
- Installed extensions are user extensions (`builtin=False`): every tool asks for approval (D-45), `runtime: core` is
  refused (D-46), so they never get the core context; a host-API token only if they declare a mediated permission
  (D-48); only their declared secrets.
- Zip-slip, symlinks, zip bombs and pre-built `.venv` folders are refused. Downloads are bounded and https only.
- Errors shown to the user never include URLs with query strings, file contents or signatures.

## Tests (`tests/test_extension_registry.py`, `test_extension_archive.py`, `test_extension_install.py`)
Index parsing (good, bad format, bad entry skipped, size cap, http url refused); cache TTL + refresh; safe extract
(traversal, absolute, drive, backslash, symlink, duplicates, too many, too big, ratio, `.venv`); install happy path
(signed zip → folder, env built, host reload + load); bad signature / wrong publisher key / checksum / id or version
mismatch / extra permission / unaccepted full trust / registry version changed → nothing left behind; already installed
→ 409; built-in id → 409; env failure → folder removed; update newer → swapped, old gone; update failure → old restored
and started; not newer → 409; uninstall → stopped, folder and secrets gone, built-in refused; an installed extension
gets no core context and a host token only with a mediated permission; API: auth 401, 404, 409, 422, 201/204.

## Acceptance criteria
- [x] A signed release from the registry installs, gets its env and starts without restarting the app.
- [x] Nothing installs unless the signature verifies with a shipped key and the file matches the signed hash.
- [x] An extension never gets a permission the user did not accept at install.
- [x] Update keeps the old version when anything fails; uninstall removes folder and secrets; built-ins stay.
- [x] Installed extensions get no core context and a host token only when they declare a mediated permission.

## Results
- 63 tests: `test_extension_archive.py` (15), `test_extension_registry.py` (20), `test_extension_install.py` (28:
  install, every verification failure leaves nothing behind, approvals incl. full trust, update + rollback, uninstall
  + secrets, a locked folder keeps the extension running, isolation of installed extensions, host reload, API).
- `httpx` allowed in `registry.py` (lazy) and `host_client.py` in the package boundary test; the latter fixes the
  red CI of cc3345f.
- Not done here: `uv.exe` is not in the installer yet (Hand-off); a real registry repo and the publisher key (owner).
