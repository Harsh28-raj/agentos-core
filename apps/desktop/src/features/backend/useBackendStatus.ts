import { useEffect, useState } from 'react'

import { type BackendStatus, getBackendStatus, onBackendStatus } from '../../lib/tauri'

/** Live backend state from the shell: the current value first, then every `backend://status` event.
 *  `null` outside the desktop shell. Events win over a slower initial fetch. */
export function useBackendStatus(): BackendStatus | null {
  const [status, setStatus] = useState<BackendStatus | null>(null)

  useEffect(() => {
    let active = true
    let receivedEvent = false
    const unlisten = onBackendStatus((next) => {
      receivedEvent = true
      if (active) setStatus(next)
    })
    void getBackendStatus().then((current) => {
      if (active && !receivedEvent && current) setStatus(current)
    })
    return () => {
      active = false
      void unlisten.then((stop) => stop())
    }
  }, [])

  return status
}
