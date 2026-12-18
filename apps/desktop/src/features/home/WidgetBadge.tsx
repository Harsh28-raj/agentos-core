import type { ReactNode } from 'react'

interface Props {
  /** Adds a coloured light; the text always says the same thing. */
  readonly tone?: 'good' | 'warning'
  readonly children: ReactNode
}

/** Small status pill in a Home card header. */
export function WidgetBadge({ tone, children }: Props) {
  return <span className="command-badge" data-tone={tone}>{children}</span>
}
