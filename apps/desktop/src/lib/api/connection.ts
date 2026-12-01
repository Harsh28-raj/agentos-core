import { apiBase } from 'api-client'

import type { BackendStatus } from '../tauri'

/** Where the local backend is right now. The API client reads it on every request, so a restart (new port,
 *  same token) needs no new client. */
export interface Connection {
  update(status: BackendStatus | null): void
  baseUrl(): string
  token(): string | null
}

export function createConnection(): Connection {
  let current: BackendStatus | null = null
  return {
    update: (status) => {
      current = status
    },
    baseUrl: () => apiBase(current?.baseUrl ?? ''),
    token: () => current?.token ?? null,
  }
}
