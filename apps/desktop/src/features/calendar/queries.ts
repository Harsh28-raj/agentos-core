import { useQuery } from '@tanstack/react-query'

import { requireClient } from '../../lib/api/requireClient'
import { useApi } from '../../lib/api/useApi'

export type AgendaDay = 'today' | 'tomorrow'

/** Free slots for "today" start at now, so refresh every few minutes. */
const REFRESH_MS = 5 * 60_000

export const calendarKeys = { agenda: (day: AgendaDay) => ['calendar', 'agenda', day] as const }

export function useAgenda(day: AgendaDay) {
  const { client } = useApi()
  return useQuery({
    queryKey: calendarKeys.agenda(day),
    queryFn: () => requireClient(client).calendar.agenda(day),
    enabled: Boolean(client),
    refetchInterval: REFRESH_MS,
    staleTime: REFRESH_MS,
  })
}
