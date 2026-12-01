import type { ApiClient } from 'api-client'
import { createContext } from 'react'

import type { BackendStatus } from '../tauri'

export interface ApiContextValue {
  /** Live backend state from the shell; `null` outside the desktop shell. */
  status: BackendStatus | null
  /** A client for the local backend, or `null` until it is ready. Stable across token/port changes. */
  client: ApiClient | null
}

export const ApiContext = createContext<ApiContextValue>({ status: null, client: null })
