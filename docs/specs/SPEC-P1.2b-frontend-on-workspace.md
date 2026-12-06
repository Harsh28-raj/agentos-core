# SPEC-P1.2b: web frontend on the pnpm workspace packages

**Step:** P1.2b · **Status:** done (21f150a) · **FINAL_PLAN:** §3 (one shared client for both apps) · **Decisions:** D-31

## Goal
The web demo (`frontend/`, Vercel) uses the same TypeScript code as the desktop app: `api-client` for every request,
`chat-ui` for the chat, `shared` for brand, tokens and class recipes. Its own copies are deleted, so a fix to the
client or the chat lands in both apps at once. The Vercel preview build keeps passing.

## Non-goals
- No visual or behaviour change to the web app beyond what the shared components already do (they are newer
  copies of the web components: e.g. the approval card also knows extension tools).
- No TanStack Query migration of the web hooks; no dependency refresh beyond pinning (P0.6).
- No change to `apps/desktop/` or to existing lines of `packages/api-client/` (another session edits them).

## User flows (end to end)
1. Visitor opens the Vercel URL → same landing / login / dashboard as before. Requests go through
   `createApiClient` with the base URL from `VITE_API_BASE_URL` (`apiBase()` appends `/api/v1`) and the token
   from `localStorage.access_token`.
2. Session expires → any request with a token gets 401 → the client calls `onUnauthorized` → the web app
   dispatches `agentos:logout` → `AuthProvider` clears the token. A failed `/auth/login` (wrong password) does
   not log out.
3. Chat: `ChatPanel` = `useChatSession` (history, streaming send, approvals, clear, upload) + chat-ui
   `ChatMessage` / `Typing` / `ApprovalCard` / `Composer`, plus the web-only header, suggestions, daily-quota
   counter and out-of-quota banner. Switching threads remounts the panel (`key={threadId}`), so the old
   conversation never shows under the new id. Errors (backend down, 409 on a stale approval) show as alerts,
   as before.

## Contract
- No HTTP change. Web-only module `src/lib/api.ts`:
  - `TOKEN_KEY = 'access_token'`, `AUTH_LOGOUT_EVENT = 'agentos:logout'` (stored key and event name unchanged).
  - `webClientConfig({ baseUrl, storage, events }): ClientConfig`: pure factory (injected storage and event
    target) so it is unit-tested without globals.
  - `api: ApiClient`: the one client of the web app, built from `API_BASE_URL`, `localStorage`, `window`.
- `frontend/package.json` depends on `api-client`, `chat-ui`, `shared` as `workspace:*`; every dependency pinned
  exactly; `typecheck` runs TypeScript 7 like the other workspace projects.

## Design
| Before (frontend copy) | After |
|---|---|
| `services/apiClient.ts`, `authService.ts`, `chatService.ts` | `api-client` via `src/lib/api.ts` (`api.auth`, `api.chat`, `api.system`, `api.integrations`) |
| `types/index.ts`, `types/auth.ts` | `api-client` types |
| `components/dashboard/{ApprovalCard,Markdown,ThreadSidebar}.tsx`, ChatPanel's message/typing/composer/state code | `chat-ui` |
| `components/common/ui.ts`, `brand.ts`, the token block of `index.css` | `shared/ui`, `shared/brand`, `shared/tokens.css` |
| `@fontsource/*` static weights | `@fontsource-variable/*` (the families `shared/tokens.css` names first, same as desktop) |

Kept web-only: `env.ts` (`API_BASE_URL`, `INSTALL_URL`), landing/auth pages, insights charts and their
formatters (`fmtUsd` shows `—` / `<$0.01`, unlike `shared/format.formatUsd`), the web-only base styles in
`index.css` (cursor, selection, scrollbars). Tailwind scans the package sources with `@source`, so classes that
only appear in `chat-ui` / `shared` are generated.

Build plumbing: `pnpm-workspace.yaml` lists `frontend`; `frontend/package-lock.json` is deleted (one lockfile);
CI's frontend job installs with pnpm; `frontend/vercel.json` pins the install (`pnpm@12.25.1`, frozen lockfile,
only `frontend` and its workspace deps) because the Vercel project's root directory is `frontend/`; the Docker
image builds from the repo root (`docker-compose.yml` context `.`, `frontend/Dockerfile.dockerignore`).

## Concurrency, caching, performance
Measured with `vite build` (gzip), before → after: JS 101.72 → 112.46 kB, CSS 23.39 → 14.04 kB (fewer
`@font-face` rules with variable fonts), woff2 files 20 / 177 kB → 13 / 205 kB (only the latin subset loads).
Of the JS, chat-ui is 6.7 kB and api-client 1.8 kB; the rest of the growth comes from newer pinned React / lucide
/ router versions. Trimming the JS is deferred (owner, 2026-12-06: a small matter, look at it later).

## Security and privacy
Unchanged: token only in `localStorage.access_token`, bearer header only to `API_BASE_URL`, markdown renders
React elements only (no raw HTML, no `javascript:` links).

## Tests
- `src/lib/api.test.ts`: the request carries the stored token and hits `<base>/api/v1/...`; a 401 with a token
  dispatches `agentos:logout`; a 401 on `/auth/login` does not; no token → no logout event.
- `src/components/dashboard/ChatPanel.test.tsx` (fake chat service): stored history renders through chat-ui;
  a suggestion fills the composer; out of quota → the banner replaces the composer and suggestions are disabled;
  sending clears the composer and streams the reply.
- Existing chat-ui and api-client tests still pass; `npm run check` (lint, TS 7 typecheck, tests, build).
- Vercel: the preview deployment for the pushed commit reports success (GitHub commit status `Vercel`), and the
  same install + build commands pass in a clean clone.

## Acceptance criteria
- [x] `frontend/src` has no `services/`, `types/`, `brand.ts`, `components/common/ui.ts`,
      `components/dashboard/{ApprovalCard,Markdown,ThreadSidebar}.tsx`; nothing imports them.
- [x] Every request goes through `api-client`; 401 handling as in flow 2 (tests).
- [x] ChatPanel uses `useChatSession` + chat-ui components; quota banner and suggestions still work (tests).
- [x] `cd frontend && npm run check`, `pnpm --filter api-client check`, `pnpm --filter chat-ui check`,
      `pnpm --filter desktop check` green.
- [x] Clean-clone Vercel install + build passes.
- [ ] Vercel preview of the pushed commit is green (checked after the push).
- [x] FRONTEND.md, STEPS, STATUS updated.
