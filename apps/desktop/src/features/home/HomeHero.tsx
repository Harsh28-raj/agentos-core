/* Welcome text, quick actions and the AI core at the top of Home (SPEC-P1.10c). */
import { CalendarDays, Layers3, Sparkles, Zap } from 'lucide-react'
import { BRAND } from 'shared/brand'

import { setChatDraft } from '../../lib/chatDraft'
import { useNavigate } from '../../lib/navigation/useNavigate'
import { AiCore } from '../core/AiCore'
import { CoreOrbits } from '../core/CoreOrbits'
import { type CoreState, coreLook } from '../core/look'

const ACTIONS = [
  { title: 'Plan', icon: CalendarDays, panel: 'chat', draft: 'Help me plan my day.' },
  { title: 'Create', icon: Sparkles, panel: 'chat', draft: 'Help me draft a message.' },
  { title: 'Organize', icon: Layers3, panel: 'search' },
  { title: 'Automate', icon: Zap, panel: 'watches' },
] as const

/** Render size of the core in px; dashboard.css scales it with the window (keep both in step). */
const CORE_SIZE = 340

export function HomeHero({ state }: { readonly state: CoreState }) {
  const navigate = useNavigate()
  return (
    <div className="command-hero">
      <div className="command-hero-copy">
        <h1>Welcome to <span className="command-brand-text">{BRAND.name}</span></h1>
        <p>Your personal AI assistant</p>
        <div className="command-hero-actions">
          {ACTIONS.map(({ title, icon: Icon, ...action }) => (
            <button key={title} type="button" onClick={() => {
              if ('draft' in action) setChatDraft(action.draft)
              navigate(action.panel)
            }}>
              <Icon aria-hidden />{title}
            </button>
          ))}
        </div>
        <div className="command-core-status" data-testid="core-state" data-core-state={state}>
          <span aria-hidden="true" />{coreLook(state).label}
        </div>
      </div>
      {/* The core keeps its colours in every state: the status line above and the status card report problems. */}
      <div className="command-core" aria-hidden="true">
        <div className="command-core-scale" style={{ width: CORE_SIZE, height: CORE_SIZE }}>
          <CoreOrbits side="behind" />
          <AiCore state="ready" size={CORE_SIZE} />
          <span className="desktop-brand-mark command-core-mark" />
          <CoreOrbits side="front" />
        </div>
      </div>
    </div>
  )
}
