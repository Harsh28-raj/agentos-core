# SPEC-P1.7: Desktop chat (shared chat-ui package)

**Step:** P1.7 · **Status:** done · **FINAL_PLAN:** §2 (core: multi-agent chat, HITL) · **Arch:** SPEC-000 · **Rules:** CLAUDE.md 2, 3

## Goal
Chat with the assistant inside the desktop app: conversations list, live streaming, and the same Confirm / Reject /
Edit approval card as the web app, with the chat logic written once for both apps.

## Non-goals
Moving the web `frontend/` onto `chat-ui` (P1.2b, with a Vercel preview check). Quota banner and Google connect
(web-only). Radial menu / overlay chat (P6).

## Reuse
`packages/chat-ui` takes the web app's chat: `ApprovalCard`, `Markdown`, `ThreadSidebar` moved unchanged except
imports (`shared/ui` class recipes, `api-client` types); ChatPanel's logic split into a pure model and a hook.

## Design
| Unit | Responsibility |
|---|---|
| `chat-ui/model.ts` | `Message`, `Decision`, `ChatState`; pure `applyStreamEvent` (thinking/route/tool_start/token/hitl_pause/done/error), `applyReply`, `actionsOf`, `stripEmoji`, `newThreadId` |
| `chat-ui/useChatSession` | History load (pending approvals included), streaming `send`, `decide` (sends the shown interrupt ids; 409 → reload), `clear`, `upload`; chat service injected, `null` until the backend is ready |
| `chat-ui` components | `ChatMessage`, `Typing`, `Composer` (IME-safe Enter, Shift+Enter, auto-grow, attach), `ApprovalCard`, `Markdown` (no raw HTML, no `javascript:` links), `ThreadSidebar` |
| desktop `features/chat` | `ChatPanel` layout (sidebar + messages + composer, suggestions when empty, backend status until ready), `threads.ts` (TanStack Query list, rename/delete mutations, active thread remembered in localStorage as a UI convenience), delete confirmation via the native dialog (`confirmAction`, `dialog:allow-ask`) |

## CRUD matrix
| Entity | Create | Read | Update | Delete |
|---|---|---|---|---|
| Conversation | first message on a new `t_<id>` | `GET /chat/threads`, `GET /chat/history/{id}` | rename `PATCH /chat/threads/{id}` | `DELETE /chat/history/{id}` (native confirm) |
| Approval | server pause | in history + stream | EDIT changed fields only | REJECT |

## Security
Identity and scoping stay on the server (local token). Agent text is untrusted: `Markdown` builds React elements
only. Approvals always go through `POST /chat/approve` with the shown interrupt ids (CLAUDE.md rules 2, 3).

## Tests
chat-ui (9): reducer for every event, history + streaming send, no service → no-op, 409 reload, edit sends only
changed fields, approve/reject all, markdown safety. Desktop (2): list + stream + pause + approve (threads refreshed),
backend-not-ready state. `chat-ui` compiles with `noUncheckedIndexedAccess` like the desktop app.

## Acceptance criteria
- [x] Chat works against the real API contract (fake client in tests; same endpoints as the web app).
- [x] One implementation of chat logic and components (`chat-ui`); desktop lint, TS 7, 28 tests, e2e green.
