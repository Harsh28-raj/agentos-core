import type { ReactNode } from 'react'

interface CardProps {
  title: ReactNode
  children: ReactNode
  className?: string
  headerAction?: ReactNode
  /** Extra classes for the body, e.g. "flex flex-col" to pin content to the bottom. */
  bodyClassName?: string
}

export function Card({ title, children, className = '', headerAction, bodyClassName = '' }: CardProps) {
  return (
    <div className={`flex flex-col min-h-0 bg-surface border border-hairline rounded-base overflow-hidden ${className}`}>
      <div className="px-4 py-3 border-b border-hairline flex items-center justify-between gap-2 shrink-0 bg-surface">
        <h3 className="font-mono text-xs uppercase tracking-wider text-slate">{title}</h3>
        {headerAction && <div>{headerAction}</div>}
      </div>
      <div className={`p-4 flex-1 min-h-0 overflow-auto bg-paper ${bodyClassName}`}>
        {children}
      </div>
    </div>
  )
}
