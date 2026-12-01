# SPEC-P1.2: Shared TypeScript API client (`packages/api-client`)

**Step:** P1.2 (a: package + desktop; b: web frontend) · **Status:** a done, b todo · **FINAL_PLAN:** §3, §12 rule 3 · **Arch:** SPEC-000

## Goal
One typed client for the backend API used by both the desktop app and the web frontend, so types, error handling
and the SSE stream parser exist once.

## Non-goals
New endpoints. Changing the web app's behaviour. P1.2b moves `frontend/` onto pnpm + this package and deletes its
copies (`src/services/*`, `src/types/*`); it needs a Vercel preview build check first (the live demo deploys from
`main`, previews from every branch).

## Contract
`createApiClient(config: ClientConfig) → { http, auth, chat, system, integrations }`
- `ClientConfig = { baseUrl: () => string, token: () => string | null, onUnauthorized?: (endpoint) => void, fetch? }`:
  functions so a new port/token is used on the next request; nothing reads globals or storage (dependency inversion).
- `http.get/post/patch/delete<T>` (JSON, `FormData`/`URLSearchParams` sent as-is), `http.send` (raw, for streams).
  Errors → `ApiError(status, message)` with FastAPI `detail` flattened; `onUnauthorized` only when a token was sent.
- Services mirror `frontend/src/services/*` one-to-one (same names and payloads), so P1.2b is a drop-in swap.
- `readSse(body, onData)`: frames split across chunks, malformed frames skipped, last frame flushed.
- `apiBase(url)`: appends `/api/v1` once.

## Desktop wiring
`ApiProvider` (in `main.tsx`) owns the one `useBackendStatus()` subscription and exposes `useApi() → {status,
client}`. The client is created once; a `Connection` holder (updated in a layout effect, which runs before children's
data-fetching effects) supplies the current URL and token, so a backend restart keeps the same client and cache.
`client` is `null` unless the backend is `ready`.

## Tests
Package (8): base URL, token per request, token change after restart, FastAPI errors, 401 only with a token,
FormData, streaming chat, SSE edge cases. Desktop (2): no client until ready; one client across restarts using the
latest port + token.

## Acceptance criteria
- [x] a: `pnpm --filter api-client check` and `pnpm --filter desktop check` green; CI runs both.
- [ ] b: `frontend/` uses the package (pnpm workspace member), its own copies deleted, `npm run check` equivalent
      green, Vercel preview build of the branch green.
