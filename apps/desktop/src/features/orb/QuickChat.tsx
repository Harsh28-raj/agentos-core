import { Composer, newThreadId, useChatSession } from 'chat-ui'
import { Maximize2, Minimize2, SquarePen } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { BRAND } from 'shared/brand'

import { useApi } from '../../lib/api/useApi'
import { BackendStatusCard } from '../backend/BackendStatusCard'
import { ChatTranscript } from '../chat/ChatTranscript'

interface QuickChatProps {
  onCollapse: () => void
  onOpenMain: () => void
}

const headerButton =
  'flex h-7 w-7 cursor-pointer items-center justify-center rounded-md text-fg-muted transition-colors hover:bg-subtle hover:text-fg'

/** The orb's compact chat (SPEC-P6.2): the same agent, approvals and threads as the Chat panel, one thread per app
 *  session ("New chat" starts another). Esc collapses back to the orb. */
export function QuickChat({ onCollapse, onOpenMain }: QuickChatProps) {
  const { client, status } = useApi()
  const [threadId, setThreadId] = useState(newThreadId)
  const session = useChatSession({ chat: client?.chat ?? null, threadId })
  const [draft, setDraft] = useState('')
  const listRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onCollapse()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onCollapse])

  useEffect(() => {
    const list = listRef.current
    if (list) list.scrollTo({ top: list.scrollHeight })
  }, [session.messages, session.status, session.pending])

  const send = (text: string) => {
    setDraft('')
    void session.send(text)
  }

  return (
    <div className="flex h-full flex-col overflow-hidden rounded-2xl border border-line bg-canvas text-fg shadow-[0_0_40px_rgb(var(--accent)/0.18)]">
      <header data-tauri-drag-region className="flex cursor-grab items-center gap-1 border-b border-line px-3 py-2">
        <span className="pointer-events-none flex-1 font-display text-sm font-semibold">{BRAND.name}</span>
        <button type="button" aria-label="New chat" title="New chat" className={headerButton} disabled={session.busy}
          onClick={() => setThreadId(newThreadId())}>
          <SquarePen aria-hidden size={15} />
        </button>
        <button type="button" aria-label="Open app" title="Open app" className={headerButton} onClick={onOpenMain}>
          <Maximize2 aria-hidden size={15} />
        </button>
        <button type="button" aria-label="Collapse" title="Collapse (Esc)" className={headerButton} onClick={onCollapse}>
          <Minimize2 aria-hidden size={15} />
        </button>
      </header>
      {client ? (
        <>
          <div ref={listRef} aria-live="polite" className="min-h-0 flex-1 overflow-y-auto px-3 py-3">
            {session.messages.length === 0 && !session.pending ? (
              <p className="mt-16 text-center text-sm text-fg-muted">
                Ask anything. Actions wait for your approval.
              </p>
            ) : (
              <ChatTranscript session={session} className="space-y-4" />
            )}
          </div>
          <div className="border-t border-line p-2">
            <Composer
              value={draft}
              onChange={setDraft}
              onSend={send}
              busy={session.busy}
              placeholder={session.pending ? 'Use the buttons above, or reply "yes" / "no"…' : `Ask ${BRAND.name}…`}
            />
          </div>
        </>
      ) : (
        <div className="p-4">
          {status ? <BackendStatusCard status={status} /> : <p className="text-sm text-fg-muted">Waiting for the assistant…</p>}
        </div>
      )}
    </div>
  )
}
