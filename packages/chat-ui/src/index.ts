/** Chat UI shared by the web frontend and the desktop app (SPEC-P1.7): a headless session hook, a pure model and
 *  token-styled components. Host apps inject the chat service and decide the layout. */
export { ApprovalCard } from './components/ApprovalCard'
export { ChatMessage, Typing } from './components/ChatMessage'
export { Composer } from './components/Composer'
export { Markdown } from './components/Markdown'
export { ThreadSidebar } from './components/ThreadSidebar'
export type { ChatState, Decision, Message } from './model'
export { actionsOf, applyReply, applyStreamEvent, EMPTY_STATE, message, newThreadId, stripEmoji } from './model'
export { type ChatService, useChatSession } from './useChatSession'
