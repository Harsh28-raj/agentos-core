# SPEC-P3.2: Extension signing (ed25519 + sha256)

**Step:** P3.2 · **Status:** done · **FINAL_PLAN:** §5 "Signing" · **Architecture:** SPEC-P2.2, P3.3 (uses it)

## Goal
Before P3.3 installs anything, the core can prove **who published an extension release** and that the downloaded zip
is exactly the one they signed. A registry entry carries `sha256` and an ed25519 `signature`; the core checks the
signature against **public keys shipped with the app** (not against anything from the registry), then the checksum of
the downloaded file. Only verified releases install. Signing shows who published an extension, not that it is safe.

## Non-goals
- Downloading, unpacking, installing (P3.3); an "allow unverified" setting (needs the sandbox, FINAL_PLAN §5).
- Code signing of the app installer (D-22).
- Revocation lists: a compromised key is removed from the shipped key file in the next app release.

## Design (`app/extensions/signing.py`, stdlib + `cryptography`)
- **What is signed:** a release statement, the canonical JSON (sorted keys, no spaces, UTF-8) of
  `{"format": 1, "id", "version", "publisher", "sha256"}`. Binding id, version and publisher to the hash means a
  signature cannot be replayed for another extension, another version or another publisher.
- `ReleaseStatement(id, version, publisher, sha256)` (validated: manifest id rule, SemVer, 64 lowercase hex);
  `.canonical() -> bytes`.
- `TrustedKeys`: publisher → ed25519 public keys (raw 32 bytes, base64), loaded from
  `app/extensions/trusted_keys.json` (shipped with the app, `{"format": 1, "publishers": {"agentos": ["<b64>"]}}`).
  Several keys per publisher allow rotation. Malformed entries are refused at load.
- `verify_statement(statement, signature_b64, keys)`: raises `SignatureError` with a user-safe reason — unknown
  publisher, malformed signature, or no trusted key of that publisher verifies it.
- `verify_release(statement, signature_b64, archive_path, keys) -> VerifiedRelease`: signature first, then the
  streamed sha256 of the file (constant-time compare); mismatch → `SignatureError("checksum does not match")`.
- Tooling: `generate_keypair() -> (private_pem, public_b64)`, `sign_statement(statement, private_pem) -> b64`,
  `sha256_file(path)`. CLI: `agentos ext-keygen <private-key-file>` (refuses to overwrite; prints the public key)
  and `agentos ext-sign <zip> --key <file> --id --version --publisher` (prints the registry entry fields as JSON).

## Keys
The repository ships `trusted_keys.json` **without keys**: nothing verifies (fail closed) until the owner runs
`agentos ext-keygen`, keeps the private key offline (never in the repo) and adds the public key to the file.

## Security
ed25519 via `cryptography` (already a dependency). Private keys are written with user-only permissions where the OS
supports it and never logged. Verification never trusts registry-supplied keys. Errors never echo signatures or
keys. Comparisons of hashes are constant-time.

## Tests
Canonical statement (stable bytes, field validation); sign → verify round trip; tampered statement (id, version,
publisher, sha256) fails; unknown publisher; wrong key; rotation (second key verifies); malformed signature and keys;
key file loading (bad format refused, shipped file loads and is empty); verify_release checksum match/mismatch on a
temp zip; CLI keygen refuses overwrite and sign prints a verifiable entry.

## Acceptance criteria
- [x] A release verifies only with a shipped publisher key and only for the exact id, version, publisher and file.
- [x] Tampering with any field or byte fails with a clear reason.
- [x] The owner can create a key pair and sign a release with two CLI commands.

## Results
- 22 tests in `tests/test_extension_signing.py` (round trip, replay for each field, unknown publisher, wrong key,
  rotation, malformed signatures and key files, checksum, CLI keygen + sign). `app/extensions` may import
  `cryptography` in `signing.py` only (boundary test). The sidecar bundle ships `trusted_keys.json`.
- 2026-12-18: the first-party publisher key was created (private half on the owner's PC only) and its public half ships in
  `trusted_keys.json`; a test pins the list to that one publisher.
