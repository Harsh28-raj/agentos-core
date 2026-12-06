import { Link } from 'react-router-dom'
import { BRAND } from 'shared/brand'

/** Product mark: a terminal prompt in an accent tile. */
export function Logo({ to = '/', className = '' }: { to?: string; className?: string }) {
  return (
    <Link to={to} className={`inline-flex items-center gap-2.5 rounded-lg ${className}`} aria-label={`${BRAND.name} home`}>
      <span className="grid h-8 w-8 place-items-center rounded-lg bg-accent text-accent-fg shadow-sm" aria-hidden="true">
        <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round">
          <path d="m5 7 5 5-5 5" />
          <path d="M13 17h6" />
        </svg>
      </span>
      <span className="font-display text-lg font-bold tracking-tight text-fg">{BRAND.name}</span>
    </Link>
  )
}
