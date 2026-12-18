/* Desktop conversation layout and actions (SPEC-P1.7, SPEC-P1.10d). */
import { Composer, ThreadSidebar, useChatSession } from 'chat-ui'
import { CalendarDays, CloudSun, Mail, MessageSquare, PanelLeft, Search, Sparkles } from 'lucide-react'
import { useReducedMotion } from 'motion/react'
import { type ReactNode, useEffect, useId, useRef, useState } from 'react'
import { BRAND } from 'shared/brand'

import { EmptyState } from '../../components/EmptyState'
import { PageHeader } from '../../components/PageHeader'
import { StatTile } from '../../components/StatTile'
import { cx, ui } from '../../components/ui'
import { WorkspacePage } from '../../components/WorkspacePage'
import { useApi } from '../../lib/api/useApi'
import { onChatDraft, takeChatDraft } from '../../lib/chatDraft'
import { confirmAction } from '../../lib/tauri'
import { BackendStatusCard } from '../backend/BackendStatusCard'
import { ChatTranscript } from './ChatTranscript'
import { useThreads } from './threads'
import './chat-workspace.css'

const SUGGESTIONS = [
  { icon: Mail, text: 'Summarise my unread emails from today' },
  { icon: CalendarDays, text: 'Am I free tomorrow between 3pm and 5pm?' },
  { icon: CloudSun, text: "What's the weather in Delhi right now?" },
  { icon: Search, text: 'Search the web for the latest AI agent news' },
]

export function ChatPanel() {
  const { client, status } = useApi()
  const threads = useThreads()
  const session = useChatSession({ chat: client?.chat ?? null, threadId: threads.activeId, onActivity: threads.refresh })
  const [historyOpen, setHistoryOpen] = useState(true)
  const historyId = useId()
  const reducedMotion = useReducedMotion()
  const [draft, setDraft] = useState(takeChatDraft)
  useEffect(() => onChatDraft(() => setDraft(takeChatDraft())), [])
  const listRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const list = listRef.current
    if (list) list.scrollTo({ top: list.scrollHeight, behavior: reducedMotion ? 'auto' : 'smooth' })
  }, [reducedMotion, session.messages, session.status, session.pending])

  const send = (text: string) => {
    setDraft('')
    void session.send(text)
  }

  const remove = async (id: string) => {
    const title = threads.threads.find((t) => t.thread_id === id)?.title ?? 'this conversation'
    if (!(await confirmAction(`Delete "${title}"? This cannot be undone.`, 'Delete conversation'))) return
    await threads.remove(id)
    if (id === threads.activeId) threads.startNew()
  }

  if (!client) {
    return (
      <WorkspacePage>
        <ChatHeader />
        {status
          ? <BackendStatusCard status={status} />
          : <p className="glass-panel rounded-xl p-4 text-fg-muted">Chat works inside the desktop app.</p>}
      </WorkspacePage>
    )
  }

  // An upload in a new conversation shows its reading status instead of the welcome.
  const empty = session.messages.length === 0 && !session.pending && !session.busy
  return (
    <WorkspacePage className="workspace-chat">
      <ChatHeader historyOpen={historyOpen} historyId={historyId} onToggleHistory={() => setHistoryOpen((open) => !open)}
                  stats={<ChatStats conversations={threads.loaded ? threads.threads.length : undefined}
                                    messages={session.messages.length} state={chatState(session)} />} />
      <div className="chat-body" data-history-open={historyOpen}>
        <aside id={historyId} aria-label="Chat history" hidden={!historyOpen} className="glass-panel chat-history">
          <ThreadSidebar
            threads={threads.threads}
            loaded={threads.loaded}
            activeId={threads.activeId}
            busy={session.busy}
            onSelect={threads.select}
            onNew={threads.startNew}
            onRename={threads.rename}
            onDelete={remove}
          />
        </aside>
        <section aria-label="Active conversation" className="glass-panel chat-conversation">
          <div ref={listRef} aria-live="polite" className="min-h-0 flex-1 overflow-y-auto px-4 py-5 sm:px-6">
            {empty
              ? <ChatWelcome onDraft={setDraft} />
              : <ChatTranscript session={session} className="mx-auto max-w-3xl space-y-5" />}
          </div>
          <div className="chat-composer border-t border-line px-3 py-3 sm:px-4">
            <div className="mx-auto max-w-3xl">
              <Composer
                value={draft}
                onChange={setDraft}
                onSend={send}
                onAttach={(file) => void session.upload(file)}
                busy={session.busy}
                placeholder={session.pending ? 'Reply "yes" or "no", or use the buttons above…' : `Ask ${BRAND.name} anything…`}
              />
            </div>
          </div>
        </section>
      </div>
    </WorkspacePage>
  )
}

const CHAT_STATE = {
  ready: { text: 'Ready', hint: 'Ask anything', tone: 'good' },
  busy: { text: 'Working…', hint: 'Answering now', tone: undefined },
  approval: { text: 'Needs you', hint: 'An action waits for approval', tone: 'warning' },
} as const

type ChatState = keyof typeof CHAT_STATE

function chatState(session: { pending: unknown; busy: boolean }): ChatState {
  if (session.pending) return 'approval'
  return session.busy ? 'busy' : 'ready'
}

interface ChatStatsProps {
  /** Undefined until the history has loaded. */
  conversations: number | undefined
  messages: number
  state: ChatState
}

function ChatStats({ conversations, messages, state }: ChatStatsProps) {
  const { text, hint, tone } = CHAT_STATE[state]
  return (
    <>
      <StatTile label="Conversations" value={conversations ?? '—'} hint="Saved on this computer" />
      <StatTile label="This chat" value={messages} hint={messages === 1 ? 'message' : 'messages'} />
      <StatTile label="Assistant" value={text} hint={hint} tone={tone} />
    </>
  )
}

interface ChatHeaderProps {
  historyOpen?: boolean
  historyId?: string
  onToggleHistory?: () => void
  stats?: ReactNode
}

function ChatHeader({ historyOpen, historyId, onToggleHistory, stats }: ChatHeaderProps) {
  return (
    <PageHeader icon={MessageSquare} title="Chat" description="Talk to your assistant and revisit your conversations." stats={stats}>
      {onToggleHistory && (
        <button type="button" aria-expanded={historyOpen} aria-controls={historyId}
                className={cx(ui.button, ui.secondary)} onClick={onToggleHistory}>
          <PanelLeft aria-hidden className="size-4" />
          Conversations
        </button>
      )}
    </PageHeader>
  )
}

function ChatWelcome({ onDraft }: { onDraft: (draft: string) => void }) {
  return (
    <div className="mx-auto flex min-h-full max-w-xl flex-col items-center justify-center text-center">
      <EmptyState icon={Sparkles} title="What can I do for you?">
        Actions that require approval wait for you to review them.
      </EmptyState>
      <div className="mt-2 grid w-full gap-2 sm:grid-cols-2">
        {SUGGESTIONS.map(({ icon: Icon, text }) => (
          <button key={text} type="button" onClick={() => onDraft(text)}
                  className="glass-panel glass-tile chat-suggestion flex cursor-pointer items-center gap-2.5 rounded-xl px-3.5 py-3 text-left text-sm text-fg">
            <Icon aria-hidden size={15} className="shrink-0 text-accent-text" />
            {text}
          </button>
        ))}
      </div>
    </div>
  )
}
