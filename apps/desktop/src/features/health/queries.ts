import { useQuery } from '@tanstack/react-query'

import { requireClient } from '../../lib/api/requireClient'
import { useApi } from '../../lib/api/useApi'

/** System samples arrive every 30 s (SPEC-P1.8): refresh the view at the same pace while it is open. */
const REFRESH_MS = 30_000

export const healthKeys = { report: ['health', 'report'] as const }

/** The laptop health report; disabled until the backend is ready. */
export function useHealthReport() {
  const { client } = useApi()
  return useQuery({
    queryKey: healthKeys.report,
    queryFn: () => requireClient(client).system.healthReport(),
    enabled: Boolean(client),
    refetchInterval: REFRESH_MS,
    staleTime: REFRESH_MS,
  })
}
