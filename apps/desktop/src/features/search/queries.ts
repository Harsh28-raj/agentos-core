import { keepPreviousData, useMutation, useQuery } from '@tanstack/react-query'

import { requireClient } from '../../lib/api/requireClient'
import { useApi } from '../../lib/api/useApi'

export type SearchMode = 'files' | 'content'

/** While the first scan runs the counts change quickly; afterwards a slow refresh is enough. */
const STATUS_REFRESH_MS = 15_000

export const searchKeys = {
  results: (mode: SearchMode, text: string) => ['search', mode, text] as const,
  status: ['search', 'status'] as const,
}

/** File-name results for the settled query text; the previous list stays visible while the next one loads. */
export function useFileResults(text: string) {
  const { client } = useApi()
  const query = text.trim()
  return useQuery({
    queryKey: searchKeys.results('files', query),
    queryFn: () => requireClient(client).search.files(query),
    enabled: Boolean(client) && query.length > 0,
    placeholderData: keepPreviousData,
    staleTime: 5_000,
  })
}

/** Document results (words and meaning) for the settled query text. */
export function useContentResults(text: string) {
  const { client } = useApi()
  const query = text.trim()
  return useQuery({
    queryKey: searchKeys.results('content', query),
    queryFn: () => requireClient(client).search.content(query),
    enabled: Boolean(client) && query.length > 0,
    placeholderData: keepPreviousData,
    staleTime: 5_000,
  })
}

export function useSearchStatus() {
  const { client } = useApi()
  return useQuery({
    queryKey: searchKeys.status,
    queryFn: () => requireClient(client).search.status(),
    enabled: Boolean(client),
    refetchInterval: STATUS_REFRESH_MS,
  })
}

/** Open a result with its default app, or show it in its folder. */
export function useOpenResult() {
  const { client } = useApi()
  return useMutation({
    mutationFn: ({ path, action }: { path: string; action: 'open' | 'reveal' }) =>
      requireClient(client).search.open(path, action),
  })
}
