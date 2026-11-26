import { History } from 'lucide-react'
import { Card } from '../common/Card'
import type { LogEntry } from '../../types'

function describe(log: LogEntry): string {
  if (log.action_taken) {
    const args = log.modified_args ?? log.original_args ?? {}
    const what = String(args.summary ?? args.subject ?? args.action ?? args.tool ?? 'action')
    const verb = { CONFIRM: 'Approved', REJECT: 'Rejected', EDIT: 'Edited and approved' }[log.action_taken] ?? log.action_taken
    return `${verb}: ${what}`
  }
  return `${log.tool_name}: ${(log.tool_output?.output ?? '').slice(0, 160)}`
}

/** Episodic memory: human decisions and tool results of this conversation (audit log). */
export function MemoryViewer({ logs, error }: { logs: LogEntry[]; error: string }) {
  const entries = logs
    .filter((log) => log.action_taken || (log.status === 'completed' && log.tool_output?.output))
    .slice(-6)
    .reverse()

  return (
    <Card title="History" icon={<History size={15} />}>
      {error && <p role="alert" className="text-sm text-danger">{error}</p>}
      {!error && entries.length === 0 && (
        <p className="text-sm text-fg-muted">Your approvals and tool results for this conversation are recorded here.</p>
      )}
      <ol className="relative space-y-4 border-l border-line pl-4">
        {entries.map((log) => (
          <li key={log.id} className="relative">
            <span
              className={`absolute -left-[21px] top-1.5 h-2.5 w-2.5 rounded-full ring-4 ring-surface ${log.action_taken === 'REJECT' ? 'bg-danger' : log.action_taken ? 'bg-warning' : 'bg-accent'}`}
              aria-hidden="true"
            />
            <p className="font-mono text-[11px] text-fg-subtle">
              {log.created_at ? new Date(log.created_at + 'Z').toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' }) : ''}
            </p>
            <p className="mt-0.5 text-sm leading-relaxed text-fg break-words line-clamp-3">{describe(log)}</p>
          </li>
        ))}
      </ol>
    </Card>
  )
}
