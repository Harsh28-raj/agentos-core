/** The web chat column (SPEC-P1.2b): the shared chat session and components from `chat-ui`, plus what only the
 *  shared demo has: suggestions, the daily-quota counter and the out-of-quota banner. */
import { useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { Bot, CalendarDays, CloudSun, Download, Hourglass, Mail, MessageSquarePlus, Search, Trash2 } from 'lucide-react'
import type { Usage } from 'api-client'
import { ApprovalCard, type ChatService, ChatMessage, Composer, Typing, useChatSession } from 'chat-ui'
import { BRAND } from 'shared/brand'
import { btn, focusRing } from 'shared/ui'
import { INSTALL_URL } from '../../env'

const SUGGESTIONS = [
  { icon: <Mail size={15} />, text: 'Summarise my unread emails from today' },
  { icon: <CalendarDays size={15} />, text: 'Am I free tomorrow between 3pm and 5pm?' },
  { icon: <CloudSun size={15} />, text: "What's the weather in Delhi right now?" },
  { icon: <Search size={15} />, text: 'Search the web for the latest AI agent news' },
]

/** Share of the quota at which the counter turns into a warning. */
const QUOTA_WARNING_SHARE = 0.9

interface Props {
  /** Injected so tests can pass a fake; the app passes `api.chat`. */
  chat: ChatService
  threadId: string
  onNewThread: () => void
  onActivity: () => void
  /** Told when a request starts/ends, so other panels can avoid switching threads mid-run */
  onBusyChange?: (busy: boolean) => void
  /** Optional control shown before the title (e.g. the mobile conversations button) */
  leading?: ReactNode
  /** Today's usage against the daily quota (shown under the composer) */
  usage?: Usage | null
}

const isOutOfQuota = (usage: Usage | null | undefined): boolean =>
  !!usage && usage.daily_message_quota > 0 && usage.messages_today >= usage.daily_message_quota

export function ChatPanel({ chat, threadId, onNewThread, onActivity, onBusyChange, leading, usage }: Props) {
  const session = useChatSession({ chat, threadId, onActivity })
  const { messages, pending, status, busy } = session
  const [input, setInput] = useState('')
  const listRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    // Scroll the message list only: scrollIntoView also scrolled the window and hid the header
    const list = listRef.current
    if (list) list.scrollTo({ top: list.scrollHeight, behavior: 'smooth' })
  }, [messages, status, pending])

  useEffect(() => {
    onBusyChange?.(busy)
  }, [busy, onBusyChange])

  const send = (text: string) => {
    setInput('')
    void session.send(text)
  }

  const clear = () => {
    if (window.confirm('Delete this conversation? This cannot be undone.')) void session.clear()
  }

  const empty = messages.length === 0 && !pending
  // Out of today's messages: the composer is replaced by a banner (approvals don't count, so they still work)
  const outOfQuota = isOutOfQuota(usage)

  return (
    <section className="flex flex-1 min-h-0 flex-col rounded-xl border border-line bg-surface shadow-sm overflow-hidden">
      <header className="flex items-center justify-between gap-2 shrink-0 px-4 py-3 border-b border-line">
        <div className="flex items-center gap-2.5 min-w-0">
          {leading}
          <span className="grid h-7 w-7 place-items-center rounded-lg bg-accent/15 text-accent-text" aria-hidden="true">
            <Bot size={16} />
          </span>
          <div className="min-w-0">
            <h2 className="font-display text-sm font-bold text-fg leading-tight">Assistant</h2>
            <p className="text-xs text-fg-muted leading-tight">Research · Gmail · Calendar · Vision</p>
          </div>
        </div>
        <div className="flex items-center gap-1">
          <button className={btn.icon} onClick={onNewThread} disabled={busy} title="New conversation" aria-label="New conversation">
            <MessageSquarePlus size={18} />
          </button>
          <button className={btn.icon} onClick={clear} disabled={busy || empty} title="Delete conversation" aria-label="Delete conversation">
            <Trash2 size={18} />
          </button>
        </div>
      </header>

      <div ref={listRef} className="flex-1 min-h-0 overflow-y-auto px-4 py-5 sm:px-6" aria-live="polite">
        {empty ? (
          <Welcome disabled={outOfQuota} onPick={setInput} />
        ) : (
          <div className="mx-auto max-w-3xl space-y-5">
            {messages.map((m) => <ChatMessage key={m.id} message={m} />)}
            {pending && <ApprovalCard key={JSON.stringify(pending)} actions={pending} busy={busy} onDecide={session.decide} />}
            {status && <Typing status={status} />}
          </div>
        )}
      </div>

      {outOfQuota && usage ? (
        <QuotaBanner key={usage.resets_in_seconds} usage={usage} hasPending={!!pending} />
      ) : (
        <div className="shrink-0 border-t border-line bg-surface px-3 pb-3 pt-3 sm:px-4">
          <div className="mx-auto max-w-3xl">
            <Composer
              value={input}
              onChange={setInput}
              onSend={send}
              onAttach={(file) => void session.upload(file)}
              busy={busy}
              placeholder={pending ? 'Reply "yes" or "no", or use the buttons above…' : `Ask ${BRAND.name} anything…`}
            />
            <div className="mt-1.5 flex items-center justify-between gap-3 px-1 text-[11px] text-fg-subtle">
              <p className="hidden sm:block">Enter to send · Shift + Enter for a new line · PDFs and images go to long-term memory</p>
              {usage && usage.daily_message_quota > 0 && <QuotaCounter usage={usage} />}
            </div>
          </div>
        </div>
      )}
    </section>
  )
}

