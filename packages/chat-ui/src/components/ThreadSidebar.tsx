import { useState } from 'react'
import type { FormEvent } from 'react'
import { Check, MessageSquare, MessageSquarePlus, Pencil, Trash2, X } from 'lucide-react'
import { btn, focusRing } from 'shared/ui'
import type { ThreadSummary } from 'api-client'

interface Props {
  threads: ThreadSummary[]
  loaded: boolean
  activeId: string
  busy: boolean
  onSelect: (id: string) => void
  onNew: () => void
  onRename: (id: string, title: string) => Promise<void>
  onDelete: (id: string) => Promise<void>
}

const DAY = 24 * 60 * 60 * 1000

function groupOf(updated: string | null): string {
  if (!updated) return 'Older'
  const then = new Date(updated + 'Z')
  const today = new Date()
  today.setHours(0, 0, 0, 0)
  const diff = today.getTime() - new Date(then).setHours(0, 0, 0, 0)
  if (diff <= 0) return 'Today'
  if (diff <= DAY) return 'Yesterday'
  if (diff <= 7 * DAY) return 'Previous 7 days'
  return 'Older'
}

const ORDER = ['Today', 'Yesterday', 'Previous 7 days', 'Older']

/** Conversation history: New chat on top, conversations grouped by recency. */
export function ThreadSidebar({ threads, loaded, activeId, busy, onSelect, onNew, onRename, onDelete }: Props) {
  const [editing, setEditing] = useState<string | null>(null)
  const [title, setTitle] = useState('')

  const groups = ORDER.map((name) => ({ name, items: threads.filter((t) => groupOf(t.updated_at) === name) })).filter(
    (g) => g.items.length,
  )

  const saveRename = async (e: FormEvent, id: string) => {
    e.preventDefault()
    const next = title.trim()
    if (next) await onRename(id, next)
    setEditing(null)
  }

  return (
    <nav className="flex h-full min-h-0 flex-col" aria-label="Conversations">
      <div className="shrink-0 p-3">
        <button onClick={onNew} disabled={busy} className={`${btn.primary} w-full`}>
          <MessageSquarePlus size={17} aria-hidden="true" /> New chat
        </button>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto px-2 pb-3">
        {loaded && threads.length === 0 && (
          <p className="px-3 py-6 text-center text-sm text-fg-muted">
            Your conversations will appear here after your first message.
          </p>
        )}
        {groups.map((group) => (
          <section key={group.name} className="mt-3 first:mt-0">
            <h3 className="px-3 pb-1 pt-2 text-[11px] font-semibold uppercase tracking-wider text-fg-subtle">{group.name}</h3>
            <ul className="space-y-0.5">
              {group.items.map((t) => {
                const active = t.thread_id === activeId
                if (editing === t.thread_id) {
                  return (
                    <li key={t.thread_id}>
                      <form onSubmit={(e) => saveRename(e, t.thread_id)} className="flex items-center gap-1 rounded-lg bg-subtle px-2 py-1.5">
                        <label htmlFor={`rename-${t.thread_id}`} className="sr-only">Conversation name</label>
                        <input
                          id={`rename-${t.thread_id}`}
                          autoFocus
                          value={title}
                          maxLength={80}
                          onChange={(e) => setTitle(e.target.value)}
                          onKeyDown={(e) => e.key === 'Escape' && setEditing(null)}
                          className="min-w-0 flex-1 rounded-md border border-line-strong bg-surface px-2 py-1 text-sm text-fg focus:border-accent focus:outline-none"
                        />
                        <button type="submit" className={`${btn.icon} p-1.5`} aria-label="Save name"><Check size={15} /></button>
                        <button type="button" onClick={() => setEditing(null)} className={`${btn.icon} p-1.5`} aria-label="Cancel rename"><X size={15} /></button>
                      </form>
                    </li>
                  )
                }
                return (
                  <li key={t.thread_id} className="group relative">
                    <button
                      onClick={() => onSelect(t.thread_id)}
                      disabled={busy && !active}
                      aria-current={active ? 'page' : undefined}
                      className={`flex w-full items-center gap-2.5 rounded-lg py-2 pl-3 pr-16 text-left text-sm transition-colors ${focusRing} ${
                        active ? 'bg-accent/12 font-semibold text-fg' : 'text-fg-muted hover:bg-subtle hover:text-fg'
                      }`}
                      title={t.title}
                    >
                      <MessageSquare size={15} className={`shrink-0 ${active ? 'text-accent-text' : 'text-fg-subtle'}`} aria-hidden="true" />
                      <span className="truncate">{t.title}</span>
                    </button>
                    <div className={`absolute inset-y-0 right-1 flex items-center gap-0.5 ${active ? '' : 'opacity-0 group-hover:opacity-100 group-focus-within:opacity-100'}`}>
                      <button
                        onClick={() => {
                          setTitle(t.title)
                          setEditing(t.thread_id)
                        }}
                        className={`${btn.icon} p-1.5`}
                        aria-label={`Rename "${t.title}"`}
                        title="Rename"
                      >
                        <Pencil size={14} />
                      </button>
                      <button
                        onClick={() => onDelete(t.thread_id)}
                        disabled={busy && active}
                        className={`${btn.icon} p-1.5 hover:text-danger`}
                        aria-label={`Delete "${t.title}"`}
                        title="Delete"
                      >
                        <Trash2 size={14} />
                      </button>
                    </div>
                  </li>
                )
              })}
            </ul>
          </section>
        ))}
      </div>
    </nav>
  )
}
