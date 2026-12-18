import { useQuery } from '@tanstack/react-query'
import { BRAND } from 'shared/brand'

import { HudFrame } from '../../components/HudFrame'
import { useApi } from '../../lib/api/useApi'
import { getAppInfo } from '../../lib/tauri'
import { BackendStatusCard } from '../backend/BackendStatusCard'
import { AiCore } from '../core/AiCore'
import { type CoreState, coreLook } from '../core/look'
import { HomeWidgets } from './HomeWidgets'

/** Home: the AI core at the centre, its state as a HUD line, details only when something needs attention. */
export function HomePanel() {
  const { data: info } = useQuery({ queryKey: ['app-info'], queryFn: getAppInfo, staleTime: Infinity })
  const { status } = useApi()
  const state: CoreState = status?.state ?? 'offline'
  const endpoint = status?.state === 'ready' && status.baseUrl ? status.baseUrl.replace(/^https?:\/\//, '') : null

  return (
    <section className="home-stage flex min-h-full flex-col items-center justify-center gap-6 p-8">
      <div className="home-heading"><span className="hud-label text-accent-text">Your personal AI workspace</span><h1 className="font-display text-3xl font-semibold">Welcome to {BRAND.name}</h1></div>
      <HudFrame>
        <AiCore state={state} />
      </HudFrame>

      <p className="hud-label text-accent-text" data-testid="core-state">
        {coreLook(state).label}
        {endpoint && <span className="text-fg-subtle"> · {endpoint}</span>}
      </p>

      <div className="flex flex-col items-center gap-1 text-center">
        <h1 className="font-display text-3xl font-semibold tracking-tight">{BRAND.name}</h1>
        <p className="text-fg-muted">Your desktop assistant: {BRAND.tagline}.</p>
      </div>

      {status && status.state !== 'ready' && (
        <div className="w-full max-w-md">
          <BackendStatusCard status={status} />
        </div>
      )}

      <HomeWidgets />

      <p className="hud-label text-fg-subtle" data-testid="app-info">
        {info ? `v${info.version} · ${info.os}` : 'Running outside the desktop shell'}
      </p>
    </section>
  )
}
