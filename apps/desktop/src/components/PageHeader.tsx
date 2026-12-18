/* One hero header for every destination page (SPEC-P1.10d): icon, title, a one-line description, actions on the
   right and, below, a band of live StatTiles drawn from the data the page already loads. */
import type { LucideIcon } from 'lucide-react'
import { motion } from 'motion/react'
import type { ReactNode } from 'react'

import { CARD_VARIANTS } from './cardMotion'

interface PageHeaderProps {
  readonly icon: LucideIcon
  readonly title: string
  readonly description: string
  /** Buttons or tabs; they wrap below the title when the window is narrow. */
  readonly children?: ReactNode
  /** StatTiles for the page's live figures. */
  readonly stats?: ReactNode
}

export function PageHeader({ icon: Icon, title, description, children, stats }: PageHeaderProps) {
  return (
    <motion.header variants={CARD_VARIANTS} className="workspace-header">
      <span className="workspace-header-sweep" aria-hidden="true" />
      <Icon aria-hidden className="workspace-header-icon size-7" />
      <div className="workspace-header-text">
        <h1 className="font-display text-2xl font-semibold">{title}</h1>
        <p className="text-sm">{description}</p>
      </div>
      {children && <div className="workspace-header-actions">{children}</div>}
      {stats && <div className="workspace-hero-stats">{stats}</div>}
    </motion.header>
  )
}
