import { useState } from 'react'
import { BRAND } from 'shared/brand'

import { useSystemTheme } from '../theme/useSystemTheme'
import { type Panel, PANELS } from './panels'

interface AppProps {
  panels?: readonly Panel[]
}

export function App({ panels = PANELS }: AppProps) {
  useSystemTheme()
  const [activeId, setActiveId] = useState(panels[0]?.id)
  const active = panels.find((panel) => panel.id === activeId) ?? panels[0]

  return (
    <div className="flex h-full bg-canvas text-fg">
      <nav aria-label="Main" className="flex w-52 shrink-0 flex-col gap-1 border-r border-line bg-surface p-3">
        <span className="px-2 pb-3 font-display text-sm font-semibold tracking-wide">{BRAND.name}</span>
        {panels.map(({ id, title, icon: Icon }) => (
          <button
            key={id}
            type="button"
            onClick={() => setActiveId(id)}
            aria-current={id === active?.id ? 'page' : undefined}
            className="flex cursor-pointer items-center gap-2 rounded-md px-2 py-1.5 text-left text-sm text-fg-muted hover:bg-subtle aria-[current=page]:bg-subtle aria-[current=page]:text-fg"
          >
            <Icon aria-hidden size={16} />
            {title}
          </button>
        ))}
      </nav>
      <main className="min-w-0 flex-1 overflow-y-auto">{active && <active.Component />}</main>
    </div>
  )
}
