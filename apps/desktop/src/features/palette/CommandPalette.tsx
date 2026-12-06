import { AppWindow, Calculator, MessageSquare, PanelsTopLeft } from 'lucide-react'
import type { LucideIcon } from 'lucide-react'
import { useEffect, useId, useMemo, useRef, useState } from 'react'

import type { Panel } from '../../app/panels'
import { useApi } from '../../lib/api/useApi'
import { setChatDraft } from '../../lib/chatDraft'
import { useDebouncedValue } from '../../lib/useDebouncedValue'
import { useFastAnswer } from './queries'

const DEBOUNCE_MS = 80
const CHAT_PANEL = 'chat'

interface Row {
  key: string
  icon: LucideIcon
  label: string
  hint: string
  run: () => void | Promise<void>
}

interface CommandPaletteProps {
  panels: readonly Pick<Panel, 'id' | 'title'>[]
  onNavigate: (panelId: string) => void
}

/** Ctrl+K / Cmd+K (SPEC-P6.3): math, Start Menu apps and panels without a model; anything else goes to Chat. */
export function CommandPalette({ panels, onNavigate }: CommandPaletteProps) {
  const [open, setOpen] = useState(false)

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        setOpen((value) => !value)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  if (!open) return null
  return <PaletteDialog panels={panels} onNavigate={onNavigate} onClose={() => setOpen(false)} />
}

function PaletteDialog({ panels, onNavigate, onClose }: CommandPaletteProps & { onClose: () => void }) {
  const { client } = useApi()
  const [text, setText] = useState('')
  const [selected, setSelected] = useState(0)
  const [note, setNote] = useState<string | null>(null)
  const settled = useDebouncedValue(text, DEBOUNCE_MS)
  const answer = useFastAnswer(settled)
  const inputRef = useRef<HTMLInputElement>(null)
  const listId = useId()

  useEffect(() => inputRef.current?.focus(), [])

  const rows = useMemo<Row[]>(() => {
    const query = text.trim()
    const out: Row[] = []
    const data = query && settled.trim() === query ? answer.data : undefined
    if (data?.math) {
      const { display } = data.math
      out.push({
        key: 'math', icon: Calculator, label: `= ${display}`, hint: 'Copy',
        run: async () => {
          await navigator.clipboard?.writeText(display.replaceAll(',', ''))
          setNote(`Copied ${display}`)
        },
      })
    }
    for (const app of data?.apps ?? []) {
      out.push({
        key: `app:${app.id}`, icon: AppWindow, label: app.name, hint: 'Open app',
        run: async () => {
          if (!client) return
          try {
            await client.fast.openApp(app.id)
            onClose()
          } catch {
            setNote(`Could not open ${app.name}`)
          }
        },
      })
    }
    const lower = query.toLowerCase()
    for (const panel of panels) {
      if (!lower || panel.title.toLowerCase().includes(lower)) {
        out.push({ key: `panel:${panel.id}`, icon: PanelsTopLeft, label: panel.title, hint: 'Go to',
                   run: () => { onNavigate(panel.id); onClose() } })
      }
    }
    if (query) {
      out.push({ key: 'ask', icon: MessageSquare, label: `Ask the agent: ${query}`, hint: 'Chat',
                 run: () => { setChatDraft(query); onNavigate(CHAT_PANEL); onClose() } })
    }
    return out
  }, [text, settled, answer.data, panels, client, onNavigate, onClose])

  const current = Math.min(selected, Math.max(rows.length - 1, 0))

  const onKeyDown = (event: React.KeyboardEvent) => {
    if (event.key === 'Escape') {
      event.preventDefault()
      onClose()
    } else if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault()
      const step = event.key === 'ArrowDown' ? 1 : -1
      setSelected((current + step + rows.length) % Math.max(rows.length, 1))
    } else if (event.key === 'Enter' && rows[current]) {
      event.preventDefault()
      void rows[current].run()
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center bg-black/40 pt-[15vh]" onMouseDown={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Command palette"
        className="w-full max-w-xl overflow-hidden rounded-lg border border-line bg-surface shadow-2xl"
        onMouseDown={(event) => event.stopPropagation()}
      >
        <input
          ref={inputRef}
          role="combobox"
          aria-expanded="true"
          aria-controls={listId}
          aria-activedescendant={rows[current] ? `${listId}-${current}` : undefined}
          aria-label="Command"
          value={text}
          onChange={(event) => { setText(event.target.value); setSelected(0); setNote(null) }}
          onKeyDown={onKeyDown}
          placeholder="Calculate, open an app, go to a panel, or ask…"
          maxLength={200}
          className="w-full border-b border-line bg-transparent px-4 py-3 text-sm text-fg outline-none placeholder:text-fg-subtle"
        />
        <ul id={listId} role="listbox" aria-label="Results" className="max-h-80 overflow-y-auto p-1">
          {rows.map((row, index) => (
            <li
              key={row.key}
              id={`${listId}-${index}`}
              role="option"
              aria-selected={index === current}
              onMouseEnter={() => setSelected(index)}
              onClick={() => void row.run()}
              className="flex cursor-pointer items-center gap-3 rounded-md px-3 py-2 text-sm text-fg-muted aria-selected:bg-accent/10 aria-selected:text-fg"
            >
              <row.icon aria-hidden size={16} />
              <span className="min-w-0 flex-1 truncate">{row.label}</span>
              <span className="text-xs text-fg-subtle">{row.hint}</span>
            </li>
          ))}
        </ul>
        {note && <p role="status" className="border-t border-line px-4 py-2 text-xs text-fg-muted">{note}</p>}
      </div>
    </div>
  )
}
