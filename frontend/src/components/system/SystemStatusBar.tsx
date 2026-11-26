import { useSystemStatus } from '../../hooks/useDashboardData'

/** Compact health pill: agent status + active tools. Colour is always paired with text. */
export function SystemStatusBar() {
  const { status, error } = useSystemStatus()
  const online = !error && status?.llm.status === 'ONLINE'
  const label = status ? (online ? 'Agent online' : 'Agent offline') : error ? 'Backend unreachable' : 'Connecting…'
  const tone = !status && !error ? 'bg-fg-subtle' : online ? 'bg-accent' : 'bg-danger'

  return (
    <div
      className="hidden sm:inline-flex items-center gap-2 rounded-full border border-line bg-surface px-3 py-1 text-xs font-semibold text-fg-muted"
      role="status"
      aria-live="polite"
    >
      <span className="relative flex h-2 w-2" aria-hidden="true">
        {online && <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-accent opacity-60" />}
        <span className={`relative inline-flex h-2 w-2 rounded-full ${tone}`} />
      </span>
      <span className="text-fg">{label}</span>
      {status && (
        <span className="border-l border-line pl-2">
          {status.active_tools}/{status.tools.length} tools
        </span>
      )}
    </div>
  )
}
