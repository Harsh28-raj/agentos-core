# Frontend (`frontend/`)

React 19 + TypeScript (typecheck on TS 7) + Vite 8 + Tailwind CSS 4 + react-router 7 + lucide-react. A member of the
pnpm workspace (SPEC-P1.2b): it uses `packages/api-client` (every request and API type), `packages/chat-ui` (chat
session + components) and `packages/shared` (brand, tokens, class recipes) like the desktop app; never copy code
between the two apps. Install from the repo root: `pnpm install`.

Commands (in `frontend/`): `npm run dev` (port 5173) · `npm run build` · `npm run lint` · `npm test` (vitest) ·
`npm run check` (lint + TS 7 typecheck + tests + build); from the root: `pnpm frontend:check`.
Deployed on Vercel (root directory `frontend/`): `vercel.json` pins the install (`pnpm@12.25.1`, frozen lockfile,
`--filter "frontend..."`), builds with `vite build` and rewrites all paths to `index.html`. Docker builds from the
repo root (`docker-compose.yml`, `frontend/Dockerfile` + `Dockerfile.dockerignore`).
API base: `VITE_API_BASE_URL` (default `http://localhost:10000`); `src/env.ts` appends `/api/v1` (`apiBase`).
Install link in the out-of-quota banner: `VITE_INSTALL_URL` (default: the GitHub README).

## File map (`src/`)

| Path | Responsibility |
|---|---|
| `main.tsx`, `App.tsx` | Fonts, CSS, `ThemeProvider` → `AuthProvider` → `AppRouter` |
| `routes/AppRouter.tsx` | `/` landing · `/login` `/register` (AuthLayout) · `/dashboard` (ProtectedRoute + AppShell) · `*` → `/` |
| `routes/ProtectedRoute.tsx` | Redirects to `/login` when there is no user; shows Retry / Sign out when the backend could not be reached |
| `layouts/AuthLayout.tsx` | Split auth screen (brand panel + form); redirects logged-in users to `/dashboard` |
| `layouts/AppShell.tsx` | Header (Logo, SystemStatusBar pill, user email, theme toggle, Sign out) + `<Outlet/>` |
| `contexts/authContextValue.ts` + `AuthContext.tsx` | `AuthProvider`: restores session via `/auth/me` (only a 401 logs out; network/5xx errors are retried with back-off, then exposed as `error` + `retry()`), `login(user, token)`, `logout()`, listens for the global logout event |
| `hooks/useAuth.ts` | `useAuth()` |
| `hooks/useDashboardData.ts` | `useThreadLogs(threadId, refreshKey)`, `useSystemStatus()` (polls every 60 s) |
| `lib/api.ts` | `api`: the one `createApiClient` of the web app (`api.auth`, `api.chat`, `api.system`, `api.integrations`), base URL from `env.ts`, token from `localStorage.access_token` (`TOKEN_KEY`); a 401 on a request that carried a token (except `/auth/login`) dispatches `agentos:logout` (`AUTH_LOGOUT_EVENT`). `webClientConfig()` is the injectable, tested part |
| `env.ts` | `API_BASE_URL`, `INSTALL_URL` |
| `shared/brand` (package) | The product name in one place (D-31); every visible "AgentOS" reads `BRAND.name`, and `vite.config.ts` fills `%BRAND_NAME%` / `%BRAND_TAGLINE%` / `%BRAND_DESCRIPTION%` in `index.html` |
| `api-client` (package) | API types: `ChatReply`, `InterruptData`, `StreamEvent`, `LogEntry`, `SystemStatus`, `Usage`, `User`, … |
| `pages/InsightsPage.tsx` | `/insights`: **AI spending** (`UsageSection`) on top, then **Assistant activity**: 7/30-day stat tiles (turns, average and p95 response time, tokens, approvals, fallback answers, errors, tracing), tokens-per-day `ColumnChart`, most used tools |
| `components/insights/UsageSection.tsx` | AI spending from `GET /usage/summary`: Today / This week / This month; tiles (spend, requests, saved by caching, forecast), budget meter (fill by severity ok → warning → over, 80% marker, icon + text, `role="meter"`), spend-per-day chart, ranked breakdown by source / model / project (top 8 + "more"), notes (API-equivalent prices, unpriced models, Claude Code only in desktop mode) |
| `components/insights/WasteCard.tsx` | "Where you could save" from `GET /usage/waste`: up to 5 insights (title, evidence, "up to $"), each kind's fix shown once, total "up to $X of $Y", empty state; loads on its own so it never blocks the spending numbers |
| `components/insights/ColumnChart.tsx` | Shared single-series column chart (dataviz specs): drawn at the container's real width (`ResizeObserver`) so labels stay 11 px on phones, ≤ 24 px bars with a rounded data end, recessive grid, hover / keyboard-focus tooltip with a full-column hit target, table view. Colour: validated `chart-1` |
| `components/insights/format.ts` | `niceMax`, `compact`, `fmtUsd` |
| `pages/DashboardPage.tsx` | Owns `threadId` (localStorage `agentos_thread_<userId>`), `refreshKey` and the thread list (`useThreads`); three columns on desktop (conversations · chat · tools), drawer + stacked panels on mobile |
| `ThreadSidebar` (chat-ui) | Conversation history: New chat, conversations grouped Today / Yesterday / Previous 7 days / Older, active highlight, inline rename, delete. Desktop column; drawer on smaller screens |
| `components/dashboard/ChatPanel.tsx` | chat-ui `useChatSession` (history + pending approvals, streaming, approvals, clear, upload; reloads the thread on `409`) with chat-ui `ChatMessage` / `Typing` / `ApprovalCard` / `Composer`, injected `chat` service (`api.chat`), remounted per thread (`key={threadId}`). Web-only parts: header, suggestions, quota counter. When today's messages reach the quota (`/system/usage`), a `QuotaBanner` replaces the composer: reset time in local time + countdown, why the demo has a limit, and an "Install AgentOS" link (`VITE_INSTALL_URL`); suggestion buttons are disabled; pending approvals still work (they don't count as messages) |
| `Markdown` (chat-ui) | Minimal markdown for agent replies (bold, italic, code, code blocks, headings, lists, http(s)/mailto links). Builds React elements only — no raw HTML, no `javascript:` links — because replies can quote untrusted email/web text. No third-party dependency |
| `ApprovalCard` (chat-ui) | Shows **every** pending action (`interrupts`); Approve/Reject apply to all; Edit one action (only changed fields, empty editable fields from `EDITABLE` can be filled; `draft_id` read-only); sends the shown ids |
| `components/dashboard/ToolStatus.tsx` | Real tool status + Connect/Disconnect Google; after OAuth reads `#google_code/google_state` and calls `googleComplete`, or `?google=error` |
| `components/dashboard/TaskBoard.tsx` | "Tool activity" from the audit log (status `failed` decided by the server; paused attempts hidden once resumed) |
| `components/dashboard/MemoryViewer.tsx` | "Episodic memory": approval decisions and tool results from the audit log |
| `components/system/SystemStatusBar.tsx` | Health pill: agent online/offline (dot + text) and active/total tools |
| `components/common/*` | `Card` (icon + title + action), `StatusBadge` (icon + text, never colour alone), `Logo` |
| `pages/LandingPage.tsx` | Product page: hero, static product preview, features, how it works, approval/control section, CTA. Follows the theme |
| `pages/LoginPage.tsx`, `RegisterPage.tsx`, `AuthFields.tsx` | Auth forms: labelled fields, show/hide password, inline hint, error alert (server messages shown verbatim, cleared on edit) |
| `theme/themeContext.ts`, `ThemeProvider.tsx`, `useTheme.ts` | `light`/`dark` in localStorage, toggles `.dark` on `<html>` |
| `index.css` | Imports `shared/tokens.css` (tokens light + dark: `canvas`, `surface`, `subtle`, `line`, `line-strong`, `fg`, `fg-muted`, `fg-subtle`, `accent`, `accent-fg`, `accent-text`, `warning`, `danger`, `info`, `chart-1`; fonts; animations; `prefers-reduced-motion`), `@source`s the package folders so their classes are generated, then the web-only base styles (cursor, focus ring, selection, scrollbars). `shared/ui` holds the button / input / focus-ring class recipes |
| `lib/api.test.ts`, `components/dashboard/ChatPanel.test.tsx` | vitest + Testing Library (jsdom, `test/setup.ts`) |

