import { Navigate, Outlet } from 'react-router-dom'
import { Loader2, RefreshCw, ServerCrash } from 'lucide-react'
import { btn } from '../components/common/ui'
import { useAuth } from '../hooks/useAuth'
import { BRAND } from '../brand'

export function ProtectedRoute() {
  const { user, isLoading, error, retry, logout } = useAuth()

  if (isLoading) {
    return (
      <div className="grid min-h-screen place-items-center bg-canvas text-fg-muted" role="status">
        <span className="flex items-center gap-2 text-sm">
          <Loader2 size={18} className="animate-spin" aria-hidden="true" /> Loading your workspace…
        </span>
      </div>
    )
  }

  if (!user && error) {
    return (
      <div className="grid min-h-screen place-items-center bg-canvas p-4 text-fg">
        <div className="w-full max-w-sm rounded-2xl border border-line bg-surface p-6 text-center shadow-sm" role="alert">
          <span className="mx-auto mb-4 grid h-12 w-12 place-items-center rounded-2xl bg-danger/10 text-danger" aria-hidden="true">
            <ServerCrash size={22} />
          </span>
          <h1 className="font-display text-lg font-bold">Can't reach {BRAND.name}</h1>
          <p className="mt-1 text-sm text-fg-muted">
            The server didn't respond ({error}). You're still signed in — try again in a moment.
          </p>
          <div className="mt-6 flex justify-center gap-2">
            <button onClick={retry} className={btn.primary}>
              <RefreshCw size={15} aria-hidden="true" /> Try again
            </button>
            <button onClick={logout} className={btn.secondary}>Sign out</button>
          </div>
        </div>
      </div>
    )
  }

  if (!user) return <Navigate to="/login" replace />
  return <Outlet />
}
