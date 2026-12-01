import { RotateCw } from 'lucide-react'
import { useState } from 'react'

import { cx, ui } from '../../components/ui'
import { restartBackend } from '../../lib/tauri'

interface Props {
  onRestarted: () => void
  restart?: () => Promise<void>
}

/** Shown after a change that only applies once the assistant restarts. */
export function RestartBanner({ onRestarted, restart = restartBackend }: Props) {
  const [busy, setBusy] = useState(false)
  const run = async () => {
    setBusy(true)
    try {
      await restart()
      onRestarted()
    } finally {
      setBusy(false)
    }
  }
  return (
    <div role="status" className="flex items-center justify-between gap-3 rounded-lg border border-warning/40 bg-warning/10 p-3">
      <p className="text-sm text-fg">Some changes apply after the assistant restarts (about 5 seconds).</p>
      <button type="button" className={cx(ui.button, ui.secondary)} onClick={run} disabled={busy}>
        <RotateCw aria-hidden size={14} />
        {busy ? 'Restarting…' : 'Restart now'}
      </button>
    </div>
  )
}
