/* Configurable Home shortcuts; preferences are local UI conveniences. */
import { ArrowUpRight, CalendarDays, HeartPulse, MessageSquare, Sparkles } from 'lucide-react'
import { useState } from 'react'

import { useNavigate } from '../../lib/navigation/useNavigate'

const widgets = [
  { id: 'brief', title: "Today's Brief", detail: 'Your day at a glance', Icon: Sparkles },
  { id: 'chat', title: 'Assistant', detail: 'Start a conversation', Icon: MessageSquare },
  { id: 'calendar', title: 'Calendar', detail: 'See your schedule', Icon: CalendarDays },
  { id: 'health', title: 'System Health', detail: 'Check your computer', Icon: HeartPulse },
] as const
const KEY = 'agentos.home.widgets'
type Preference = { id: string; visible: boolean }

function load(): Preference[] {
  try {
    const saved: unknown = JSON.parse(localStorage.getItem(KEY) ?? 'null')
    if (Array.isArray(saved)) {
      const valid = saved.filter((item): item is Preference => typeof item?.id === 'string' && typeof item?.visible === 'boolean' && widgets.some((w) => w.id === item.id))
      const unique = valid.filter((item, index) => valid.findIndex((other) => other.id === item.id) === index)
      return [...unique, ...widgets.filter((w) => !unique.some((item) => item.id === w.id)).map((w) => ({ id: w.id, visible: true }))]
    }
  } catch { /* Invalid or inaccessible preferences fall back to defaults. */ }
  return widgets.map((w) => ({ id: w.id, visible: true }))
}

export function HomeWidgets() {
  const navigate = useNavigate()
  const [preferences, setPreferences] = useState(load)
  const [editing, setEditing] = useState(false)
  function save(next: Preference[]) {
    setPreferences(next)
    try { localStorage.setItem(KEY, JSON.stringify(next)) } catch { /* The controls remain usable for this session. */ }
  }
  function move(index: number, direction: number) {
    const target = index + direction
    if (target < 0 || target >= preferences.length) return
    const next = [...preferences]
    const current = next[index]!
    next[index] = next[target]!
    next[target] = current
    save(next)
  }
  return <div className="w-full max-w-[980px]">
    <div className="mb-3 flex items-center justify-between"><h2 className="font-display text-lg font-semibold">Your workspace</h2><button type="button" className="cursor-pointer text-sm text-accent-text" onClick={() => setEditing(!editing)}>{editing ? 'Done' : 'Customize widgets'}</button></div>
    {editing && <div className="glass-panel mb-4 rounded-lg p-4" aria-label="Customize widgets">
      {preferences.map((item, index) => {
        const widget = widgets.find((w) => w.id === item.id)!
        return <div key={item.id} className="flex items-center gap-3 py-2"><label className="flex flex-1 items-center gap-2"><input type="checkbox" checked={item.visible} onChange={(event) => save(preferences.map((p) => p.id === item.id ? { ...p, visible: event.target.checked } : p))} />{widget.title}</label><button type="button" disabled={index === 0} onClick={() => move(index, -1)} aria-label={`Move ${widget.title} up`}>↑</button><button type="button" disabled={index === preferences.length - 1} onClick={() => move(index, 1)} aria-label={`Move ${widget.title} down`}>↓</button></div>
      })}
    </div>}
    <div className="home-shortcuts" aria-label="Quick navigation">{preferences.filter((p) => p.visible).map((item) => {
      const widget = widgets.find((w) => w.id === item.id)!
      return <button key={item.id} type="button" className="glass-panel home-shortcut" onClick={() => navigate(item.id)}><widget.Icon aria-hidden size={21} className="text-accent-text" /><span><strong>{widget.title}</strong><small>{widget.detail}</small></span><ArrowUpRight aria-hidden size={16} className="shortcut-arrow" /></button>
    })}</div>
  </div>
}

