import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { ApiClient } from 'api-client'

import { requireClient } from '../../lib/api/requireClient'
import { useApi } from '../../lib/api/useApi'

/** The poll job runs every 5 min; re-reading every minute shows a reply soon after it is found. */
const WATCHES_REFRESH_MS = 60_000
/** Suggestions read sent mail: only on open and every 10 min. */
const SUGGESTIONS_REFRESH_MS = 10 * 60_000

export const watchKeys = {
  all: ['watches'] as const,
  list: () => ['watches', 'list'] as const,
  suggestions: () => ['watches', 'suggestions'] as const,
}

export function useWatches() {
  const { client } = useApi()
  return useQuery({
    queryKey: watchKeys.list(),
    queryFn: () => requireClient(client).watches.list(),
    enabled: Boolean(client),
    refetchInterval: WATCHES_REFRESH_MS,
  })
}

export function useWatchSuggestions() {
  const { client } = useApi()
  return useQuery({
    queryKey: watchKeys.suggestions(),
    queryFn: () => requireClient(client).watches.suggestions(),
    enabled: Boolean(client),
    staleTime: SUGGESTIONS_REFRESH_MS,
    refetchInterval: SUGGESTIONS_REFRESH_MS,
  })
}

function useWatchMutation<A>(run: (client: ApiClient, arg: A) => Promise<unknown>) {
  const { client } = useApi()
  const queries = useQueryClient()
  return useMutation({
    mutationFn: (arg: A) => run(requireClient(client), arg),
    onSettled: () => queries.invalidateQueries({ queryKey: watchKeys.all }),
  })
}

export const useStopWatch = () => useWatchMutation<number>((c, id) => c.watches.stop(id))
export const useCreateWatch = () =>
  useWatchMutation<Parameters<ApiClient['watches']['create']>[0]>((c, watch) => c.watches.create(watch))
export const useDismissSuggestion = () => useWatchMutation<string>((c, threadId) => c.watches.dismiss(threadId))
