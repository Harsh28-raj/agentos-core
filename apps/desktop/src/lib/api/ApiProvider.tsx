import { createApiClient } from 'api-client'
import { type ReactNode, useLayoutEffect, useMemo, useState } from 'react'

import { useBackendStatus } from '../../features/backend/useBackendStatus'
import type { BackendStatus } from '../tauri'
import { ApiContext } from './apiContextValue'
import { createConnection } from './connection'

/** Gives every feature one API client for the local backend (SPEC-P1.2). */
export function ApiProvider({ children }: { children: ReactNode }) {
  return <ApiProviderView status={useBackendStatus()}>{children}</ApiProviderView>
}

/** The client is created once and reads the latest URL/token from `connection`, so a backend restart never
 *  re-creates it (or invalidates cached queries). The layout effect runs before children's data-fetching effects. */
export function ApiProviderView({ status, children }: { status: BackendStatus | null; children: ReactNode }) {
  const [connection] = useState(createConnection)
  const [client] = useState(() => createApiClient({ baseUrl: connection.baseUrl, token: connection.token }))
  useLayoutEffect(() => connection.update(status), [connection, status])

  const ready = status?.state === 'ready' && Boolean(status.baseUrl && status.token)
  const value = useMemo(() => ({ status, client: ready ? client : null }), [status, ready, client])
  return <ApiContext value={value}>{children}</ApiContext>
}
