import { AlertTriangle, Bot, Info } from 'lucide-react'

import type { Message } from '../model'
import { Markdown } from './Markdown'

/** One conversation line: user bubble (right), agent reply with markdown (left), or a system notice. */
export function ChatMessage({ message: m }: { message: Message }) {
  if (m.role === 'user') {
    return (
      <div className="flex justify-end animate-fade-up">
        <div className="max-w-[85%] rounded-2xl rounded-br-md border border-accent/20 bg-accent/12 px-4 py-2.5 text-[15px] leading-relaxed whitespace-pre-wrap break-words text-fg">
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
        className={`flex items-start gap-2.5 rounded-xl border px-3.5 py-2.5 text-sm text-fg animate-fade-up ${
          error ? 'border-danger/30 bg-danger/8' : 'border-info/25 bg-info/8'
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

/** The live step while the assistant works ("Planning…", "Using web search…"). */
export function Typing({ status }: { status: string }) {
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
