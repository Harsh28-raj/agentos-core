import { Navigate, Outlet } from 'react-router-dom'
import { useAuth } from '../hooks/useAuth'

export function ProtectedRoute() {
  const { user, isLoading, error, retry, logout } = useAuth()

  if (isLoading) {
    return <div className="min-h-screen flex items-center justify-center bg-paper text-ink">Loading...</div>
  }

  if (!user && error) {
    return (
      <div className="min-h-screen flex flex-col items-center justify-center gap-4 bg-paper text-ink font-mono text-sm p-4 text-center">
        <div>Could not reach the AgentOS backend: {error}</div>
        <div className="flex gap-3">
          <button onClick={retry} className="rounded border border-hairline px-3 py-1.5 hover:bg-surface">
            Retry
          </button>
          <button onClick={logout} className="rounded border border-hairline px-3 py-1.5 hover:bg-surface">
            Sign out
          </button>
        </div>
      </div>
    )
  }

  if (!user) {
    return <Navigate to="/login" replace />
  }

  return <Outlet />
}
