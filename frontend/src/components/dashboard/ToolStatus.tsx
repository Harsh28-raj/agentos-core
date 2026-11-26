import { useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import { BrainCircuit, Calculator, CalendarDays, Code2, CloudSun, Eye, Globe, Loader2, Mail, Plug, Wrench } from 'lucide-react'
import { Card } from '../common/Card'
import { StatusBadge } from '../common/StatusBadge'
import { btn } from '../common/ui'
import { useSystemStatus } from '../../hooks/useDashboardData'
import { chatService } from '../../services/chatService'

const TOOL_ICONS: Record<string, ReactNode> = {
  'Web Search': <Globe size={16} />,
  'Weather API': <CloudSun size={16} />,
  Calculator: <Calculator size={16} />,
  'Long-term Memory': <BrainCircuit size={16} />,
  'Code Interpreter': <Code2 size={16} />,
  Vision: <Eye size={16} />,
  'Gmail Agent': <Mail size={16} />,
  'Calendar Agent': <CalendarDays size={16} />,
}

// React StrictMode runs effects twice in development. Both runs must wait for the same
// completion; otherwise the second run reads "not connected" before the sign-in is saved.
let pendingCompletion: Promise<string> | null = null

export function ToolStatus() {
  const { status, error, reload } = useSystemStatus()
  const [google, setGoogle] = useState<{ configured: boolean; connected: boolean } | null>(null)
  const [busy, setBusy] = useState(false)
  // Result of the Google OAuth redirect (?google=connected|error)
  const [notice, setNotice] = useState(() => {
    const result = new URLSearchParams(window.location.search).get('google')
    if (!result) return ''
    return result === 'connected' ? 'Google account connected.' : 'Google connection failed. Please try again.'
  })

  useEffect(() => {
    const params = new URLSearchParams(window.location.search)
    const fragment = new URLSearchParams(window.location.hash.slice(1))
    const code = fragment.get('google_code')
    const state = fragment.get('google_state')
    if (params.has('google') || code) {
      // Remove the one-time code from the address bar and history straight away
      params.delete('google')
      const query = params.toString()
      window.history.replaceState({}, '', `${window.location.pathname}${query ? `?${query}` : ''}`)
    }
    let cancelled = false
    if (code && state && !pendingCompletion) {
      // The server stores the Google tokens only for the account that started the sign-in
      pendingCompletion = chatService
        .googleComplete(code, state)
        .then(() => 'Google account connected.')
        .catch((err) => (err instanceof Error ? err.message : 'Google connection failed. Please try again.'))
        .finally(() => reload())
    }
    const finish = async () => {
      if (pendingCompletion) {
        const message = await pendingCompletion
        if (!cancelled) setNotice(message)
      }
      try {
        const next = await chatService.googleStatus()
        if (!cancelled) setGoogle(next)
      } catch {
        if (!cancelled) setGoogle(null)
      }
    }
    finish()
    return () => {
      cancelled = true
    }
  }, [reload])

  const connect = async () => {
    setBusy(true)
    try {
      window.location.href = (await chatService.googleAuthorize()).url
    } catch (err) {
      setNotice(err instanceof Error ? err.message : 'Could not start Google sign-in')
      setBusy(false)
    }
  }

  const disconnect = async () => {
    setBusy(true)
    try {
      const res = await chatService.googleDisconnect()
      setGoogle({ configured: google?.configured ?? true, connected: res.connected })
      setNotice('Google account disconnected.')
      reload()
    } catch (err) {
      setNotice(err instanceof Error ? err.message : 'Could not disconnect Google')
    } finally {
      setBusy(false)
    }
  }

  const googleButton = google?.configured && (
    <button onClick={google.connected ? disconnect : connect} disabled={busy} className={`${google.connected ? btn.ghost : btn.secondary} px-2.5 py-1.5 text-xs`}>
      <Plug size={13} aria-hidden="true" />
      {google.connected ? 'Disconnect Google' : 'Connect Google'}
    </button>
  )

  const failed = /fail|error|could not|expired|different/i.test(notice)
  return (
    <Card title="Tools" icon={<Wrench size={15} />} headerAction={googleButton}>
      <div className="space-y-2">
        {notice && (
          <p role="status" className={`rounded-lg border px-3 py-2 text-xs ${failed ? 'border-danger/30 bg-danger/8 text-danger' : 'border-accent/25 bg-accent/8 text-accent-text'}`}>
            {notice}
          </p>
        )}
        {error && <p role="alert" className="rounded-lg border border-danger/30 bg-danger/8 px-3 py-2 text-xs text-danger">{error}</p>}
        {!status && !error && (
          <p className="flex items-center gap-2 text-sm text-fg-muted">
            <Loader2 size={15} className="animate-spin" aria-hidden="true" /> Checking tools…
          </p>
        )}
        <ul className="space-y-1.5">
          {status?.tools.map((tool) => {
            const online = tool.status === 'ONLINE'
            return (
              <li key={tool.name} className="flex items-center gap-3 rounded-lg px-2 py-2 hover:bg-subtle transition-colors">
                <span className={`grid h-8 w-8 shrink-0 place-items-center rounded-lg ${online ? 'bg-accent/12 text-accent-text' : 'bg-subtle text-fg-subtle'}`} aria-hidden="true">
                  {TOOL_ICONS[tool.name] ?? <Wrench size={16} />}
                </span>
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-semibold text-fg">{tool.name}</p>
                  <p className="truncate text-xs text-fg-muted" title={tool.detail}>{tool.detail}</p>
                </div>
                <StatusBadge status={online ? 'online' : 'offline'} />
              </li>
            )
          })}
        </ul>
      </div>
    </Card>
  )
}
