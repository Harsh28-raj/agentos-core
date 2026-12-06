# SPEC-P5.1: Google tokens in the OS keychain (desktop mode)

**Step:** P5.1 · **Status:** done · **FINAL_PLAN:** §3 rule 4 (secrets in the keychain), §6.1 Mail/Calendar ·
**Architecture:** SPEC-P1.6 (desktop keychain), SECURITY.md

## Goal
In desktop mode a user's Google OAuth tokens live in the OS keychain, not in the database (even encrypted, the
database file and its key sit side by side on the same disk). Server mode keeps the Fernet-encrypted `user_tokens` row
exactly as today. Desktop installs that already connected Google keep working: the row moves to the keychain on
first use and is deleted.

## Non-goals
- A desktop OAuth flow (loopback redirect, PKCE): the Mail extension step (P5.2) needs it; this step only moves the
  storage.
- Changing scopes or the server flow.

## Design
- `app/core/google_tokens.py`:
  - `GoogleTokenStore` protocol: `load(user_id) -> dict | None`, `save(user_id, info)`, `delete(user_id)`,
    `exists(user_id) -> bool`. Blocking (called from threads). `TokenStoreUnavailable` when storage can't be used.
  - `DatabaseTokenStore(session_factory, encrypt, decrypt)`: today's `user_tokens` behaviour (one row per user and
    service `google`, Fernet).
  - `KeychainTokenStore(platform, client, legacy=None)`: entry `google_token.<user_id>` (scoped by user id, rule 1)
    holding compact JSON of `refresh_token`, `scopes`, `token`, `expiry` only. Client id / secret / token URI come
    from config on load (they are app settings, not user secrets). Windows Credential Manager holds ~1,280
    characters: if the JSON is longer the access token and expiry are dropped (a refresh gets a new one). `load`
    without an entry migrates a `legacy` database row (save to keychain, then delete the row). `delete` removes both.
  - `token_store()`: desktop → keychain store (legacy = database when configured); server → database store.
- `app/ai/tools/google_auth.py`: `get_credentials`, `is_connected` go through `token_store()`; a refreshed token is
  saved back the same way. The `local_test_user` `token.json` path for development stays.
- `app/routers/integrations.py`: `/complete` saves via the store, `DELETE` deletes via the store (in a thread).
- `wipe` (SPEC-P7.2): deletes `google_token.<id>` for every user id in the local database.

## Security
Token values never appear in logs, errors or responses. Keychain entries are per user id. The database copy is
deleted only after the keychain write succeeded.

## Tests
Database store round trip + encrypt used; keychain store: compact fields only, client fields merged on load, length
cap drops token/expiry, Unsupported → `TokenStoreUnavailable`, migration moves the row and deletes it, delete removes
both; `token_store()` per mode; `get_credentials` refresh saves back through the store; router complete / disconnect
use the store; wipe plan includes the Google entries.

## Acceptance criteria
- [x] Desktop mode stores Google tokens only in the keychain; existing rows migrate on first use.
- [x] Server mode behaviour is unchanged (existing tests pass).

## Results
- 14 tests (`tests/test_google_tokens.py`) + the updated OAuth completion test (`test_fixes.py` #53 now also checks the
  tokens are saved for the user who started the flow) + a wipe test for the Google entries.
- Not checked against a real Google account: desktop mode has no OAuth flow of its own yet (P5.2). The STEPS "Mig"
  mark needed no Alembic revision: the `user_tokens` table is unchanged and still used on servers.
