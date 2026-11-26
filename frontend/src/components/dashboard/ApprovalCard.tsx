import { useState } from 'react'
import { Check, Pencil, X } from 'lucide-react'
import type { ApprovalAction, InterruptData, PendingAction } from '../../types'

const HIDDEN_KEYS = new Set(['message', 'tool', 'action'])
const READ_ONLY_KEYS = new Set(['draft_id'])
const MULTILINE_KEYS = new Set(['body', 'description', 'code', 'fact'])
const LABELS: Record<string, string> = {
  send_email: 'Send email',
  create_calendar_event: 'Create calendar event',
  python_code_interpreter: 'Run Python code on the server',
  remember_fact: 'Save to long-term memory',
}
// Fields that can be edited even when the agent left them empty (e.g. no description yet)
const EDITABLE: Record<string, { key: string; list?: boolean }[]> = {
  send_email: [{ key: 'recipient' }, { key: 'subject' }, { key: 'body' }],
  create_calendar_event: [
    { key: 'summary' },
    { key: 'start_time' },
    { key: 'end_time' },
    { key: 'attendees', list: true },
    { key: 'description' },
  ],
  python_code_interpreter: [{ key: 'code' }],
  remember_fact: [{ key: 'fact' }],
}

export interface Decision {
  action: ApprovalAction
  updatedArgs?: Record<string, unknown>
  interruptId?: string
}

interface Props {
  actions: PendingAction[]
  busy: boolean
  onDecide: (decision: Decision) => void
}

function display(value: unknown): string {
  if (Array.isArray(value)) return value.join(', ')
  if (value === null || value === undefined) return ''
  return String(value)
}

interface Field {
  key: string
  value: unknown
  list: boolean
}

function fieldsOf(data: InterruptData, editing: boolean): Field[] {
  const known = EDITABLE[data.tool ?? ''] ?? []
  const fields: Field[] = Object.entries(data)
    .filter(([key, value]) => !HIDDEN_KEYS.has(key) && value !== null && value !== undefined && value !== '')
    .filter(([, value]) => !(Array.isArray(value) && value.length === 0) || editing)
    .map(([key, value]) => ({ key, value, list: Array.isArray(value) || known.some((k) => k.key === key && k.list) }))
  if (editing) {
    for (const k of known) {
      if (!fields.some((f) => f.key === k.key)) fields.push({ key: k.key, value: k.list ? [] : '', list: !!k.list })
    }
  }
  return fields
}

function ActionDetails({
  action,
  editing,
  draft,
  setDraft,
}: {
  action: PendingAction
  editing: boolean
  draft: Record<string, string>
  setDraft: (next: Record<string, string>) => void
}) {
  const fields = fieldsOf(action.data, editing)
  const inputClass =
    'w-full rounded border border-neutral-300 dark:border-neutral-700 bg-white dark:bg-neutral-900 px-2 py-1 text-sm'
  return (
    <dl className="space-y-2">
      {fields.map(({ key, value }) => (
        <div key={key} className="grid grid-cols-[110px_1fr] gap-2 items-start">
          <dt className="text-neutral-500 dark:text-neutral-400 text-xs uppercase pt-1">{key.replace(/_/g, ' ')}</dt>
          <dd className="text-neutral-800 dark:text-neutral-200 break-words">
            {editing && !READ_ONLY_KEYS.has(key) ? (
              MULTILINE_KEYS.has(key) ? (
                <textarea
                  value={draft[key] ?? display(value)}
                  onChange={(e) => setDraft({ ...draft, [key]: e.target.value })}
                  rows={key === 'code' ? 8 : 4}
                  className={`${inputClass} ${key === 'code' ? 'font-mono' : ''}`}
                />
              ) : (
                <input
                  value={draft[key] ?? display(value)}
                  onChange={(e) => setDraft({ ...draft, [key]: e.target.value })}
                  className={inputClass}
                />
              )
            ) : (
              <span className={`whitespace-pre-wrap ${key === 'code' ? 'font-mono text-xs' : ''}`}>{display(value)}</span>
            )}
          </dd>
        </div>
      ))}
    </dl>
  )
}

/** Approve / Reject / Edit card for the action(s) paused by a tool's interrupt().
 *  Approve and Reject apply to every action listed, so every action is shown in full. */
export function ApprovalCard({ actions, busy, onDecide }: Props) {
  const [editingId, setEditingId] = useState<string | null>(null)
  const [draft, setDraft] = useState<Record<string, string>>({})
  const many = actions.length > 1

  const startEdit = (id: string) => {
    setDraft({})
    setEditingId(id)
  }

  const submitEdit = (action: PendingAction) => {
    const updated: Record<string, unknown> = {}
    for (const { key, value, list } of fieldsOf(action.data, true)) {
      if (READ_ONLY_KEYS.has(key) || draft[key] === undefined || draft[key] === display(value)) continue
      updated[key] = list ? draft[key].split(',').map((s) => s.trim()).filter(Boolean) : draft[key]
    }
    if (Object.keys(updated).length === 0) onDecide({ action: 'CONFIRM' })
    else onDecide({ action: 'EDIT', updatedArgs: updated, interruptId: action.id })
  }

  const button = 'inline-flex items-center gap-1 rounded px-3 py-1.5 disabled:opacity-50'
  const outline = `${button} border border-neutral-300 dark:border-neutral-700 hover:bg-neutral-100 dark:hover:bg-neutral-800`

  return (
    <div className="rounded-lg border border-amber-500/40 bg-amber-50 dark:bg-amber-500/5 p-4 font-mono text-sm space-y-3">
      <div className="text-amber-700 dark:text-amber-400 font-bold uppercase tracking-wider text-xs">
        ⏸ Approval required{many ? `: ${actions.length} actions` : ''}
      </div>

      {actions.map((action, i) => {
        const editing = editingId === action.id
        const title = LABELS[action.data.tool ?? ''] ?? action.data.action ?? 'Action'
        return (
          <div key={action.id} className={many ? 'rounded border border-amber-500/30 p-3 space-y-2' : 'space-y-2'}>
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-bold text-neutral-700 dark:text-neutral-300">
                {many ? `${i + 1}. ` : ''}
                {title}
              </span>
              {!editing && editingId === null && (
                <button disabled={busy} onClick={() => startEdit(action.id)} className={`${outline} text-xs py-1`}>
                  <Pencil size={12} /> Edit
                </button>
              )}
            </div>
            <ActionDetails action={action} editing={editing} draft={draft} setDraft={setDraft} />
            {editing && (
              <div className="flex flex-wrap gap-2 pt-1">
                <button disabled={busy} onClick={() => submitEdit(action)} className={`${button} bg-emerald-600 text-white hover:bg-emerald-500`}>
                  <Check size={14} /> {many ? `Save & approve all ${actions.length}` : 'Save & approve'}
                </button>
                <button disabled={busy} onClick={() => setEditingId(null)} className={outline}>
                  Cancel edit
                </button>
              </div>
            )}
          </div>
        )
      })}

      {editingId === null && (
        <div className="flex flex-wrap gap-2 pt-1">
          <button disabled={busy} onClick={() => onDecide({ action: 'CONFIRM' })} className={`${button} bg-emerald-600 text-white hover:bg-emerald-500`}>
            <Check size={14} /> {many ? `Approve all ${actions.length}` : 'Approve'}
          </button>
          <button disabled={busy} onClick={() => onDecide({ action: 'REJECT' })} className={`${button} bg-red-600 text-white hover:bg-red-500`}>
            <X size={14} /> {many ? `Reject all ${actions.length}` : 'Reject'}
          </button>
        </div>
      )}
    </div>
  )
}