## Data flow on the dashboard

```
DashboardPage(threadId, refreshKey)
 ├─ ChatPanel ── useChatSession(api.chat): history(threadId) on mount (remounted per thread)
 │             ── stream(...)  → events update messages/status/pending
 │             ── approve(...) → reply + maybe next pending
 │             └─ onActivity() → refreshKey++  (re-fetches logs)
 ├─ ToolStatus ── useSystemStatus(), Google status (api.integrations)
 ├─ TaskBoard  ┐
 └─ MemoryViewer┘── useThreadLogs(threadId, refreshKey) (one shared fetch)
```

Stream handling: `token` events are shown live; the `done.reply` replaces them (tokens can include
intermediate worker output; text that could be a tool call printed as JSON is held back by the server). `hitl_pause` shows the pause message and the ApprovalCard.

## Theme

Class-based dark mode (`.dark` on `<html>`). Every page, including the landing page, uses only the semantic tokens
from `index.css`, so light and dark come from one set of components. Tokens are plain colours
(`--color-accent: rgb(var(--accent))`): Tailwind v4 derives opacity variants (`bg-accent/12`) with `color-mix`.
Do not use the Tailwind v3 `<alpha-value>` placeholder — v4 emits it as invalid CSS and the colour silently disappears.

Design direction (from ui-ux-pro-max: "AI-Native UI" on a developer-tool dark palette): conversation first, user
messages right-aligned, assistant replies with an avatar and markdown, typing indicator with the live step, composer
always visible (Enter sends, Shift+Enter new line, IME-safe), status never shown by colour alone, SVG icons only
(Lucide), visible focus rings, `cursor-pointer` on interactive elements, reduced motion respected. Fonts (variable, `@fontsource-variable/*`): Space Grotesk
(headings), Manrope (body and chat), JetBrains Mono (timestamps, code).

## Conventions

- Fetch through `api` (`src/lib/api.ts`) only (auth header, error parsing and 401 handling are there). New calls
  and types go into `packages/api-client`, shared UI into `packages/chat-ui` / `packages/shared`.
- Contexts live in `*Value.ts`/`*Context.ts` files separate from provider components (react-refresh lint rule).
- No `any`; lint must pass (`npm run lint`).
