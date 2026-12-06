import { keepPreviousData, useQuery } from '@tanstack/react-query'

import { requireClient } from '../../lib/api/requireClient'
import { useApi } from '../../lib/api/useApi'

export const paletteKeys = {
  answer: (text: string) => ['fast', 'parse', text] as const,
}

/** Math and app matches for the settled palette text (no model involved, SPEC-P6.3). */
export function useFastAnswer(text: string) {
  const { client } = useApi()
  const query = text.trim()
  return useQuery({
    queryKey: paletteKeys.answer(query),
    queryFn: () => requireClient(client).fast.parse(query),
    enabled: Boolean(client) && query.length > 0 && query.length <= 200,
    placeholderData: keepPreviousData,
    staleTime: 30_000,
  })
}
