import type { ReactNode } from 'react'

interface CardProps {
  title: ReactNode
  children: ReactNode
  icon?: ReactNode
  className?: string
  headerAction?: ReactNode
  /** Extra classes for the body, e.g. "flex flex-col" to pin content to the bottom. */
  bodyClassName?: string
}

export function Card({ title, children, icon, className = '', headerAction, bodyClassName = '' }: CardProps) {
  return (
    <section className={`flex flex-1 flex-col min-h-0 rounded-xl border border-line bg-surface shadow-sm overflow-hidden ${className}`}>
      <header className="flex items-center justify-between gap-2 shrink-0 px-4 py-3 border-b border-line">
        <h2 className="flex items-center gap-2 font-display text-sm font-bold text-fg">
          {icon && <span className="text-fg-subtle" aria-hidden="true">{icon}</span>}
          {title}
        </h2>
        {headerAction && <div className="flex items-center gap-1">{headerAction}</div>}
      </header>
      <div className={`flex-1 min-h-0 overflow-auto p-4 ${bodyClassName}`}>{children}</div>
    </section>
  )
}