/** Empty conversation: what the assistant can do and a few one-click starters. */
function Welcome({ disabled, onPick }: { disabled: boolean; onPick: (text: string) => void }) {
  return (
    <div className="mx-auto flex h-full max-w-xl flex-col items-center justify-center text-center animate-fade-up">
      <span className="mb-4 grid h-12 w-12 place-items-center rounded-2xl bg-accent/15 text-accent-text" aria-hidden="true">
        <Bot size={24} />
      </span>
      <h3 className="font-display text-xl font-bold text-fg">What can I do for you?</h3>
      <p className="mt-1.5 text-sm text-fg-muted">
        I can search the web, read and draft email, check your calendar and remember things. Anything that
        sends or creates something waits for your approval.
      </p>
      <div className="mt-6 grid w-full gap-2 sm:grid-cols-2">
        {SUGGESTIONS.map((s) => (
          <button
            key={s.text}
            type="button"
            disabled={disabled}
            onClick={() => onPick(s.text)}
            className={`flex items-center gap-2.5 rounded-xl border border-line bg-canvas px-3.5 py-3 text-left text-sm text-fg hover:border-accent/50 hover:bg-subtle transition-colors disabled:pointer-events-none disabled:opacity-50 ${focusRing}`}
          >
            <span className="text-accent-text" aria-hidden="true">{s.icon}</span>
            {s.text}
          </button>
        ))}
      </div>
    </div>
  )
}

function QuotaCounter({ usage }: { usage: Usage }) {
  const nearLimit = usage.messages_today >= usage.daily_message_quota * QUOTA_WARNING_SHARE
  return (
    <p
      className={`shrink-0 ${nearLimit ? 'font-semibold text-warning' : ''}`}
      title={`${usage.tokens_today.toLocaleString()} model tokens used today. Resets at midnight UTC.`}
    >
      {usage.messages_today} of {usage.daily_message_quota} messages today
    </p>
  )
}

/** Shown instead of the composer once today's message quota is used up (the shared demo has a small one). */
function QuotaBanner({ usage, hasPending }: { usage: Usage; hasPending: boolean }) {
  // When the usage numbers arrived (the parent remounts this banner on every refresh via `key`)
  const [fetchedAt] = useState(() => Date.now())
  const resetAt = new Date(fetchedAt + usage.resets_in_seconds * 1000)
  const hours = Math.floor(usage.resets_in_seconds / 3600)
  const minutes = Math.max(1, Math.ceil((usage.resets_in_seconds % 3600) / 60))
  const wait = hours ? `${hours} h ${minutes} min` : `${minutes} min`
  const clock = resetAt.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
  return (
    <div className="shrink-0 border-t border-line bg-surface px-3 pb-3 pt-3 sm:px-4">
      <div role="status" className="mx-auto max-w-3xl rounded-2xl border border-warning/40 bg-warning/8 px-4 py-3.5">
        <p className="flex items-center gap-2 font-semibold text-fg">
          <Hourglass size={16} className="shrink-0 text-warning" aria-hidden="true" />
          You've used all {usage.daily_message_quota} messages for today
        </p>
        <p className="mt-1 text-sm text-fg-muted">
          The limit resets at {clock} (in {wait}). This demo shares one AI key between all visitors, so each person gets a
          small daily allowance.{hasPending && ' The action waiting for your approval above can still be confirmed or rejected.'}
        </p>
        <a
          href={INSTALL_URL}
          target="_blank"
          rel="noopener noreferrer"
          className={`mt-3 inline-flex items-center gap-2 rounded-lg bg-accent px-3.5 py-2 text-sm font-semibold text-accent-fg hover:bg-accent/90 ${focusRing}`}
        >
          <Download size={16} aria-hidden="true" />
          Install {BRAND.name}: free, no daily limit, with your own key
        </a>
      </div>
    </div>
  )
}
