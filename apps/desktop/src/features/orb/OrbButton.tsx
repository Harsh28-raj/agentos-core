import { useRef } from 'react'

import { CoreFallback } from '../core/CoreFallback'
import { type CoreState, coreLook } from '../core/look'

/** A click waits this long for a second click (double-click opens the app instead of the quick chat). */
export const DOUBLE_CLICK_MS = 250
const SIZE = 88

interface OrbButtonProps {
  state: CoreState
  unread: number
  onExpand: () => void
  onOpenMain: () => void
}

/** The collapsed orb (SPEC-P6.2): the CSS core (no WebGL), a badge with unread notifications. Dragging starts from
 *  the ring around the button (`data-tauri-drag-region`), so a drag never opens the chat. */
export function OrbButton({ state, unread, onExpand, onOpenMain }: OrbButtonProps) {
  const pending = useRef<ReturnType<typeof setTimeout> | null>(null)
  const cancel = () => {
    if (pending.current) clearTimeout(pending.current)
    pending.current = null
  }
  const click = () => {
    cancel()
    pending.current = setTimeout(() => {
      pending.current = null
      onExpand()
    }, DOUBLE_CLICK_MS)
  }
  const doubleClick = () => {
    cancel()
    onOpenMain()
  }

  return (
    <div data-tauri-drag-region className="relative grid h-full w-full cursor-grab place-items-center">
      <div className="pointer-events-none absolute inset-0">
        <CoreFallback look={coreLook(state)} size={SIZE} />
      </div>
      <button
        type="button"
        aria-label="Open the quick chat (double-click: open the app)"
        title="Click: quick chat · double-click: open the app"
        onClick={click}
        onDoubleClick={doubleClick}
        className="relative h-12 w-12 cursor-pointer rounded-full"
      />
      {unread > 0 && (
        <span
          role="status"
          aria-label={`${unread} unread notifications`}
          className="pointer-events-none absolute right-3 top-3 min-w-5 rounded-full bg-danger px-1 text-center text-[11px] font-semibold leading-5 text-white"
        >
          {unread > 9 ? '9+' : unread}
        </span>
      )}
    </div>
  )
}
