import type { UnlistenFn } from '@tauri-apps/api/event'
import { useEffect, useRef } from 'react'

/** Subscribes to a shell event for the component's lifetime (`subscribe` is one of the `on…` wrappers in
 *  `lib/tauri.ts`). The latest `onEvent` is always called; an unmount before the subscription resolves still
 *  unsubscribes. */
export function useShellEvent<T>(subscribe: (onEvent: (value: T) => void) => Promise<UnlistenFn>, onEvent: (value: T) => void) {
  const handler = useRef(onEvent)
  useEffect(() => {
    handler.current = onEvent
  })
  useEffect(() => {
    let unlisten: UnlistenFn | undefined
    let live = true
    void subscribe((value) => handler.current(value)).then((stop) => {
      if (live) unlisten = stop
      else stop()
    })
    return () => {
      live = false
      unlisten?.()
    }
  }, [subscribe])
}
