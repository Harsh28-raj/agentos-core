import { useState } from 'react'
import type { InputHTMLAttributes, ReactNode } from 'react'
import { AlertCircle, CheckCircle2, Eye, EyeOff } from 'lucide-react'
import { focusRing, input, label as labelClass } from '../components/common/ui'

export function Field({ id, label, hint, ...props }: { id: string; label: string; hint?: ReactNode } & InputHTMLAttributes<HTMLInputElement>) {
  return (
    <div>
      <label htmlFor={id} className={labelClass}>{label}</label>
      <input id={id} className={input} aria-describedby={hint ? `${id}-hint` : undefined} {...props} />
      {hint && <p id={`${id}-hint`} className="mt-1.5 text-xs text-fg-muted">{hint}</p>}
    </div>
  )
}

export function PasswordField({ id, label, hint, ...props }: { id: string; label: string; hint?: ReactNode } & InputHTMLAttributes<HTMLInputElement>) {
  const [visible, setVisible] = useState(false)
  return (
    <div>
      <label htmlFor={id} className={labelClass}>{label}</label>
      <div className="relative">
        <input id={id} type={visible ? 'text' : 'password'} className={`${input} pr-11`} aria-describedby={hint ? `${id}-hint` : undefined} {...props} />
        <button
          type="button"
          onClick={() => setVisible((v) => !v)}
          className={`absolute inset-y-0 right-0 grid w-11 place-items-center rounded-r-lg text-fg-subtle hover:text-fg ${focusRing}`}
          aria-label={visible ? 'Hide password' : 'Show password'}
          aria-pressed={visible}
        >
          {visible ? <EyeOff size={17} /> : <Eye size={17} />}
        </button>
      </div>
      {hint && <p id={`${id}-hint`} className="mt-1.5 text-xs text-fg-muted">{hint}</p>}
    </div>
  )
}

export function FormAlert({ tone, children }: { tone: 'error' | 'success'; children: ReactNode }) {
  const error = tone === 'error'
  return (
    <div
      role={error ? 'alert' : 'status'}
      className={`flex items-start gap-2.5 rounded-lg border px-3.5 py-3 text-sm ${error ? 'border-danger/30 bg-danger/8 text-fg' : 'border-accent/30 bg-accent/8 text-fg'}`}
    >
      <span className={`mt-0.5 shrink-0 ${error ? 'text-danger' : 'text-accent-text'}`} aria-hidden="true">
        {error ? <AlertCircle size={16} /> : <CheckCircle2 size={16} />}
      </span>
      <span>{children}</span>
    </div>
  )
}
