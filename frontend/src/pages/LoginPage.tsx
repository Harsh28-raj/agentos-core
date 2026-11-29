import { useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { Loader2 } from 'lucide-react'
import { useAuth } from '../hooks/useAuth'
import { authService } from '../services/authService'
import { btn } from '../components/common/ui'
import { Field, FormAlert, PasswordField } from './AuthFields'
import { BRAND } from '../brand'

export default function LoginPage() {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [isSubmitting, setIsSubmitting] = useState(false)
  const { login } = useAuth()
  const registered = (useLocation().state as { registered?: boolean } | null)?.registered

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault()
    setError('')
    setIsSubmitting(true)
    try {
      const res = await authService.login(email, password)
      // AuthLayout redirects to the dashboard as soon as the user is set
      login(res.user, res.access_token)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Sign-in failed. Please try again.')
    } finally {
      setIsSubmitting(false)
    }
  }

  return (
    <form onSubmit={handleSubmit} className="space-y-5" noValidate={false}>
      <div>
        <h1 className="font-display text-2xl font-bold tracking-tight text-fg">Welcome back</h1>
        <p className="mt-1 text-sm text-fg-muted">Sign in to continue to your assistant.</p>
      </div>

      {registered && !error && <FormAlert tone="success">Account created. You can sign in now.</FormAlert>}
      {error && <FormAlert tone="error">{error}</FormAlert>}

      <Field
        id="email"
        label="Email"
        type="email"
        required
        value={email}
        onChange={(e) => {
          setEmail(e.target.value)
          if (error) setError('')
        }}
        placeholder="you@example.com"
        autoComplete="email"
      />
      <PasswordField
        id="password"
        label="Password"
        required
        value={password}
        onChange={(e) => {
          setPassword(e.target.value)
          if (error) setError('')
        }}
        autoComplete="current-password"
      />

      <button type="submit" disabled={isSubmitting} className={`${btn.primary} w-full py-3`}>
        {isSubmitting && <Loader2 size={16} className="animate-spin" aria-hidden="true" />}
        {isSubmitting ? 'Signing in…' : 'Sign in'}
      </button>

      <p className="text-center text-sm text-fg-muted">
        New to {BRAND.name}?{' '}
        <Link to="/register" className="font-semibold text-accent-text hover:underline underline-offset-2">
          Create an account
        </Link>
      </p>
    </form>
  )
}
