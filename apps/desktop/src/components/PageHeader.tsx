/* One header for every destination page (SPEC-P1.10d): icon, title, a one-line description, actions on the right. */
import type { LucideIcon } from 'lucide-react'
import type { ReactNode } from 'react'

interface PageHeaderProps {
  readonly icon: LucideIcon
  readonly title: string
  readonly description: string
  /** Buttons or tabs; they wrap below the title when the window is narrow. */
  readonly children?: ReactNode
}

export function PageHeader({ icon: Icon, title, description, children }: PageHeaderProps) {
  return (
    <header className="workspace-header">
      <Icon aria-hidden className="size-7 shrink-0" />
      <div className="workspace-header-text">
        <h1 className="font-display text-2xl font-semibold">{title}</h1>
        <p className="text-sm">{description}</p>
      </div>
      {children && <div className="workspace-header-actions">{children}</div>}
    </header>
  )
}
