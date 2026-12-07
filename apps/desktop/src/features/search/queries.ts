import { keepPreviousData, useMutation, useQuery } from '@tanstack/react-query'

import { requireClient } from '../../lib/api/requireClient'
import { useApi } from '../../lib/api/useApi'
import type { FileRequest } from './intent'

export type SearchMode = 'files' | 'content'

/** While the first scan runs the counts change quickly; afterwards a slow refresh is enough. */
const STATUS_REFRESH_MS = 15_000

export const searchKeys = {
  results: (mode: SearchMode, text: string, options: object = {}) => ['search', mode, text, options] as const,
  intent: (text: string, model: boolean) => ['search', 'understand', text, model] as const,
  status: ['search', 'status'] as const,
}

/** File-name results for a request (`null`: wait); the previous list stays visible while the next one loads. */
export function useFileResults(request: FileRequest | null) {
  const { client } = useApi()
  const text = request?.text.trim() ?? ''
  const options = request?.options ?? {}
  return useQuery({
    queryKey: searchKeys.results('files', text, options),
    queryFn: () => requireClient(client).search.files(text, options),
    enabled: Boolean(client) && request !== null && (text.length > 0 || Object.keys(options).length > 0),
    placeholderData: keepPreviousData,
    staleTime: 5_000,
  })
}

/** What the settled text means (SPEC-P4.4): rules on every settle, the model only when `model` (Enter). Off when
 * `enabled` is false ("Search the exact text"). The last answer stays visible while the next one loads. */
export function useSearchIntent(text: string, model: boolean, enabled: boolean) {
  const { client } = useApi()
  return useQuery({
    queryKey: searchKeys.intent(text, model),
    queryFn: () => requireClient(client).search.understand(text, model),
    enabled: Boolean(client) && enabled && text.length > 0,
    placeholderData: keepPreviousData,
    staleTime: 60_000,
    retry: false,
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
