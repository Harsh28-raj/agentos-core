import { useQuery } from '@tanstack/react-query'

import { requireClient } from '../../lib/api/requireClient'
import { useApi } from '../../lib/api/useApi'

/** Intervals are written about once a minute (SPEC-P6.4): refreshing faster would show nothing new. */
const REFRESH_MS = 60_000

export const appUsageKeys = { summary: (period: 'day' | 'week') => ['app-usage', period] as const }

export function useAppUsage(period: 'day' | 'week') {
  const { client } = useApi()
  return useQuery({
    queryKey: appUsageKeys.summary(period),
    queryFn: () => requireClient(client).system.appUsage(period),
    enabled: Boolean(client),
    refetchInterval: REFRESH_MS,
    staleTime: REFRESH_MS,
  })
}
