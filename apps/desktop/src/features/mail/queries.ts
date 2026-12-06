import { useQuery } from '@tanstack/react-query'

import { requireClient } from '../../lib/api/requireClient'
import { useApi } from '../../lib/api/useApi'

/** The digest changes slowly; the OTP card polls fast while the panel is open (SPEC-P5.2a). */
const DIGEST_REFRESH_MS = 5 * 60_000
export const CODES_POLL_MS = 15_000

export const mailKeys = {
  digest: (hours: number) => ['mail', 'digest', hours] as const,
  triage: (hours: number) => ['mail', 'triage', hours] as const,
  codes: () => ['mail', 'codes'] as const,
}

export function useMailDigest(hours = 24) {
  const { client } = useApi()
  return useQuery({
    queryKey: mailKeys.digest(hours),
    queryFn: () => requireClient(client).mail.digest(hours),
    enabled: Boolean(client),
    refetchInterval: DIGEST_REFRESH_MS,
    staleTime: DIGEST_REFRESH_MS,
  })
}

/** The model's Important / FYI and summary (SPEC-P5.2b): slower (one model call, cached 15 min in the core). */
export function useMailTriage(hours = 24) {
  const { client } = useApi()
  return useQuery({
    queryKey: mailKeys.triage(hours),
    queryFn: () => requireClient(client).mail.triage(hours),
    enabled: Boolean(client),
    refetchInterval: DIGEST_REFRESH_MS,
    staleTime: DIGEST_REFRESH_MS,
  })
}

/** Login codes: polled only while mounted, and dropped from the cache as soon as the panel closes (gcTime 0). */
export function useMailCodes() {
  const { client } = useApi()
  return useQuery({
    queryKey: mailKeys.codes(),
    queryFn: () => requireClient(client).mail.codes(),
    enabled: Boolean(client),
    refetchInterval: CODES_POLL_MS,
    staleTime: 0,
    gcTime: 0,
  })
}
