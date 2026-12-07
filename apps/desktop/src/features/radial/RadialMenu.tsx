import { useEffect, useRef } from 'react'
import { BRAND } from 'shared/brand'

import type { RadialTarget } from '../../lib/tauri'
import { type RadialSlice, slicePositions } from './slices'

/** Ring radius (centre of each button) inside the 320 px window (SPEC-P6.1). */
const RING_RADIUS = 112

interface RadialMenuProps {
  slices: readonly RadialSlice[]
  onChoose: (target: RadialTarget) => void
  /** The centre button: show the main window (on Home). */
  onOpenMain: () => void
  onClose: () => void
}

/** The ring of slices. Keys: 1-8 choose a slice, arrows move between slices, Enter chooses, Esc closes. */
export function RadialMenu({ slices, onChoose, onOpenMain, onClose }: RadialMenuProps) {
  const buttons = useRef<(HTMLButtonElement | null)[]>([])
  const positions = slicePositions(slices.length, RING_RADIUS)

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault()
        onClose()
        return
      }
      const number = Number(event.key)
      if (Number.isInteger(number) && number >= 1 && number <= slices.length) {
        event.preventDefault()
        onChoose(slices[number - 1]!.target)
        return
      }
      const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[event.key]
      if (step && slices.length > 0) {
        event.preventDefault()
        const current = buttons.current.findIndex((b) => b === document.activeElement)
        const next = current < 0 ? (step > 0 ? 0 : slices.length - 1) : (current + step + slices.length) % slices.length
        buttons.current[next]?.focus()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [slices, onChoose, onClose])

  return (
    <div role="menu" aria-label="Radial menu" className="relative h-80 w-80 select-none">
      <div aria-hidden="true" className="absolute inset-3 rounded-full border border-line bg-surface/90 shadow-[0_0_40px_rgb(var(--accent)/0.18)] backdrop-blur" />
      {slices.map((slice, i) => {
        const { x, y } = positions[i]!
        const Icon = slice.icon
        return (
          <button
            key={slice.id}
            ref={(el) => {
              buttons.current[i] = el
            }}
            type="button"
            role="menuitem"
            aria-keyshortcuts={String(i + 1)}
            onClick={() => onChoose(slice.target)}
            style={{ left: `calc(50% + ${x}px)`, top: `calc(50% + ${y}px)` }}
            className="absolute flex h-16 w-16 -translate-x-1/2 -translate-y-1/2 cursor-pointer flex-col items-center justify-center gap-1 rounded-full border border-transparent text-fg-muted transition-colors duration-150 hover:border-accent/40 hover:bg-accent/10 hover:text-fg focus-visible:border-accent/60 focus-visible:text-fg"
          >
            <Icon aria-hidden size={20} />
            <span className="max-w-14 truncate text-[10px] leading-tight">{slice.label}</span>
          </button>
        )
      })}
      <button
        type="button"
        role="menuitem"
        onClick={onOpenMain}
        className="absolute left-1/2 top-1/2 flex h-20 w-20 -translate-x-1/2 -translate-y-1/2 cursor-pointer items-center justify-center rounded-full border border-accent/40 bg-accent/10 text-center font-display text-xs font-semibold tracking-wide text-fg hover:bg-accent/20"
      >
        {`Open ${BRAND.name}`}
      </button>
    </div>
  )
}
