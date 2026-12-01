import { useQuery } from '@tanstack/react-query'
import { BRAND } from 'shared/brand'

import { getAppInfo } from '../../lib/tauri'
import { BackendStatusCard } from '../backend/BackendStatusCard'
import { useBackendStatus } from '../backend/useBackendStatus'

export function HomePanel() {
  const { data: info } = useQuery({ queryKey: ['app-info'], queryFn: getAppInfo, staleTime: Infinity })
  const backend = useBackendStatus()

  return (
    <section className="mx-auto flex max-w-2xl flex-col gap-3 p-8">
      <h1 className="font-display text-2xl font-semibold">{BRAND.name}</h1>
      <p className="text-fg-muted">Your desktop assistant: {BRAND.tagline}.</p>
      <BackendStatusCard status={backend} />
      <p className="font-mono text-xs text-fg-subtle" data-testid="app-info">
        {info ? `v${info.version} · ${info.os}` : 'Running outside the desktop shell'}
      </p>
    </section>
  )
}
