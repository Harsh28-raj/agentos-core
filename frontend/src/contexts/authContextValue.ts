import { createContext } from 'react'
import type { User } from '../types/auth'

export interface AuthContextType {
  user: User | null
  isLoading: boolean
  /** Set when the session could not be checked (backend unreachable); the token is kept. */
  error: string
  login: (user: User, accessToken: string) => void
  logout: () => void
  retry: () => void
}

export const AuthContext = createContext<AuthContextType | undefined>(undefined)
