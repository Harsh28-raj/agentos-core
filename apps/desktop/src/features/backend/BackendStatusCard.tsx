import { CircleAlert, CircleCheck, LoaderCircle, type LucideIcon, PowerOff, RotateCw } from 'lucide-react'
import { useState } from 'react'

import { type BackendState, type BackendStatus, restartBackend } from '../../lib/tauri'

const VIEW: Record<BackendState, { label: string; icon: LucideIcon; tone: string }> = {
  starting: { label: 'Starting the assistant…', icon: LoaderCircle, tone: 'text-info' },
  ready: { label: 'Connected', icon: CircleCheck, tone: 'text-accent-text' },
  restarting: { label: 'Restarting the assistant…', icon: RotateCw, tone: 'text-warning' },
  failed: { label: 'The assistant could not start', icon: CircleAlert, tone: 'text-danger' },
  stopped: { label: 'Stopped', icon: PowerOff, tone: 'text-fg-subtle' },
}

interface Props {
  status: BackendStatus | null
  onRetry?: () => Promise<void>
}

/** Backend state as icon + text (never colour alone), with the reason and a Retry button when it failed. */
export function BackendStatusCard({ status, onRetry = restartBackend }: Props) {
  const [retrying, setRetrying] = useState(false)
  if (!status) return null
  const { label, icon: Icon, tone } = VIEW[status.state]
  const busy = status.state === 'starting' || status.state === 'restarting'

  const retry = async () => {
    setRetrying(true)
    try {
      await onRetry()
    } finally {
      setRetrying(false)
    }
  }

  return (
    <div role="status" className="flex flex-col gap-2 rounded-lg border border-line bg-surface p-4">
      <p className={`flex items-center gap-2 text-sm font-medium ${tone}`}>
        <Icon aria-hidden size={16} className={busy ? 'animate-spin motion-reduce:animate-none' : undefined} />
        {label}
        {status.state === 'restarting' && status.attempt ? ` (attempt ${status.attempt})` : null}
      </p>
      {status.reason && <p className="selectable text-sm text-fg-muted">{status.reason}</p>}
      {status.stderrTail && (
        <details className="text-xs text-fg-subtle">
          <summary className="cursor-pointer">Technical details</summary>
          <pre className="selectable mt-2 max-h-48 overflow-auto whitespace-pre-wrap font-mono">{status.stderrTail}</pre>
        </details>
      )}
      {status.state === 'failed' && (
        <button
          type="button"
          onClick={retry}
          disabled={retrying}
          className="self-start cursor-pointer rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-accent-fg disabled:opacity-60"
        >
          {retrying ? 'Retrying…' : 'Retry'}
        </button>
      )}
    </div>
  )
}
