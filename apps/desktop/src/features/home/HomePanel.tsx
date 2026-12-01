import { useQuery } from '@tanstack/react-query'
import { BRAND } from 'shared/brand'

import { getAppInfo } from '../../lib/tauri'

export function HomePanel() {
  const { data: info } = useQuery({ queryKey: ['app-info'], queryFn: getAppInfo, staleTime: Infinity })

  return (
    <section className="mx-auto flex max-w-2xl flex-col gap-3 p-8">
      <h1 className="font-display text-2xl font-semibold">{BRAND.name}</h1>
      <p className="text-fg-muted">Your desktop assistant: {BRAND.tagline}.</p>
      <p className="font-mono text-xs text-fg-subtle" data-testid="app-info">
        {info ? `v${info.version} · ${info.os}` : 'Running outside the desktop shell'}
      </p>
    </section>
  )
}
