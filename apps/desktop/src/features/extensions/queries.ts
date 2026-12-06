import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { requireClient } from '../../lib/api/requireClient'
import { useApi } from '../../lib/api/useApi'

/** States change as extensions start on first use or crash: re-read while the page is open. */
const REFRESH_MS = 10_000

export const extensionKeys = {
  all: ['extensions'] as const,
  list: ['extensions', 'list'] as const,
  logs: (id: string) => ['extensions', 'logs', id] as const,
}

/** Installed extensions and load problems; disabled until the backend is ready. */
export function useExtensions() {
  const { client } = useApi()
  return useQuery({
    queryKey: extensionKeys.list,
    queryFn: () => requireClient(client).extensions.list(),
    enabled: Boolean(client),
    refetchInterval: REFRESH_MS,
  })
}

/** The extension's recent log lines, loaded only when the user opens them. */
export function useExtensionLogs(id: string, open: boolean) {
  const { client } = useApi()
  return useQuery({
    queryKey: extensionKeys.logs(id),
    queryFn: () => requireClient(client).extensions.logs(id),
    enabled: Boolean(client) && open,
  })
}

function useExtensionMutation<A>(run: (client: ReturnType<typeof requireClient>, arg: A) => Promise<unknown>) {
  const { client } = useApi()
  const queries = useQueryClient()
  return useMutation({
    mutationFn: (arg: A) => run(requireClient(client), arg),
    onSettled: () => queries.invalidateQueries({ queryKey: extensionKeys.all }),
  })
}

export const useSetExtensionEnabled = () =>
  useExtensionMutation<{ id: string; enabled: boolean }>((c, { id, enabled }) => c.extensions.setEnabled(id, enabled))

export const useRestartExtension = () => useExtensionMutation<string>((c, id) => c.extensions.restart(id))

export const useSetExtensionSecret = () =>
  useExtensionMutation<{ id: string; name: string; value: string }>((c, { id, name, value }) =>
    c.extensions.setSecret(id, name, value))

export const useDeleteExtensionSecret = () =>
  useExtensionMutation<{ id: string; name: string }>((c, { id, name }) => c.extensions.deleteSecret(id, name))
