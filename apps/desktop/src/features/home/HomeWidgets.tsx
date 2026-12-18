/* Home dashboard cards and their local layout preferences (SPEC-P1.10c). */
import { ArrowDown, ArrowUp, CalendarDays, ChevronRight, HeartPulse, Layers3, Settings2, Sparkles } from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import { type ReactNode, useState } from 'react'
import { BRAND } from 'shared/brand'

import { useNavigate } from '../../lib/navigation/useNavigate'
import { AssistantBadge, AssistantWidget, DashboardTools } from './HomeDashboard'
import { BriefBadge, CalendarBadge, CalendarSummary, HealthBadge, SystemHealthSummary, TodayBriefSummary } from './HomeSummaries'

const WIDGETS = {
  chat: { title: 'Assistant', Icon: Sparkles, Badge: AssistantBadge, Content: AssistantWidget },
  brief: { title: "Today's Brief", Icon: Layers3, Badge: BriefBadge, Content: TodayBriefSummary },
  calendar: { title: 'Calendar', Icon: CalendarDays, Badge: CalendarBadge, Content: CalendarSummary },
  health: { title: 'System Health', Icon: HeartPulse, Badge: HealthBadge, Content: SystemHealthSummary },
} as const

type WidgetId = keyof typeof WIDGETS
type Preference = { readonly id: WidgetId; readonly visible: boolean }
const STORAGE_KEY = 'agentos.home.widgets'
const DEFAULT_LAYOUT: readonly Preference[] = (Object.keys(WIDGETS) as WidgetId[])
  .map((id) => ({ id, visible: true }))

function isPreference(item: unknown): item is Preference {
  if (!item || typeof item !== 'object' || !('id' in item) || !('visible' in item)) return false
  return typeof item.id === 'string' && Object.hasOwn(WIDGETS, item.id) && typeof item.visible === 'boolean'
}

function loadLayout(): readonly Preference[] {
  try {
    const stored: unknown = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? 'null')
    if (!Array.isArray(stored)) return DEFAULT_LAYOUT
    const preferences = new Map<WidgetId, Preference>()
    for (const item of stored) {
      if (isPreference(item) && !preferences.has(item.id)) preferences.set(item.id, item)
    }
    return [...preferences.values(), ...DEFAULT_LAYOUT.filter(({ id }) => !preferences.has(id))]
  } catch {
    return DEFAULT_LAYOUT
  }
}

interface HomeWidgetsProps {
  readonly hero?: ReactNode
  /** Small text at the top left, next to the product name. */
  readonly caption?: ReactNode
  /** Shown above the cards when something needs attention. */
  readonly notice?: ReactNode
}

export function HomeWidgets({ hero, caption, notice }: HomeWidgetsProps) {
  const [preferences, setPreferences] = useState(loadLayout)
  const [editing, setEditing] = useState(false)

  function save(next: readonly Preference[]) {
    setPreferences(next)
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(next))
    } catch {
      // Storage can be unavailable. Keep the new layout for the current session.
    }
  }

  return (
    <>
      <div className="command-heading">
        <p className="command-caption"><i aria-hidden="true" />{BRAND.name} {caption}</p>
        <button aria-expanded={editing} className="command-customize-toggle" type="button" onClick={() => setEditing(!editing)}>
          <Settings2 aria-hidden />
          {editing ? 'Done' : 'Customize widgets'}
        </button>
      </div>
      <AnimatePresence initial={false}>
        {editing && <WidgetEditor preferences={preferences} onChange={save} />}
      </AnimatePresence>
      {notice}
      <section className="command-grid" aria-label="Dashboard widgets">
        {hero}
        {preferences.filter(({ visible }) => visible).map(({ id }) => <WidgetCard key={id} id={id} />)}
      </section>
      <DashboardTools />
    </>
  )
}

function WidgetCard({ id }: { readonly id: WidgetId }) {
  const { title, Icon, Badge, Content } = WIDGETS[id]
  const navigate = useNavigate()

  return (
    <motion.article layout="position" className="command-widget glass-panel" data-widget={id} aria-labelledby={`home-widget-${id}`}>
      <header className="command-widget-heading">
        <Icon aria-hidden className="command-widget-icon" />
        <h2 id={`home-widget-${id}`}>{title}</h2>
        <Badge />
        <button type="button" aria-label={`Open ${title}`} onClick={() => navigate(id)}>
          <ChevronRight aria-hidden />
        </button>
      </header>
      <div className="command-widget-content"><Content /></div>
    </motion.article>
  )
}

interface EditorProps {
  readonly preferences: readonly Preference[]
  readonly onChange: (preferences: readonly Preference[]) => void
}

function WidgetEditor({ preferences, onChange }: EditorProps) {
  function move(index: number, direction: -1 | 1) {
    const target = index + direction
    const moving = preferences[index]
    const adjacent = preferences[target]
    if (!moving || !adjacent) return
    const next = [...preferences]
    next[index] = adjacent
    next[target] = moving
    onChange(next)
  }

  return (
    <motion.fieldset
      className="command-customize glass-panel"
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
    >
      <legend className="sr-only">Customize widgets</legend>
      {preferences.map(({ id, visible }, index) => {
        const { title } = WIDGETS[id]
        return (
          <div className="command-widget-control" key={id}>
            <label>
              <input
                type="checkbox"
                checked={visible}
                onChange={(event) => onChange(preferences.map((item) => item.id === id ? { id, visible: event.target.checked } : item))}
              />
              {title}
            </label>
            <button type="button" aria-label={`Move ${title} up`} disabled={index === 0} onClick={() => move(index, -1)}>
              <ArrowUp aria-hidden size={15} />
            </button>
            <button type="button" aria-label={`Move ${title} down`} disabled={index === preferences.length - 1} onClick={() => move(index, 1)}>
              <ArrowDown aria-hidden size={15} />
            </button>
          </div>
        )
      })}
      <button className="command-reset-layout" type="button" onClick={() => onChange(DEFAULT_LAYOUT)}>Reset layout</button>
    </motion.fieldset>
  )
}
