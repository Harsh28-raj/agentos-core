import type { ApprovalAction, ChatReply, InterruptData, PendingAction, StreamEvent } from 'api-client'

/** One line in the conversation. `system` lines are notices (errors are alerts, info is a status). */
export interface Message {
  id: string
  role: 'user' | 'agent' | 'system'
  content: string
  tone?: 'error' | 'info'
}

/** What the user chose on the approval card. `interruptId` names the action `updatedArgs` applies to (EDIT). */
export interface Decision {
  action: ApprovalAction
  updatedArgs?: Record<string, unknown>
  interruptId?: string
}

/** Everything the chat view shows. Pure data: updated only by the functions below. */
export interface ChatState {
  messages: Message[]
  pending: PendingAction[] | null
  /** Live step shown under the messages ("Planning", "Using web search"); empty when idle. */
  status: string
}

export const EMPTY_STATE: ChatState = { messages: [], pending: null, status: '' }

/** The server prefixes some notices with an emoji; the UI shows a proper icon instead. */
export const stripEmoji = (text: string) => text.replace(/^(?:\p{Extended_Pictographic}|\u{FE0F}|\s)+/u, '')

let nextId = 0
export function message(role: Message['role'], content: string, tone?: Message['tone']): Message {
  return { id: `${Date.now()}-${nextId++}`, role, content: role === 'user' ? content : stripEmoji(content), tone }
}

/** Every pending action. Older servers only sent the first one as `interrupt_data`. */
export function actionsOf(interrupts: PendingAction[] | undefined, first: InterruptData | undefined): PendingAction[] | null {
  if (interrupts && interrupts.length) return interrupts
  return first && Object.keys(first).length ? [{ id: '', data: first }] : null
}

/** Replaces the live agent message (`agentId`) or appends `next`. */
function upsert(messages: Message[], agentId: string, next: Message): Message[] {
  return [...messages.filter((m) => m.id !== agentId), next]
}

/** Applies one SSE event of a running turn. `agentId` identifies the message the live tokens stream into;
 *  `streamed` is the text received so far (the caller keeps it). */
export function applyStreamEvent(state: ChatState, event: StreamEvent, agentId: string, streamed: string): ChatState {
  switch (event.type) {
    case 'thinking':
      return { ...state, status: 'Planning' }
    case 'route':
      return { ...state, status: event.content }
    case 'tool_start':
      return { ...state, status: `Using ${event.tool.replace(/_/g, ' ')}` }
    case 'token':
      return { ...state, messages: upsert(state.messages, agentId, { id: agentId, role: 'agent', content: streamed }) }
    case 'hitl_pause':
      return {
        ...state,
        messages: upsert(state.messages, agentId, message('agent', event.content)),
        pending: actionsOf(event.interrupts, event.pending_args),
      }
    case 'done':
      // The final answer replaces the live tokens (which can include intermediate agent steps)
      return {
        ...state,
        messages: upsert(state.messages, agentId, { id: agentId, role: 'agent', content: event.reply }),
        pending: null,
      }
    case 'error':
      return { ...state, messages: upsert(state.messages, agentId, message('system', event.content, 'error')) }
    default:
      return state
  }
}

/** Applies a non-streamed reply (approval result). */
export function applyReply(state: ChatState, reply: ChatReply): ChatState {
  return {
    ...state,
    messages: [...state.messages, message('agent', reply.reply)],
    pending: reply.hitl_interrupt ? actionsOf(reply.interrupts, reply.interrupt_data) : null,
  }
}

/** A new conversation id (`t_<time><random>`, matches the server's `^[A-Za-z0-9_-]{1,64}$`). */
export function newThreadId(): string {
  return `t_${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`
}
