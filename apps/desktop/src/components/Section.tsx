import type { ReactNode } from 'react'

import { GlassCard } from './GlassCard'

interface Props {
  title: string
  description?: string
  children: ReactNode
}

/** A titled glass card used by settings-like screens. */
export function Section({ title, description, children }: Props) {
  return (
    <GlassCard aria-label={title} className="flex min-w-0 flex-col gap-3 rounded-lg p-4">
      <header>
        <h2 className="font-display text-base font-semibold text-fg">{title}</h2>
        {description && <p className="text-sm text-fg-muted">{description}</p>}
      </header>
      {children}
    </GlassCard>
  )
}
