/* Compact concept navigation with secondary destinations grouped under More (SPEC-P1.10c). */
import { Ellipsis } from 'lucide-react'
import { motion } from 'motion/react'
import { useState } from 'react'
import { BRAND } from 'shared/brand'

import type { Panel } from './panels'

const SECONDARY = new Set(['watches', 'usage', 'app-usage', 'extensions'])

interface SidebarProps {
  readonly panels: readonly Panel[]
  readonly activeId?: string
  readonly onOpen: (id: string) => void
}

export function DesktopSidebar({ panels, activeId, onOpen }: SidebarProps) {
  const [expanded, setExpanded] = useState<boolean | null>(null)
  const primary = panels.filter(({ id }) => !SECONDARY.has(id))
  const secondary = panels.filter(({ id }) => SECONDARY.has(id))
  const showingMore = expanded ?? secondary.some(({ id }) => id === activeId)

  return (
    <nav aria-label="Main" className="desktop-sidebar flex shrink-0 flex-col overflow-y-auto">
      <div className="desktop-brand">
        <span aria-hidden="true" className="desktop-brand-mark" />
        <span className="font-display font-semibold tracking-wide">{BRAND.name}</span>
      </div>
      <div className="desktop-nav-links">
        {primary.map((panel) => <SidebarItem key={panel.id} panel={panel} activeId={activeId} onOpen={onOpen} />)}
      </div>
      {!!secondary.length && (
        <div className="desktop-sidebar-more">
          <button className="desktop-nav-item" type="button" aria-controls="desktop-more-panels" aria-expanded={showingMore}
            onClick={() => setExpanded(!showingMore)}>
            <Ellipsis aria-hidden size={18} />
            <span>More</span>
          </button>
          <div className="desktop-nav-links" id="desktop-more-panels" hidden={!showingMore}>
            {secondary.map((panel) => <SidebarItem key={panel.id} panel={panel} activeId={activeId} onOpen={onOpen} />)}
          </div>
        </div>
      )}
    </nav>
  )
}

interface ItemProps {
  readonly panel: Panel
  readonly activeId?: string
  readonly onOpen: (id: string) => void
}

function SidebarItem({ panel: { id, title, icon: Icon }, activeId, onOpen }: ItemProps) {
  const current = id === activeId
  return (
    <button type="button" onClick={() => onOpen(id)} title={title} className="desktop-nav-item" aria-current={current ? 'page' : undefined}>
      {current && <motion.span layoutId="nav-active" aria-hidden="true" className="nav-glow absolute inset-0 rounded-lg" />}
      <Icon aria-hidden size={17} className="relative" />
      <span className="relative">{title}</span>
    </button>
  )
}
