import { useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Loader2 } from 'lucide-react'
import { authService } from '../services/authService'
import { btn } from '../components/common/ui'
import { Field, FormAlert, PasswordField } from './AuthFields'

const MIN_PASSWORD_LENGTH = 8

export default function RegisterPage() {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [isSubmitting, setIsSubmitting] = useState(false)
  const navigate = useNavigate()

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault()
    setError('')
    setIsSubmitting(true)
    try {
      await authService.register(email, password)
      navigate('/login', { state: { registered: true } })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Registration failed. Please try again.')
    } finally {
      setIsSubmitting(false)
    }
  }

  const tooShort = password.length > 0 && password.length < MIN_PASSWORD_LENGTH

  return (
    <form onSubmit={handleSubmit} className="space-y-5">
      <div>
        <h1 className="font-display text-2xl font-bold tracking-tight text-fg">Create your account</h1>
        <p className="mt-1 text-sm text-fg-muted">Free to start. Connect Google whenever you're ready.</p>
      </div>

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
        minLength={MIN_PASSWORD_LENGTH}
        maxLength={72}
        value={password}
        onChange={(e) => {
          setPassword(e.target.value)
          if (error) setError('')
        }}
        autoComplete="new-password"
        aria-invalid={tooShort || undefined}
        hint={
          <span className={tooShort ? 'text-warning' : undefined}>
            At least {MIN_PASSWORD_LENGTH} characters{tooShort ? ` · ${MIN_PASSWORD_LENGTH - password.length} more` : ''}
          </span>
        }
      />

      <button type="submit" disabled={isSubmitting} className={`${btn.primary} w-full py-3`}>
        {isSubmitting && <Loader2 size={16} className="animate-spin" aria-hidden="true" />}
        {isSubmitting ? 'Creating account…' : 'Create account'}
      </button>

      <p className="text-center text-sm text-fg-muted">
        Already have an account?{' '}
        <Link to="/login" className="font-semibold text-accent-text hover:underline underline-offset-2">
          Sign in
        </Link>
      </p>
    </form>
  )
}
