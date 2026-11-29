import { useCallback, useEffect, useRef, useState } from 'react'
import type { FormEvent, KeyboardEvent, ReactNode } from 'react'
import {
  AlertTriangle,
  ArrowUp,
  Bot,
  CalendarDays,
  CloudSun,
  Download,
  Hourglass,
  Info,
  Mail,
  MessageSquarePlus,
  Paperclip,
  Search,
  Trash2,
} from 'lucide-react'
import { ApprovalCard } from './ApprovalCard'
import type { Decision } from './ApprovalCard'
import { Markdown } from './Markdown'
import { btn, focusRing } from '../common/ui'
import { chatService } from '../../services/chatService'
import { ApiError } from '../../services/apiClient'
import { INSTALL_URL } from '../../env'
import type { ChatReply, InterruptData, PendingAction, StreamEvent, Usage } from '../../types'
import { BRAND } from '../../brand'

interface Message {
  id: string
  role: 'user' | 'agent' | 'system'
  content: string
  /** system messages only: errors are kept visible and styled as alerts */
  tone?: 'error' | 'info'
}

/** Every pending action. Older servers only sent the first one as `interrupt_data`. */
function actionsOf(interrupts: PendingAction[] | undefined, first: InterruptData | undefined): PendingAction[] | null {
  if (interrupts && interrupts.length) return interrupts
  return first && Object.keys(first).length ? [{ id: '', data: first }] : null
}

/** The server prefixes some notices with an emoji; the UI shows a proper icon instead. */
const stripEmoji = (text: string) => text.replace(/^(?:\p{Extended_Pictographic}|\u{FE0F}|\s)+/u, '')

const SUGGESTIONS = [
  { icon: <Mail size={15} />, text: 'Summarise my unread emails from today' },
  { icon: <CalendarDays size={15} />, text: 'Am I free tomorrow between 3pm and 5pm?' },
  { icon: <CloudSun size={15} />, text: "What's the weather in Delhi right now?" },
  { icon: <Search size={15} />, text: 'Search the web for the latest AI agent news' },
]

