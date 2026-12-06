import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { requireClient } from '../../lib/api/requireClient'
import { useApi } from '../../lib/api/useApi'

/** New notifications come from 5-minute jobs; a minute's delay is fine and cheap. */
const POLL_MS = 60_000

export const notificationKeys = { unread: () => ['notifications', 'unread'] as const }

export function useUnreadNotifications() {
  const { client } = useApi()
  return useQuery({
    queryKey: notificationKeys.unread(),
    queryFn: () => requireClient(client).notifications.unread(),
    enabled: Boolean(client),
    refetchInterval: POLL_MS,
  })
}

export function useMarkRead() {
  const { client } = useApi()
  const queries = useQueryClient()
  return useMutation({
    mutationFn: (id: number) => requireClient(client).notifications.markRead(id),
    onSettled: () => queries.invalidateQueries({ queryKey: notificationKeys.unread() }),
  })
}
