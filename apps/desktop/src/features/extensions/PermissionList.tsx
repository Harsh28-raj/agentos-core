import type { PermissionView } from 'api-client'

import { cx, ui } from '../../components/ui'

interface Props {
  label: string
  permissions: PermissionView[]
}

/** Permissions in plain language, high-risk ones marked (SPEC-P3.1); used on installed cards and the install prompt. */
export function PermissionList({ label, permissions }: Props) {
  if (permissions.length === 0) return <p className={ui.hint}>Needs no special permissions.</p>
  return (
    <ul className="flex flex-col gap-1" aria-label={label}>
      {permissions.map((p) => (
        <li key={p.id} className="text-sm">
          <span className={cx('font-medium', p.risk === 'high' && 'text-danger')}>{p.label}</span>
          {p.risk === 'high' && <span className="sr-only"> (high risk)</span>}
          <span className="text-fg-muted">: {p.description}</span>
        </li>
      ))}
    </ul>
  )
}
