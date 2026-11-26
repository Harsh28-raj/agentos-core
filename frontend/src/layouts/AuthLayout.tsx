import { Outlet, Navigate } from 'react-router-dom'
import { BrainCircuit, Loader2, Mail, ShieldCheck } from 'lucide-react'
import { Logo } from '../components/common/Logo'
import { useAuth } from '../hooks/useAuth'

const POINTS = [
  { icon: <ShieldCheck size={18} />, title: 'You stay in control', text: 'Emails, events and code wait for your approval.' },
  { icon: <Mail size={18} />, title: 'Gmail and Calendar', text: 'Search, draft and schedule on your own account.' },
  { icon: <BrainCircuit size={18} />, title: 'Remembers what matters', text: 'Long-term memory of your facts and documents.' },
]

export function AuthLayout() {
  const { user, isLoading } = useAuth()

  if (isLoading) {
    return (
      <div className="grid min-h-screen place-items-center bg-canvas text-fg-muted">
        <Loader2 className="animate-spin" aria-label="Loading" />
      </div>
    )
  }
  if (user) return <Navigate to="/dashboard" replace />

  return (
    <div className="grid min-h-screen bg-canvas text-fg lg:grid-cols-2">
      <aside className="relative hidden overflow-hidden border-r border-line bg-surface p-12 lg:flex lg:flex-col lg:justify-between">
        <div
          className="pointer-events-none absolute inset-0 opacity-60"
          style={{ background: 'radial-gradient(600px circle at 0% 0%, rgb(var(--accent) / 0.14), transparent 60%)' }}
          aria-hidden="true"
        />
        <Logo className="relative" />
        <div className="relative max-w-md">
          <h1 className="font-display text-4xl font-bold leading-tight tracking-tight text-balance">
            One assistant for your inbox, calendar and research.
          </h1>
          <ul className="mt-10 space-y-6">
            {POINTS.map((p) => (
              <li key={p.title} className="flex gap-4">
                <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-accent/12 text-accent-text" aria-hidden="true">
                  {p.icon}
                </span>
                <div>
                  <p className="font-semibold">{p.title}</p>
                  <p className="text-sm text-fg-muted">{p.text}</p>
                </div>
              </li>
            ))}
          </ul>
        </div>
        <p className="relative text-xs text-fg-subtle">Multi-agent assistant · human-approved actions</p>
      </aside>

      <main className="flex flex-col items-center justify-center px-4 py-12 sm:px-8">
        <Logo className="mb-10 lg:hidden" />
        <div className="w-full max-w-sm">
          <Outlet />
        </div>
      </main>
    </div>
  )
}
