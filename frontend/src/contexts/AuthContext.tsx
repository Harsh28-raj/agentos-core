import { useCallback, useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import type { User } from '../types/auth'
import { authService } from '../services/authService'
import { ApiError, AUTH_LOGOUT_EVENT, TOKEN_KEY } from '../services/apiClient'
import { AuthContext } from './authContextValue'

// Backend cold starts (e.g. Render free tier) can take close to a minute
const RETRY_DELAYS_MS = [1000, 3000, 8000, 15000]

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)

  const logout = useCallback(() => {
    localStorage.removeItem(TOKEN_KEY)
    localStorage.removeItem('refresh_token') // left behind by older versions
    setUser(null)
    setError('')
  }, [])

  useEffect(() => {
    let cancelled = false
    const initAuth = async () => {
      if (!localStorage.getItem(TOKEN_KEY)) {
        setIsLoading(false)
        return
      }
      setIsLoading(true)
      setError('')
      for (let i = 0; ; i++) {
        try {
          const me = await authService.getMe()
          if (!cancelled) setUser(me)
          break
        } catch (err) {
          if (cancelled) return
          // Only an explicit 401 means the session is over. Network errors and 5xx keep the
          // token: logging people out because the backend was waking up loses their session.
          if (err instanceof ApiError && err.status === 401) {
            logout()
            break
          }
          if (i >= RETRY_DELAYS_MS.length) {
            setError(err instanceof Error ? err.message : 'Backend unreachable')
            break
          }
          await new Promise((resolve) => setTimeout(resolve, RETRY_DELAYS_MS[i]))
          if (cancelled) return
        }
      }
      if (!cancelled) setIsLoading(false)
    }
    initAuth()
    return () => {
      cancelled = true
    }
  }, [logout, attempt])

  useEffect(() => {
    // apiClient fires this when any request comes back 401
    window.addEventListener(AUTH_LOGOUT_EVENT, logout)
    return () => window.removeEventListener(AUTH_LOGOUT_EVENT, logout)
  }, [logout])

  const login = useCallback((nextUser: User, accessToken: string) => {
    localStorage.setItem(TOKEN_KEY, accessToken)
    setError('')
    setUser(nextUser)
  }, [])

  const retry = useCallback(() => setAttempt((n) => n + 1), [])

  return (
    <AuthContext.Provider value={{ user, isLoading, error, login, logout, retry }}>{children}</AuthContext.Provider>
  )
}
