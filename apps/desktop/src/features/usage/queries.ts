import { useQuery } from '@tanstack/react-query'
import type { UsageGroup, UsagePeriod } from 'api-client'

import { requireClient } from '../../lib/api/requireClient'
import { useApi } from '../../lib/api/useApi'

/** The core refreshes usage every 10 min (SPEC-P2.4); re-reading more often than once a minute shows nothing new. */
const STALE_MS = 60_000

export const usageKeys = {
  all: ['usage'] as const,
  summary: (period: UsagePeriod, by: UsageGroup) => [...usageKeys.all, 'summary', period, by] as const,
  waste: (period: UsagePeriod) => [...usageKeys.all, 'waste', period] as const,
}

/** AI spending for the period, grouped by `by`; disabled until the backend is ready. */
export function useUsageSummary(period: UsagePeriod, by: UsageGroup) {
  const { client } = useApi()
  return useQuery({
    queryKey: usageKeys.summary(period, by),
    queryFn: () => requireClient(client).system.usageSummary(period, by),
    enabled: Boolean(client),
    staleTime: STALE_MS,
  })
}

/** Where the period's spend could be saved (waste insights, most expensive first). */
export function useUsageWaste(period: UsagePeriod) {
  const { client } = useApi()
  return useQuery({
    queryKey: usageKeys.waste(period),
    queryFn: () => requireClient(client).system.usageWaste(period),
    enabled: Boolean(client),
    staleTime: STALE_MS,
  })
}
