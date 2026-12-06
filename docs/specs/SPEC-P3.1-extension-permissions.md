# SPEC-P3.1: Extension permissions and secrets

**Step:** P3.1 · **Status:** done · **FINAL_PLAN:** §5 "Permissions" · **Architecture:** SPEC-P2.2, P2.3, P2.6

## Goal
Permissions an extension declares are **shown** in plain language (with "full trust" called out), **enforced** wherever
the core mediates access, and **secrets reach an extension only if declared**, from the OS keychain, under a name that
no other extension can read. The user can enter a declared secret on the Extensions page.

## What is and is not enforced (honest scope)
- Enforced now: secrets (only declared names, only that extension's keychain entries, never the core's AI key); the
  core-mediated check `require(ext, permission)` for every core API that extensions will call (Gmail, Calendar,
  notifications, files through the core); tool calls still pass the gateway (approval, redaction, accounting).
- Not enforceable without a sandbox (P3.4 / later): what an extension process does directly as the user (its own
  network or file access). FINAL_PLAN §5: "a separate process is not a sandbox"; only first-party extensions install.

## Design
- `app/extensions/permissions.py`:
  - `PERMISSION_INFO: Mapping[Permission, PermissionInfo(label, description, risk: low|medium|high)]` for every
    `Permission` (test: complete); `describe(manifest) -> list[dict]` (+ an implicit "Full trust" entry when
    `manifest.full_trust`).
  - `PermissionDenied(PermissionError)`; `require(ext, permission)` raises it when the manifest did not declare the
    permission (`shell` implies nothing else; declared means declared).
  - `secret_key(extension_id, name) -> "ext.<id>.<NAME>"`: the keychain entry name (namespaced per extension).
  - `KeychainSecrets(platform)`: the supervisor's `SecretSource`: for each declared secret reads `secret_key(...)`;
    unset or keychain errors → missing (shown on the page). `set(ext, name, value)` / `delete(ext, name)` accept only
    declared names (`UndeclaredSecret`), values 1–4096 chars.
- `host.py`: `open_extension_host(..., secrets=KeychainSecrets(current()))` (replaces `_no_secrets`);
  `ExtensionHost.set_secret(id, name, value)` stores then restarts the extension if it is running (it reads secrets at
  start); `delete_secret`. `ExtensionView` gains `permissions` (described), `full_trust`, `secrets` (declared names
  with `set: bool` and description). Values are never returned.
- Router: `PUT /api/v1/extensions/{id}/secrets/{name}` `{value}` → view (404 unknown extension, 400 undeclared name,
  503 keychain unavailable); `DELETE` same path.
- Desktop: the card lists permissions (label + description, "Full trust" warning in danger colour) and declared
  secrets with a password field + Save (and Remove when set).

## Security
Secret values never appear in responses, logs or errors. Names are validated by the manifest rule. A secret cannot
override a base variable (P2.2 `child_env`). The core's own provider keys use other keychain names (`desktop.PROVIDERS`)
and are never handed out.

## Tests
Info covers every permission; describe incl. full trust; `require` allows declared / denies undeclared; keychain
secrets: only declared names read, namespaced, missing on error, set/delete refuse undeclared and bad values; host:
set_secret stores + restarts a running extension, not a stopped one; view shows permissions / full_trust / secret
`set` flags without values; router: set / delete / undeclared 400 / unknown 404 / keychain down 503; panel shows
permissions and saves a secret.

## Acceptance criteria
- [x] The Extensions page shows each extension's permissions in plain language and marks full-trust extensions.
- [x] Extensions receive only their declared secrets, from their own keychain entries; the page can set them.
- [x] Core-mediated APIs have one check that refuses undeclared permissions.

## Results
- 9 backend tests (`tests/test_extension_permissions.py`), 1 new panel test; the existing page tests still pass.
- `require()` has no caller yet: the first core-mediated APIs for extensions (Gmail, Calendar, notifications) call it
  when they are added.
