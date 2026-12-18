/* One live figure in a page's hero band (SPEC-P1.10d): label, value, a short hint and an optional visual such as a
   ProgressRing. The tone tints the value; the hint says the same thing in words. */
import { motion } from 'motion/react'
import type { ReactNode } from 'react'

import { CARD_VARIANTS } from './cardMotion'

export type StatTone = 'good' | 'warning' | 'danger'

interface StatTileProps {
  readonly label: string
  readonly value: ReactNode
  readonly hint?: ReactNode
  readonly tone?: StatTone
  /** Drawn beside the value, e.g. a ProgressRing. */
  readonly visual?: ReactNode
  /** The value is a live status that screen readers should hear by the label's name. */
  readonly announce?: boolean
}

/** Values and hints are cut with an ellipsis when narrow; plain text keeps the whole of it as a tooltip. */
const asTitle = (node: ReactNode) => (typeof node === 'string' ? node : undefined)

export function StatTile({ label, value, hint, tone, visual, announce = false }: StatTileProps) {
  const status = announce ? { role: 'status', 'aria-label': label } : {}
  return (
    <motion.div variants={CARD_VARIANTS} className="glass-panel glass-tile stat-tile" data-tone={tone}>
      {visual}
      <div className="stat-tile-text">
        <p className="stat-tile-label">{label}</p>
        <p className="stat-tile-value" title={asTitle(value)} {...status}>{value}</p>
        {hint && <p className="stat-tile-hint" title={asTitle(hint)}>{hint}</p>}
      </div>
    </motion.div>
  )
}
