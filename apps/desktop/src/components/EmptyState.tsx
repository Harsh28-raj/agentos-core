/* "Nothing here yet" for destination pages (SPEC-P1.10d): a small lit illustration around the page's icon, one
   line on why it is empty and the buttons that fill it. */
import type { LucideIcon } from 'lucide-react'
import type { ReactNode } from 'react'

interface EmptyStateProps {
  readonly icon: LucideIcon
  readonly title: string
  readonly children?: ReactNode
  /** Next-step buttons. */
  readonly actions?: ReactNode
}

export function EmptyState({ icon: Icon, title, children, actions }: EmptyStateProps) {
  return (
    <div className="empty-state">
      <div className="empty-state-art" aria-hidden="true">
        <svg viewBox="0 0 120 120" focusable="false">
          <circle className="empty-state-orbit" cx="60" cy="60" r="52" />
          <circle cx="60" cy="60" r="38" />
          <g className="empty-state-satellite"><circle cx="60" cy="8" r="3.5" /></g>
        </svg>
        <span className="empty-state-core"><Icon /></span>
      </div>
      <p className="empty-state-title">{title}</p>
      {children && <div className="empty-state-text">{children}</div>}
      {actions && <div className="empty-state-actions">{actions}</div>}
    </div>
  )
}
