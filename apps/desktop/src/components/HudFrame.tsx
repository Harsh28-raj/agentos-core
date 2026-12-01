import type { ReactNode } from 'react'

import { cx } from './ui'

const CORNERS = [
  'left-0 top-0 border-l border-t',
  'right-0 top-0 border-r border-t',
  'left-0 bottom-0 border-l border-b',
  'right-0 bottom-0 border-r border-b',
]

/** HUD accent: four 1 px corner brackets around the content (decorative, hidden from assistive tech). */
export function HudFrame({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <div className={cx('relative p-4', className)}>
      {CORNERS.map((corner) => (
        <span key={corner} aria-hidden="true" className={cx('absolute h-4 w-4 border-accent/60', corner)} />
      ))}
      {children}
    </div>
  )
}
