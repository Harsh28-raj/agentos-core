import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { GoogleStatus } from 'api-client'

import { requireClient } from '../../lib/api/requireClient'
import { useApi } from '../../lib/api/useApi'

export const googleKeys = { status: ['integrations', 'google', 'status'] as const }

/** How often and how long to poll while the user finishes sign-in in the browser (SPEC-P5.1b). */
export const POLL_MS = 2_000
export const WAIT_LIMIT_MS = 10 * 60_000

/** Google connection status; polls every `pollMs` while `waiting` until connected. */
export function useGoogleStatus(waiting: boolean, pollMs = POLL_MS) {
  const { client } = useApi()
  return useQuery({
    queryKey: googleKeys.status,
    queryFn: () => requireClient(client).integrations.googleStatus(),
    enabled: Boolean(client),
    refetchInterval: (query) => (waiting && !query.state.data?.connected ? pollMs : false),
  })
}

/** Opens Google's consent page in the default browser (the backend opens it). */
export function useGoogleConnect() {
  const { client } = useApi()
  return useMutation({ mutationFn: () => requireClient(client).integrations.googleDesktopStart() })
}

/** Removes the Google tokens from the keychain. */
export function useGoogleDisconnect() {
  const { client } = useApi()
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => requireClient(client).integrations.googleDisconnect(),
    onSuccess: () =>
      queryClient.setQueryData<GoogleStatus>(googleKeys.status, (s) => (s ? { ...s, connected: false } : s)),
  })
}