interface Props {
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

let nextId = 0
const msg = (role: Message['role'], content: string, tone?: Message['tone']): Message => ({
  id: `${Date.now()}-${nextId++}`,
  role,
  content: role === 'user' ? content : stripEmoji(content),
  tone,
})

export function ChatPanel({ threadId, onNewThread, onActivity, onBusyChange, leading, usage }: Props) {
  const [messages, setMessages] = useState<Message[]>([])
  const [pending, setPending] = useState<PendingAction[] | null>(null)
  const [reloadKey, setReloadKey] = useState(0)
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const [status, setStatus] = useState('')
  const listRef = useRef<HTMLDivElement>(null)
  const fileRef = useRef<HTMLInputElement>(null)
  const inputRef = useRef<HTMLTextAreaElement>(null)

  useEffect(() => {
    // Scroll the message list only: scrollIntoView also scrolled the window and hid the header
    const list = listRef.current
    if (list) list.scrollTo({ top: list.scrollHeight, behavior: 'smooth' })
  }, [messages, status, pending])

  useEffect(() => {
    onBusyChange?.(busy)
  }, [busy, onBusyChange])

  // Grow the composer with its content (up to ~6 lines)
  useEffect(() => {
    const el = inputRef.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`
  }, [input])

  // Load the stored conversation (and any action still waiting for approval)
  useEffect(() => {
    let cancelled = false
    setMessages([])
    setPending(null)
    chatService
      .history(threadId)
      .then((res) => {
        if (cancelled) return
        setMessages(res.history.map((h) => msg(h.role === 'user' ? 'user' : 'agent', h.content)))
        setPending(actionsOf(res.pending?.interrupts, res.pending?.interrupt_data))
        if (res.busy) {
          setMessages((prev) => [...prev, msg('system', 'A previous request is still running. Refresh in a moment to see its result.', 'info')])
        }
      })
      .catch((err) => {
        if (cancelled) return
        // A server answer (e.g. 503 "model not configured") is more useful than a generic guess
        const text = err instanceof ApiError ? err.message : 'Could not load history. Is the backend running?'
        setMessages([msg('system', text, 'error')])
      })
    return () => {
      cancelled = true
    }
  }, [threadId, reloadKey])

  const applyReply = useCallback((reply: ChatReply) => {
    setMessages((prev) => [...prev, msg('agent', reply.reply)])
    setPending(reply.hitl_interrupt ? actionsOf(reply.interrupts, reply.interrupt_data) : null)
  }, [])

  const send = async (raw: string) => {
    const text = raw.trim()
    if (busy || !text) return

    setMessages((prev) => [...prev, msg('user', text)])
    setInput('')
    setBusy(true)
    setStatus('Thinking')
    let streamed = ''
    const agentMsg = msg('agent', '')

    const onEvent = (event: StreamEvent) => {
      switch (event.type) {
        case 'thinking':
          setStatus('Planning')
          break
        case 'route':
          setStatus(event.content)
          break
        case 'tool_start':
          setStatus(`Using ${event.tool.replace(/_/g, ' ')}`)
          break
        case 'token':
          streamed += event.content
          setMessages((prev) => [...prev.filter((m) => m.id !== agentMsg.id), { ...agentMsg, content: streamed }])
          break
        case 'hitl_pause':
          setMessages((prev) => [...prev.filter((m) => m.id !== agentMsg.id), msg('agent', event.content)])
          setPending(actionsOf(event.interrupts, event.pending_args))
          break
        case 'done':
          // The final answer replaces the live tokens (which can include intermediate agent steps)
          setMessages((prev) => [...prev.filter((m) => m.id !== agentMsg.id), { ...agentMsg, content: event.reply }])
          setPending(null)
          break
        case 'error':
          setMessages((prev) => [...prev.filter((m) => m.id !== agentMsg.id), msg('system', event.content, 'error')])
          break
      }
    }

    try {
      await chatService.stream(threadId, text, onEvent)
    } catch (err) {
      setMessages((prev) => [...prev, msg('system', err instanceof Error ? err.message : 'Connection failed. Is the backend running?', 'error')])
    } finally {
      setBusy(false)
      setStatus('')
      onActivity()
      inputRef.current?.focus()
    }
  }

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault()
    void send(input)
  }

  const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key !== 'Enter' || e.shiftKey || e.altKey || e.ctrlKey || e.metaKey) return
    // IME-safe: Enter that confirms a composition (CJK input) must not send the message
    if (e.nativeEvent.isComposing || e.keyCode === 229) return
    e.preventDefault()
    if (!e.repeat) void send(input)
  }

  const decide = async ({ action, updatedArgs, interruptId }: Decision) => {
    setBusy(true)
    setStatus(action === 'REJECT' ? 'Cancelling' : 'Running the approved action')
    // The ids of the actions on screen: the server refuses if the pending set changed meanwhile
    const shown = (pending ?? []).map((a) => a.id).filter(Boolean)
    try {
      applyReply(
        await chatService.approve(threadId, action, {
          updatedArgs,
          interruptId: interruptId || undefined,
          interruptIds: shown.length ? shown : undefined,
        }),
      )
    } catch (err) {
      setMessages((prev) => [...prev, msg('system', err instanceof Error ? err.message : 'Approval failed', 'error')])
      // Already handled elsewhere, still running, or changed: show the current state
      if (err instanceof ApiError && err.status === 409) setReloadKey((k) => k + 1)
    } finally {
      setBusy(false)
      setStatus('')
      onActivity()
    }
  }

  const clear = async () => {
    if (busy || !window.confirm('Delete this conversation? This cannot be undone.')) return
    try {
      await chatService.clear(threadId)
      setMessages([])
      setPending(null)
      onActivity()
    } catch (err) {
      setMessages((prev) => [...prev, msg('system', err instanceof Error ? err.message : 'Could not clear history', 'error')])
    }
  }

  const upload = async (file: File | undefined) => {
    if (!file) return
    setBusy(true)
    setStatus(`Reading ${file.name}`)
    try {
      const res = await chatService.upload(file)
      const stored = res.stored_file ? ` Ask the vision agent about it using the name ${res.stored_file}.` : ''
      setMessages((prev) => [...prev, msg('system', `${res.message}${stored}`, 'info')])
    } catch (err) {
      setMessages((prev) => [...prev, msg('system', err instanceof Error ? err.message : 'Upload failed', 'error')])
    } finally {
      setBusy(false)
      setStatus('')
      if (fileRef.current) fileRef.current.value = ''
    }
  }

  const empty = messages.length === 0 && !pending
  // Out of today's messages: the composer is replaced by a banner (approvals don't count, so they still work)
  const outOfQuota = !!usage && usage.daily_message_quota > 0 && usage.messages_today >= usage.daily_message_quota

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
                  disabled={outOfQuota}
                  onClick={() => {
                    setInput(s.text)
                    inputRef.current?.focus()
                  }}
                  className={`flex items-center gap-2.5 rounded-xl border border-line bg-canvas px-3.5 py-3 text-left text-sm text-fg hover:border-accent/50 hover:bg-subtle transition-colors disabled:pointer-events-none disabled:opacity-50 ${focusRing}`}
                >
                  <span className="text-accent-text" aria-hidden="true">{s.icon}</span>
                  {s.text}
                </button>
              ))}
            </div>
          </div>
        ) : (
          <div className="mx-auto max-w-3xl space-y-5">
            {messages.map((m) => <ChatMessage key={m.id} message={m} />)}
            {pending && <ApprovalCard key={JSON.stringify(pending)} actions={pending} busy={busy} onDecide={decide} />}
            {status && <Typing status={status} />}
          </div>
        )}
      </div>

      {outOfQuota && usage ? (
        <QuotaBanner key={usage.resets_in_seconds} usage={usage} hasPending={!!pending} />
      ) : (
      <form onSubmit={handleSubmit} className="shrink-0 border-t border-line bg-surface px-3 pb-3 pt-3 sm:px-4">
        <div className="mx-auto max-w-3xl">
          <div className="flex items-end gap-2 rounded-2xl border border-line-strong bg-canvas p-2 transition-colors focus-within:border-accent focus-within:ring-2 focus-within:ring-accent/20">
            <input ref={fileRef} type="file" accept=".pdf,.png,.jpg,.jpeg,.webp" className="hidden" onChange={(e) => upload(e.target.files?.[0])} />
            <button
              type="button"
              onClick={() => fileRef.current?.click()}
              disabled={busy}
              className={btn.icon}
              aria-label="Attach a PDF or image"
              title="Attach a PDF or image"
            >
              <Paperclip size={18} />
            </button>
            <label htmlFor="composer" className="sr-only">Message</label>
            <textarea
              id="composer"
              ref={inputRef}
              rows={1}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder={pending ? 'Reply "yes" or "no", or use the buttons above…' : `Ask ${BRAND.name} anything…`}
              className="max-h-40 min-h-[40px] flex-1 min-w-0 resize-none bg-transparent px-1 py-2 text-[15px] leading-6 text-fg placeholder:text-fg-subtle focus:outline-none"
              disabled={busy}
              maxLength={8000}
            />
            <button
              type="submit"
              disabled={busy || !input.trim()}
              className={`grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-accent text-accent-fg transition-colors hover:bg-accent/90 disabled:opacity-40 disabled:cursor-not-allowed ${focusRing}`}
              aria-label="Send message"
            >
              <ArrowUp size={18} strokeWidth={2.5} />
            </button>
          </div>
          <div className="mt-1.5 flex items-center justify-between gap-3 px-1 text-[11px] text-fg-subtle">
            <p className="hidden sm:block">Enter to send · Shift + Enter for a new line · PDFs and images go to long-term memory</p>
            {usage && usage.daily_message_quota > 0 && (
              <p
                className={`shrink-0 ${usage.messages_today >= usage.daily_message_quota * 0.9 ? 'font-semibold text-warning' : ''}`}
                title={`${usage.tokens_today.toLocaleString()} model tokens used today. Resets at midnight UTC.`}
              >
                {usage.messages_today} of {usage.daily_message_quota} messages today
              </p>
            )}
          </div>
        </div>
      </form>
      )}
    </section>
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

function ChatMessage({ message: m }: { message: Message }) {
  if (m.role === 'user') {
    return (
      <div className="flex justify-end animate-fade-up">
        <div className="max-w-[85%] rounded-2xl rounded-br-md bg-accent/12 border border-accent/20 px-4 py-2.5 text-[15px] leading-relaxed text-fg whitespace-pre-wrap break-words">
          {m.content}
        </div>
      </div>
    )
  }
  if (m.role === 'system') {
    const error = m.tone !== 'info'
    return (
      <div
        role={error ? 'alert' : 'status'}
        className={`flex items-start gap-2.5 rounded-xl border px-3.5 py-2.5 text-sm animate-fade-up ${
          error ? 'border-danger/30 bg-danger/8 text-fg' : 'border-info/25 bg-info/8 text-fg'
        }`}
      >
        <span className={`mt-0.5 shrink-0 ${error ? 'text-danger' : 'text-info'}`} aria-hidden="true">
          {error ? <AlertTriangle size={16} /> : <Info size={16} />}
        </span>
        <span className="break-words">{m.content}</span>
      </div>
    )
  }
  return (
    <div className="flex gap-3 animate-fade-up">
      <span className="mt-0.5 grid h-7 w-7 shrink-0 place-items-center rounded-lg bg-accent/15 text-accent-text" aria-hidden="true">
        <Bot size={15} />
      </span>
      <div className="min-w-0 flex-1 text-[15px] leading-relaxed text-fg">
        <Markdown text={m.content} />
      </div>
    </div>
  )
}

function Typing({ status }: { status: string }) {
  return (
    <div className="flex items-center gap-3" role="status">
      <span className="grid h-7 w-7 shrink-0 place-items-center rounded-lg bg-accent/15 text-accent-text" aria-hidden="true">
        <Bot size={15} />
      </span>
      <div className="flex items-center gap-2.5 rounded-xl border border-line bg-canvas px-3 py-2">
        <span className="flex gap-1" aria-hidden="true">
          {[0, 150, 300].map((delay) => (
            <span key={delay} className="h-1.5 w-1.5 rounded-full bg-accent animate-typing" style={{ animationDelay: `${delay}ms` }} />
          ))}
        </span>
        <span className="text-sm text-fg-muted">{status}…</span>
      </div>
    </div>
  )
}
