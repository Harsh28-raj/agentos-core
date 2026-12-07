import { ApprovalCard, ChatMessage, Composer, ThreadSidebar, Typing, useChatSession } from 'chat-ui'
import { CalendarDays, CloudSun, Mail, Search } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { BRAND } from 'shared/brand'

import { useApi } from '../../lib/api/useApi'
import { onChatDraft, takeChatDraft } from '../../lib/chatDraft'
import { confirmAction } from '../../lib/tauri'
import { BackendStatusCard } from '../backend/BackendStatusCard'
import { useThreads } from './threads'

const SUGGESTIONS = [
  { icon: Mail, text: 'Summarise my unread emails from today' },
  { icon: CalendarDays, text: 'Am I free tomorrow between 3pm and 5pm?' },
  { icon: CloudSun, text: "What's the weather in Delhi right now?" },
  { icon: Search, text: 'Search the web for the latest AI agent news' },
]

/** Desktop chat (SPEC-P1.7): conversations on the left, the shared chat session on the right. */
export function ChatPanel() {
  const { client, status } = useApi()
  const threads = useThreads()
  const session = useChatSession({ chat: client?.chat ?? null, threadId: threads.activeId, onActivity: threads.refresh })
  const [draft, setDraft] = useState(takeChatDraft)  // text from the command palette or the radial menu, if any
  useEffect(() => onChatDraft(() => setDraft(takeChatDraft())), [])  // a draft set while Chat is already open
  const listRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const list = listRef.current
    if (list) list.scrollTo({ top: list.scrollHeight, behavior: 'smooth' })
  }, [session.messages, session.status, session.pending])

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
      <div className="mx-auto flex h-full max-w-md flex-col justify-center gap-3 p-8">
        <p className="hud-label text-fg-subtle">Chat</p>
        {status ? <BackendStatusCard status={status} /> : <p className="text-fg-muted">Chat works inside the desktop app.</p>}
      </div>
    )
  }

  const empty = session.messages.length === 0 && !session.pending
  return (
    <div className="flex h-full min-h-0">
      <aside className="w-64 shrink-0 overflow-y-auto border-r border-line bg-surface/60 p-3">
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
      <section className="flex min-w-0 flex-1 flex-col">
        <div ref={listRef} aria-live="polite" className="min-h-0 flex-1 overflow-y-auto px-6 py-5">
          {empty ? (
            <div className="mx-auto flex h-full max-w-xl flex-col items-center justify-center text-center">
              <p className="hud-label text-accent-text">Core online</p>
              <h1 className="mt-2 font-display text-2xl font-semibold">What can I do for you?</h1>
              <p className="mt-1.5 text-sm text-fg-muted">
                Anything that sends or creates something waits for your approval.
              </p>
              <div className="mt-6 grid w-full gap-2 sm:grid-cols-2">
                {SUGGESTIONS.map(({ icon: Icon, text }) => (
                  <button
                    key={text}
                    type="button"
                    onClick={() => setDraft(text)}
                    className="flex cursor-pointer items-center gap-2.5 rounded-xl border border-line bg-surface px-3.5 py-3 text-left text-sm text-fg transition-colors hover:border-accent/50 hover:bg-subtle"
                  >
                    <Icon aria-hidden size={15} className="shrink-0 text-accent-text" />
                    {text}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <div className="mx-auto max-w-3xl space-y-5">
              {session.messages.map((m) => (
                <ChatMessage key={m.id} message={m} />
              ))}
              {session.pending && (
                <ApprovalCard
                  key={JSON.stringify(session.pending)}
                  actions={session.pending}
                  busy={session.busy}
                  onDecide={(decision) => void session.decide(decision)}
                />
              )}
              {session.status && <Typing status={session.status} />}
            </div>
          )}
        </div>
        <div className="border-t border-line px-4 py-3">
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
  )
}
