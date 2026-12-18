import type { MailCode } from 'api-client'
import { Copy } from 'lucide-react'
import { useEffect, useState } from 'react'

import { cx, ui } from '../../components/ui'
import { useMailCodes } from './queries'

/** Codes whose `expires_at` has not passed. Re-renders exactly when the next one expires (no per-second tick). */
function useUnexpired(codes: readonly MailCode[]): MailCode[] {
  const [now, setNow] = useState(() => Date.now())
  const visible = codes.filter((c) => Date.parse(c.expires_at) > now)
  const nextExpiry = Math.min(...visible.map((c) => Date.parse(c.expires_at)))
  useEffect(() => {
    if (!Number.isFinite(nextExpiry)) return
    // A timer can fire a moment early: never step to a time before the expiry, or the code would stay visible.
    const timer = setTimeout(() => setNow(Math.max(Date.now(), nextExpiry)), Math.max(0, nextExpiry - Date.now()))
    return () => clearTimeout(timer)
  }, [nextExpiry])
  return visible
}

/** The newest login codes, for the user's eyes only (SPEC-P5.2a): never sent to the model, gone after 10 minutes. */
export function OtpCard() {
  const { data } = useMailCodes()
  const codes = useUnexpired(data?.codes ?? [])
  if (codes.length === 0) return null
  return (
    <section aria-label="Login codes" className="flex flex-col gap-2 rounded-lg border border-accent/40 bg-accent/8 p-4">
      <h2 className="font-display text-base font-semibold text-fg">Login codes</h2>
      <ul className="flex flex-col gap-2">
        {codes.map((c) => <CodeRow key={c.message_id} code={c} />)}
      </ul>
      <p className={ui.hint}>Only shown here; the assistant never sees them. Each hides 10 minutes after it arrived.</p>
    </section>
  )
}

function CodeRow({ code }: { code: MailCode }) {
  const [copied, setCopied] = useState(false)
  const copy = async () => {
    await navigator.clipboard?.writeText(code.code)
    setCopied(true)
  }
  return (
    <li className="flex items-center gap-3 text-sm">
      <span className="selectable font-mono text-lg tracking-widest text-fg">{code.code}</span>
      <span className="min-w-0 flex-1 truncate text-fg-muted">{code.sender}</span>
      <button type="button" className={cx(ui.button, ui.secondary)} onClick={copy} aria-label={`Copy code from ${code.sender}`}>
        <Copy size={14} aria-hidden /> {copied ? 'Copied' : 'Copy'}
      </button>
    </li>
  )
}
