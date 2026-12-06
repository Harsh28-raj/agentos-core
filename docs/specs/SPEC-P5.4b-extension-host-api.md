# SPEC-P5.4b: Extension → core host API (permission-checked) + `calendar` built-in

**Step:** P5.4b · **Status:** done · **FINAL_PLAN:** §5 (permissions enforced where the core mediates), §6.4 ·
**Decision:** D-48 · **Needs:** P5.4a, P3.1

## Goal
Extensions can use Gmail / Calendar only through the core, which checks the manifest permission on every call. First
user: the `calendar` built-in with the read-only tool `calendar_agenda(day)`, so chat can answer "what's on
tomorrow, when am I free?". Mail (P5.2) adds its endpoints on the same API.

## Non-goals
- Gmail endpoints (P5.2), notifications (later); write actions through the host API.
- Server mode (extensions are desktop only).

## Design
- `app/extensions/host_api.py`: `HostTokens`: `issue(ext) -> token` (32 random bytes, url-safe; replaces any earlier
  token of that extension), `resolve(token) -> LoadedExtension | None` (lookup by SHA-256 of the token),
  `revoke(ext_id)`. `MEDIATED = {"gmail", "calendar", "notifications"}`; `HostAccess(tokens, base_url)`;
  `host_env(access, ext) -> dict` gives `<ENV_PREFIX>_EXTENSION_HOST_URL` + `_TOKEN` only to extensions declaring a
  mediated permission (others get nothing).
- Supervisor: `SupervisorOptions.host` (`HostAccess | None`); `_launch` adds `host_env` to the child env
  (`build_launch(..., extra_env)`); a stopped / crashed extension's token is revoked.
- `deps.get_extension_caller` (desktop only): `X-Extension-Token` → `app.state.host_tokens.resolve` → 401 if unknown;
  user = the local desktop user (same lookup as the local-token path) → `ExtensionCaller(ext, user)`.
- `app/routers/ext_host.py` (`/api/v1/ext-host`, desktop only): `GET /calendar/agenda?day=` → `require(ext,
  "calendar")` (403 `PermissionDenied`) → the same `CalendarAgenda` as `/calendar/agenda` (P5.4a) for the local user.
- Base URL: `http://127.0.0.1:<PORT>`; `agentos serve` sets `PORT` from `--port` before the app loads
  (`config.PORT`, default 10000).
- `extensions/calendar` (core runtime, `permissions: ["calendar"]`, `read_only_tools: ["calendar_agenda"]`): module
  `calendar_ext`, `HostClient` from the env (httpx, 15 s timeout), tool `calendar_agenda(day="today"|"tomorrow")`
  returns the agenda JSON; not configured / host error → a plain error message.

## Security
Tokens: random, per extension, per start, in memory only, compared by hash; never logged. The host API acts only as
the local user, only for declared permissions, read-only, desktop only (localhost + Host check as for all requests).
An extension without a mediated permission gets no token at all. Google credentials never leave the core.

## Tests
HostTokens issue / resolve / replace / revoke; host_env only for mediated permissions; supervisor passes the env and
revokes on stop; API: unknown token 401, undeclared permission 403, declared → agenda for the local user, server mode
404; the extension: client builds the request with the token, tool output and error text (fake transport); manifest
valid; no config import in `calendar_ext`.

## Acceptance criteria
- [x] An extension gets Calendar data only through the host API and only with the `calendar` permission.
- [x] Chat can call `calendar_agenda` (read-only, no approval) through the `calendar` built-in (tool tested over a
  fake transport; not yet run in the installed app against a real calendar).

## Results
- 14 tests (`tests/test_extension_host_api.py`); the core-runtime "no config import" guard now covers `calendar_ext`;
  runner / supervisor / permissions / page / agent / desktop-mode tests unchanged and green (118 passed together).
- The extension-side client is shared: `app/extensions/host_client.py` (`HostClient`, `HostUnavailable`).
