import { ArrowUp, Paperclip } from 'lucide-react'
import { type FormEvent, type KeyboardEvent, useEffect, useRef } from 'react'
import { btn, focusRing } from 'shared/ui'

interface Props {
  value: string
  onChange: (value: string) => void
  onSend: (text: string) => void
  onAttach?: (file: File) => void
  busy: boolean
  placeholder: string
}

const MAX_HEIGHT = 160

/** Message box: Enter sends (IME-safe), Shift+Enter adds a line, grows to ~6 lines, optional PDF/image attach. */
export function Composer({ value, onChange, onSend, onAttach, busy, placeholder }: Props) {
  const textRef = useRef<HTMLTextAreaElement>(null)
  const fileRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    const el = textRef.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, MAX_HEIGHT)}px`
  }, [value])

  useEffect(() => {
    if (!busy) textRef.current?.focus()
  }, [busy])

  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (value.trim() && !busy) onSend(value)
  }

  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key !== 'Enter' || e.shiftKey || e.altKey || e.ctrlKey || e.metaKey) return
    // IME-safe: Enter that confirms a composition (CJK input) must not send the message
    if (e.nativeEvent.isComposing || e.keyCode === 229) return
    e.preventDefault()
    if (!e.repeat && value.trim() && !busy) onSend(value)
  }

  return (
    <form onSubmit={submit}>
      <div className="flex items-end gap-2 rounded-2xl border border-line-strong bg-canvas p-2 transition-colors focus-within:border-accent focus-within:ring-2 focus-within:ring-accent/20">
        {onAttach && (
          <>
            <input
              ref={fileRef}
              type="file"
              accept=".pdf,.png,.jpg,.jpeg,.webp"
              className="hidden"
              onChange={(e) => {
                const file = e.target.files?.[0]
                if (file) onAttach(file)
                e.target.value = ''
              }}
            />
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
          </>
        )}
        <textarea
          ref={textRef}
          aria-label="Message"
          rows={1}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={onKeyDown}
          placeholder={placeholder}
          disabled={busy}
          maxLength={8000}
          className="selectable max-h-40 min-h-[40px] min-w-0 flex-1 resize-none bg-transparent px-1 py-2 text-[15px] leading-6 text-fg placeholder:text-fg-subtle focus:outline-none"
        />
        <button
          type="submit"
          disabled={busy || !value.trim()}
          aria-label="Send message"
          className={`grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-accent text-accent-fg transition-colors hover:bg-accent/90 disabled:cursor-not-allowed disabled:opacity-40 ${focusRing}`}
        >
          <ArrowUp size={18} strokeWidth={2.5} />
        </button>
      </div>
    </form>
  )
}
