import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { ApiClient } from 'api-client'
import { newThreadId } from 'chat-ui'
import { useCallback, useState } from 'react'

import { useApi } from '../../lib/api/useApi'

export const threadKeys = { all: ['threads'] as const }

const ACTIVE_KEY = 'desktop.activeThread' // UI convenience only (RULEBOOK §4)

function readActive(): string {
  try {
    return localStorage.getItem(ACTIVE_KEY) || newThreadId()
  } catch {
    return newThreadId()
  }
}

function requireClient(client: ApiClient | null): ApiClient {
  if (!client) throw new Error('The assistant is not running yet')
  return client
}

/** The conversation list (most recent first, from the server) and the one shown now. */
export function useThreads() {
  const { client } = useApi()
  const queryClient = useQueryClient()
  const [activeId, setActive] = useState(readActive)

  const list = useQuery({
    queryKey: threadKeys.all,
    queryFn: async () => (await requireClient(client).chat.threads()).threads,
    enabled: Boolean(client),
  })

  const select = useCallback((id: string) => {
    setActive(id)
    try {
      localStorage.setItem(ACTIVE_KEY, id)
    } catch {
      // storage unavailable: the choice just isn't remembered
    }
  }, [])

  const refresh = useCallback(() => void queryClient.invalidateQueries({ queryKey: threadKeys.all }), [queryClient])

  const rename = useMutation({
    mutationFn: ({ id, title }: { id: string; title: string }) => requireClient(client).chat.renameThread(id, title),
    onSuccess: refresh,
  })
  const remove = useMutation({
    mutationFn: (id: string) => requireClient(client).chat.clear(id),
    onSuccess: refresh,
  })

  return {
    threads: list.data ?? [],
    loaded: list.isSuccess,
    activeId,
    select,
    startNew: () => select(newThreadId()),
    refresh,
    rename: async (id: string, title: string) => void (await rename.mutateAsync({ id, title })),
    remove: async (id: string) => void (await remove.mutateAsync(id)),
  }
}
