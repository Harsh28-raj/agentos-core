import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { ApiClient, KeyResult, Provider, SettingsView, SettingValues } from 'api-client'

import { useApi } from '../../lib/api/useApi'

export const settingsKeys = { all: ['settings'] as const }

export type SettingsChanges = { [K in keyof SettingValues]?: SettingValues[K] | null }

function requireClient(client: ApiClient | null): ApiClient {
  if (!client) throw new Error('The assistant is not running yet')
  return client
}

/** Desktop settings; disabled until the backend is ready. */
export function useSettings() {
  const { client } = useApi()
  return useQuery({
    queryKey: settingsKeys.all,
    queryFn: () => requireClient(client).settings.get(),
    enabled: Boolean(client),
  })
}

/** A mutation that returns the full settings view and puts it in the cache. */
function useViewMutation<A>(run: (client: ApiClient, args: A) => Promise<SettingsView>) {
  const { client } = useApi()
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (args: A) => run(requireClient(client), args),
    onSuccess: (view) => queryClient.setQueryData(settingsKeys.all, view),
  })
}

export function useUpdateSettings() {
  return useViewMutation((client, changes: SettingsChanges) => client.settings.update(changes))
}

export function useCompleteFirstRun() {
  return useViewMutation<void>((client) => client.settings.completeFirstRun())
}

/** Set (`value`) or remove (`value: null`) a provider key; updates the cached key status. */
export function useProviderKey() {
  const { client } = useApi()
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ provider, value }: { provider: Provider; value: string | null }): Promise<KeyResult> =>
      value === null
        ? requireClient(client).settings.deleteKey(provider)
        : requireClient(client).settings.setKey(provider, value),
    onSuccess: ({ provider, status }) =>
      queryClient.setQueryData<SettingsView>(settingsKeys.all, (view) =>
        view ? { ...view, keys: { ...view.keys, [provider]: status } } : view,
      ),
  })
}
