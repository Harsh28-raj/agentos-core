# SPEC-P5.1b: Connect Google from the desktop app (installed-app OAuth, PKCE, loopback)

**Step:** P5.1b (split from P5.2: Mail and Calendar need it) · **Status:** done · **FINAL_PLAN:** §6.1 ·
**Architecture:** SPEC-P5.1 (tokens in the keychain), SECURITY.md (OAuth state)

## Goal
In the desktop app, Settings → Google → Connect opens Google's consent page in the default browser; after the user
agrees, the tokens land in the OS keychain and the card shows "Connected". No web dashboard, no server, no copying
codes.

## Non-goals
- Shipping a Google client id with the app (needs a verified Google Cloud app: owner, before launch). Until then the
  user creates a "Desktop app" OAuth client and enters it (below).
- The server (web) flow: unchanged.

## Design
- Configuration (desktop): `google_client_id` in `config.toml` (→ `GOOGLE_CLIENT_ID`; a settings_store `Setting`,
  entered on the Google card while not configured, so it is written above the `[app]` table where it is read); the client secret in the
  keychain entry `google_client_secret` (→ `GOOGLE_CLIENT_SECRET` at start, like the AI keys; `config.toml` refuses
  secret-looking names). New provider `google` in `desktop.PROVIDERS` so `agentos keys set google` and the Settings
  key list can store it. Installed-app client secrets are not confidential by Google's own rules, but they stay out
  of plain files anyway.
- `app/core/google_desktop_auth.py` — `DesktopSignIn(make_flow, clock)`:
  - `start(user_id, redirect_uri) -> url`: a fresh `state` (32 random bytes), a PKCE verifier (S256), consent URL
    (`access_type=offline`, `prompt=consent`); the pending entry `{user_id, verifier, redirect_uri, created}` is kept
    in memory for 10 minutes; at most 5 pending (oldest dropped).
  - `finish(state, code) -> user_id`: pops the entry (single use; unknown/expired → `SignInExpired`), exchanges the
    code with the same verifier and redirect URI, returns the token info for the store.
- Router additions (`routers/integrations.py`, desktop only):
  - `POST /integrations/google/desktop/start` (auth) → `{url}`; redirect URI =
    `http://127.0.0.1:<this backend's port>/api/v1/integrations/google/desktop/callback`; the backend asks the
    platform to open the URL (`Platform.open_url`, https Google URLs only); 503 when the client is not configured.
  - `GET /integrations/google/desktop/callback?code&state[&error]` (no auth: the browser has no token; the single-use
    state from an authenticated `start` is the proof) → a small HTML page: "Connected, you can close this tab" or
    "Sign-in failed / expired, try again from the app". Tokens are saved with `token_store()` for the user who
    started the flow.
  - `GET /status` reports `configured` from the desktop config in desktop mode.
- `Platform.open_url(url)`: base `Unsupported`; Windows `os.startfile(url)`. Router refuses anything that is not
  `https://accounts.google.com/`.
- Desktop: `features/settings/GoogleSection.tsx`: status (not configured → how to set it up; connected →
  Disconnect), Connect → `start`, then polls `/status` every 2 s for up to 10 minutes while showing "Finish in your
  browser". api-client `integrations.googleDesktopStart()`.

## Security
State is unguessable, single-use, 10-minute, bound to the user who started it; PKCE stops a stolen code from being
redeemed elsewhere; the callback is reachable only on 127.0.0.1 (desktop mode binds localhost and checks the Host
header); the HTML pages echo nothing from the request. Tokens never appear in responses or logs.

## Tests
Sign-in: start stores a pending entry with a verifier and returns Google's URL with `code_challenge`; finish uses the
same verifier and redirect, is single use, refuses unknown and expired states; pending cap. API: start (desktop only,
503 unconfigured, opens only the Google URL), callback success saves via the store for the starting user, error /
expired / missing params → failure page and nothing saved, status `configured`. Platform `open_url` unsupported on
the base. Panel: not configured message, Connect → start → polling → Connected, Disconnect.

## Acceptance criteria
- [x] Connect from Settings stores the tokens in the keychain after browser consent; Disconnect removes them
  (covered by tests with a fake flow and keychain; not yet tried against a real Google account).
- [x] The callback can't be used without a pending, unexpired, single-use state started by the app.

## Results
- Backend: `tests/test_google_desktop.py` (sign-in state, PKCE, single use, expiry, cap; start/callback/status API;
  `open_url` unsupported on the base) green with `test_settings.py`, `test_desktop_mode.py`, `test_doctor.py`
  (74 passed). Settings key list now includes `google`.
- Desktop: `GoogleSection.test.tsx` (setup hint, Connect → start → polling → Connected and polling stops, time
  limit, Disconnect); api-client test for `googleDesktopStart()`.
- **Owner action:** create a Google Cloud "Desktop app" OAuth client, set `google_client_id` in `config.toml`, save
  the secret in Settings, restart, then Connect once by hand.
