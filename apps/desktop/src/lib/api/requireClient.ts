import type { ApiClient } from 'api-client'

/** The API client, or a clear error while the backend is still starting (queries are disabled until then). */
export function requireClient(client: ApiClient | null): ApiClient {
  if (!client) throw new Error('The assistant is not running yet')
  return client
}
