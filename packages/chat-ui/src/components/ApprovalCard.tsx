import { useState } from 'react'
import type { ReactNode } from 'react'
import { BrainCircuit, CalendarPlus, Check, Code2, Mail, Pencil, ShieldCheck, X, Zap } from 'lucide-react'
import { btn, input as inputBase } from 'shared/ui'
import type { InterruptData, PendingAction } from 'api-client'

import type { Decision } from '../model'

const ICONS: Record<string, ReactNode> = {
  send_email: <Mail size={16} />,
  create_calendar_event: <CalendarPlus size={16} />,
  python_code_interpreter: <Code2 size={16} />,
  remember_fact: <BrainCircuit size={16} />,
  extension_tool: <Zap size={16} />,
}

const HIDDEN_KEYS = new Set(['message', 'tool', 'action'])
const READ_ONLY_KEYS = new Set(['draft_id', 'extension', 'extension_id', 'extension_tool', 'tool_description'])
const MULTILINE_KEYS = new Set(['body', 'description', 'code', 'fact', 'arguments_json'])
const LABELS: Record<string, string> = {
  send_email: 'Send email',
  create_calendar_event: 'Create calendar event',
  python_code_interpreter: 'Run Python code on the server',
  remember_fact: 'Save to long-term memory',
  extension_tool: 'Run an extension tool',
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
  extension_tool: [{ key: 'arguments_json' }],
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
  const inputClass = `${inputBase} py-2`
  const fieldId = (key: string) => `approval-${action.id || 'a'}-${key}`
  return (
    <dl className="space-y-2.5">
      {fields.map(({ key, value }) => (
        <div key={key} className="grid gap-1 sm:grid-cols-[120px_1fr] sm:gap-3 items-start">
          <dt className="pt-0.5 text-xs font-semibold uppercase tracking-wide text-fg-subtle">
            <label htmlFor={fieldId(key)}>{key.replace(/_/g, ' ')}</label>
          </dt>
          <dd className="text-sm text-fg break-words">
            {editing && !READ_ONLY_KEYS.has(key) ? (
              MULTILINE_KEYS.has(key) ? (
                <textarea
                  id={fieldId(key)}
                  value={draft[key] ?? display(value)}
                  onChange={(e) => setDraft({ ...draft, [key]: e.target.value })}
                  rows={key === 'code' ? 8 : 4}
                  className={`${inputClass} ${key === 'code' ? 'font-mono' : ''}`}
                />
              ) : (
                <input
                  id={fieldId(key)}
                  value={draft[key] ?? display(value)}
                  onChange={(e) => setDraft({ ...draft, [key]: e.target.value })}
                  className={inputClass}
                />
              )
            ) : (
              key === 'code' ? (
                <pre id={fieldId(key)} className="overflow-x-auto rounded-lg border border-line bg-canvas p-3 font-mono text-xs">{display(value)}</pre>
              ) : (
                <span id={fieldId(key)} className="whitespace-pre-wrap">{display(value)}</span>
              )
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

  return (
    <div className="rounded-2xl border border-warning/35 bg-warning/[0.06] p-4 sm:p-5 space-y-4 animate-fade-up" role="group" aria-label="Actions waiting for your approval">
      <div className="flex items-start gap-3">
        <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-warning/15 text-warning" aria-hidden="true">
          <ShieldCheck size={17} />
        </span>
        <div>
          <p className="font-display text-sm font-bold text-fg">
            Needs your approval{many ? ` · ${actions.length} actions` : ''}
          </p>
          <p className="text-xs text-fg-muted">Nothing happens until you decide. Review the details below.</p>
        </div>
      </div>

      {actions.map((action, i) => {
        const editing = editingId === action.id
        const title = LABELS[action.data.tool ?? ''] ?? action.data.action ?? 'Action'
        return (
          <div key={action.id} className="rounded-xl border border-line bg-surface p-4 space-y-3">
            <div className="flex items-center justify-between gap-2">
              <span className="flex items-center gap-2 text-sm font-bold text-fg">
                <span className="text-fg-muted" aria-hidden="true">{ICONS[action.data.tool ?? ''] ?? <Zap size={16} />}</span>
                {many ? `${i + 1}. ` : ''}
                {title}
              </span>
              {!editing && editingId === null && (
                <button disabled={busy} onClick={() => startEdit(action.id)} className={`${btn.ghost} py-1.5 text-xs`}>
                  <Pencil size={13} aria-hidden="true" /> Edit
                </button>
              )}
            </div>
            <ActionDetails action={action} editing={editing} draft={draft} setDraft={setDraft} />
            {editing && (
              <div className="flex flex-wrap gap-2 pt-1">
                <button disabled={busy} onClick={() => submitEdit(action)} className={btn.primary}>
                  <Check size={15} aria-hidden="true" /> {many ? `Save & approve all ${actions.length}` : 'Save & approve'}
                </button>
                <button disabled={busy} onClick={() => setEditingId(null)} className={btn.secondary}>
                  Cancel edit
                </button>
              </div>
            )}
          </div>
        )
      })}

      {editingId === null && (
        <div className="flex flex-wrap gap-2 pt-1">
          <button disabled={busy} onClick={() => onDecide({ action: 'CONFIRM' })} className={btn.primary}>
            <Check size={15} aria-hidden="true" /> {many ? `Approve all ${actions.length}` : 'Approve'}
          </button>
          <button disabled={busy} onClick={() => onDecide({ action: 'REJECT' })} className={btn.secondary}>
            <X size={15} aria-hidden="true" /> {many ? `Reject all ${actions.length}` : 'Reject'}
          </button>
        </div>
      )}
    </div>
  )
}
