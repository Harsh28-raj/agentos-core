/* Home brings the core, assistant and dashboard summaries together (SPEC-P1.10c). */
import { useQuery } from '@tanstack/react-query'
import { BRAND } from 'shared/brand'

import { useApi } from '../../lib/api/useApi'
import { getAppInfo } from '../../lib/tauri'
import { BackendStatusCard } from '../backend/BackendStatusCard'
import { DashboardAtmosphere } from './DashboardAtmosphere'
import { HomeHero } from './HomeHero'
import { HomeWidgets } from './HomeWidgets'

export function HomePanel() {
  const { data: info } = useQuery({ queryKey: ['app-info'], queryFn: getAppInfo, staleTime: Infinity })
  const { status } = useApi()
  const needsAttention = status?.state === 'failed' || status?.state === 'stopped'

  return (
    <section className="command-home" aria-label={`${BRAND.name} Home`}>
      <DashboardAtmosphere />
      <HomeWidgets
        hero={<HomeHero state={status?.state ?? 'offline'} />}
        caption={<span data-testid="app-info">{info ? `v${info.version} · ${info.os}` : 'Running outside the desktop shell'}</span>}
        notice={needsAttention && <BackendStatusCard status={status} />}
      />
    </section>
  )
}
