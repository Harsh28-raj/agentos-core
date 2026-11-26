import { CheckCircle2, CircleDashed, Clock3, XCircle } from 'lucide-react'
import type { ReactNode } from 'react'

type Status = 'completed' | 'in_progress' | 'pending' | 'failed' | 'online' | 'offline'

// Meaning never relies on colour alone: every status has an icon and a text label.
const STYLES: Record<Status, { label: string; icon: ReactNode; className: string }> = {
  completed: { label: 'Done', icon: <CheckCircle2 size={12} />, className: 'text-accent-text bg-accent/10 border-accent/25' },
  online: { label: 'Online', icon: <CheckCircle2 size={12} />, className: 'text-accent-text bg-accent/10 border-accent/25' },
  in_progress: { label: 'Running', icon: <CircleDashed size={12} className="animate-spin" />, className: 'text-info bg-info/10 border-info/25' },
  pending: { label: 'Needs approval', icon: <Clock3 size={12} />, className: 'text-warning bg-warning/10 border-warning/30' },
  failed: { label: 'Failed', icon: <XCircle size={12} />, className: 'text-danger bg-danger/10 border-danger/25' },
  offline: { label: 'Off', icon: <XCircle size={12} />, className: 'text-fg-muted bg-subtle border-line' },
}

export function StatusBadge({ status, label }: { status: Status; label?: string }) {
  const s = STYLES[status] ?? STYLES.offline
  return (
    <span className={`inline-flex shrink-0 items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-semibold ${s.className}`}>
      <span aria-hidden="true">{s.icon}</span>
      {label ?? s.label}
    </span>
  )
}
