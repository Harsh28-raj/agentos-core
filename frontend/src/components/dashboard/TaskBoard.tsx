import { Activity } from 'lucide-react'
import { Card } from '../common/Card'
import { StatusBadge } from '../common/StatusBadge'
import type { LogEntry } from '../../types'

interface ToolRun {
  id: string
  tool: string
  status: 'completed' | 'in_progress' | 'failed' | 'pending'
  at: string | null
}

/** Tool calls of the current conversation, built from the audit log. */
function toolRuns(logs: LogEntry[]): ToolRun[] {
  const runs = new Map<string, ToolRun>()
  for (const log of logs) {
    if (!log.tool_name || log.tool_name.startsWith('HITL_')) continue
    // The server decides failure from the tool result, so an email subject that merely
    // contains the word "error" is not shown as a failed tool call
    const status =
      log.status === 'completed' || log.status === 'failed'
        ? log.status
        : log.status === 'awaiting_approval'
          ? 'pending'
          : 'in_progress'
    runs.set(log.run_id, { id: log.run_id, tool: log.tool_name, status, at: log.created_at })
  }
  // A tool paused for approval is re-run on resume: hide the paused attempt once a later run exists
  const ordered = [...runs.values()]
  const visible = ordered.filter(
    (run, i) => run.status !== 'pending' || !ordered.slice(i + 1).some((later) => later.tool === run.tool),
  )
  return visible.reverse().slice(0, 8)
}

const pretty = (tool: string) => tool.replace(/_/g, ' ').replace(/^\w/, (c) => c.toUpperCase())
const time = (at: string | null) => (at ? new Date(at + 'Z').toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : '')

export function TaskBoard({ logs, error }: { logs: LogEntry[]; error: string }) {
  const runs = toolRuns(logs)
  return (
    <Card title="Activity" icon={<Activity size={15} />}>
      {error && <p role="alert" className="text-sm text-danger">{error}</p>}
      {!error && runs.length === 0 && (
        <p className="text-sm text-fg-muted">Tools the assistant uses in this conversation show up here.</p>
      )}
      <ol className="space-y-1">
        {runs.map((run) => (
          <li key={run.id} className="flex items-center gap-3 rounded-lg px-2 py-2 hover:bg-subtle transition-colors">
            <div className="min-w-0 flex-1">
              <p className="truncate text-sm font-semibold text-fg">{pretty(run.tool)}</p>
              <p className="font-mono text-[11px] text-fg-subtle">{time(run.at)}</p>
            </div>
            <StatusBadge status={run.status} />
          </li>
        ))}
      </ol>
    </Card>
  )
}
