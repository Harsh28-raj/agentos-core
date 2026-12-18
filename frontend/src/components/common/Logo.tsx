import { Link } from 'react-router-dom'
import { BRAND } from 'shared/brand'

/** Product mark (the favicon, a copy of the icon in assets/brand) with the name. */
export function Logo({ to = '/', className = '' }: { to?: string; className?: string }) {
  return (
    <Link to={to} className={`inline-flex items-center gap-2.5 rounded-lg ${className}`} aria-label={`${BRAND.name} home`}>
      <img src="/favicon.svg" alt="" width="32" height="32" className="shadow-sm" />
      <span className="font-display text-lg font-bold tracking-tight text-fg">{BRAND.name}</span>
    </Link>
  )
}
