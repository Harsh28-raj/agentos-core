import { useEffect, useState } from 'react'

import { Section } from '../../components/Section'
import { cx, ui } from '../../components/ui'
import {
  POLL_MS, useGoogleConnect, useGoogleDisconnect, useGoogleStatus, useRefreshOnGoogleChange, WAIT_LIMIT_MS,
} from './googleQueries'
import { useUpdateSettings } from './queries'

interface Props {
  /** Poll interval while waiting for the browser; tests shorten it. */
  pollMs?: number
  /** How long to wait for the browser before giving up. */
  waitLimitMs?: number
  /** Saving the client id takes effect after a restart. */
  onRestartNeeded?: () => void
}

/** Connect Google (Gmail, Calendar) from the desktop app (SPEC-P5.1b): consent happens in the default browser. */
export function GoogleSection({ pollMs = POLL_MS, waitLimitMs = WAIT_LIMIT_MS, onRestartNeeded }: Props) {
  const [started, setStarted] = useState(false)
  const [timedOut, setTimedOut] = useState(false)
  const connect = useGoogleConnect()
  const disconnect = useGoogleDisconnect()
  const polling = started && !timedOut
  const status = useGoogleStatus(polling, pollMs)
  const connected = status.data?.connected ?? false
  useRefreshOnGoogleChange(status.data?.connected)
  const waiting = polling && !connected

  useEffect(() => {
    if (!waiting) return
    const timer = setTimeout(() => setTimedOut(true), waitLimitMs)
    return () => clearTimeout(timer)
  }, [waiting, waitLimitMs])

  const start = () => {
    setTimedOut(false)
    connect.mutate(undefined, { onSuccess: () => setStarted(true) })
  }
  const stop = () => disconnect.mutate(undefined, { onSuccess: () => setStarted(false) })

  return (
    <Section title="Google" description="Gmail and Calendar. Tokens are kept in the keychain of this computer.">
      {status.error && <p className={ui.error}>{status.error.message}</p>}
      {status.data && !status.data.configured && <ClientIdForm onSaved={onRestartNeeded} />}
      {status.data?.configured && (
        <div className="flex items-center justify-between gap-2">
          <span className="text-sm text-fg">
            {connected ? 'Connected' : waiting ? 'Finish signing in in your browser…' : 'Not connected'}
          </span>
          {connected ? (
            <button
              type="button"
              className={cx(ui.button, ui.danger)}
              onClick={stop}
              disabled={disconnect.isPending}
            >
              Disconnect
            </button>
          ) : (
            <button
              type="button"
              className={cx(ui.button, ui.primary)}
              onClick={start}
              disabled={connect.isPending || waiting}
            >
              Connect
            </button>
          )}
        </div>
      )}
      {waiting && connect.data && !connect.data.opened && (
        <p className={ui.hint}>
          Open this address in your browser: <span className="selectable break-all font-mono">{connect.data.url}</span>
        </p>
      )}
      {timedOut && <p className={ui.error}>Sign-in did not finish in time. Try Connect again.</p>}
      {connect.error && <p className={ui.error}>{connect.error.message}</p>}
      {disconnect.error && <p className={ui.error}>{disconnect.error.message}</p>}
    </Section>
  )
}

/** Not configured yet: the OAuth client id is entered here (written to config.toml); the secret goes in the keys above. */
function ClientIdForm({ onSaved }: { onSaved?: () => void }) {
  const [clientId, setClientId] = useState('')
  const update = useUpdateSettings()
  const save = () => update.mutate({ google_client_id: clientId.trim() }, { onSuccess: () => onSaved?.() })
  return (
    <div className="flex flex-col gap-2">
      <p className={ui.hint}>
        Not set up yet. In Google Cloud, create a “Desktop app” OAuth client, paste its client ID here, save its secret
        above as “Google client secret”, then restart.
      </p>
      <form
        className="flex gap-2"
        onSubmit={(e) => {
          e.preventDefault()
          save()
        }}
      >
        <input
          className={cx(ui.input, 'flex-1 font-mono')}
          aria-label="Google OAuth client ID"
          placeholder="1234…apps.googleusercontent.com"
          value={clientId}
          onChange={(e) => setClientId(e.target.value)}
        />
        <button type="submit" className={cx(ui.button, ui.primary)} disabled={!clientId.trim() || update.isPending}>
          Save
        </button>
      </form>
      {update.isSuccess && <p className={ui.hint}>Saved. Restart to use it.</p>}
      {update.error && <p className={ui.error}>{update.error.message}</p>}
    </div>
  )
}
