import { QueryClient } from '@tanstack/react-query'

/** Server-state cache for the local backend (SPEC-000 "Caching"): data stays fresh for 30 s, requests are
 *  deduplicated, one retry (the backend is on this machine, so failures are rarely transient), and no refetch on
 *  window focus (a desktop window gains focus constantly). Mutations invalidate their query keys. */
export const queryClient = new QueryClient({
  defaultOptions: {
    queries: { staleTime: 30_000, retry: 1, refetchOnWindowFocus: false },
    mutations: { retry: 0 },
  },
})
