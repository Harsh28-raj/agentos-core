/* Segmented glass navigation in the shortcut window (SPEC-P1.10d). */
import { Ellipsis } from 'lucide-react'
import { useEffect, useId, useRef, useState } from 'react'
import { BRAND } from 'shared/brand'

import type { RadialTarget } from '../../lib/tauri'
import type { RadialSlice } from './slices'
import { wheelSegments } from './wheelGeometry'
import './radialWheel.css'

interface RadialMenuProps {
  readonly slices: readonly RadialSlice[]
  readonly alternateSlices?: readonly RadialSlice[]
  readonly onChoose: (target: RadialTarget) => void
  readonly onOpenMain: () => void
  readonly onClose: () => void
}

const ENTRANCE_MS = 260

const ARROW_STEP: Readonly<Record<string, number>> = {
  ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1,
}

export function RadialMenu({ slices, alternateSlices, onChoose, onOpenMain, onClose }: RadialMenuProps) {
  const [showMore, setShowMore] = useState(false)
  const [pointer, setPointer] = useState<number | null>(null)
  const [focus, setFocus] = useState<number | null>(null)
  const wheel = useRef<HTMLDivElement>(null)
  const buttons = useRef<(HTMLButtonElement | null)[]>([])
  const visible = showMore && alternateSlices?.length ? alternateSlices : slices
  const segments = wheelSegments(visible.length)
  const lit = pointer ?? focus ?? 0

  function changeRing(next: boolean) {
    setPointer(null)
    setFocus(null)
    setShowMore(next)
  }

  function choose(target: RadialTarget) {
    changeRing(false)
    onChoose(target)
  }

  useEffect(() => {
    let entrance: Animation | undefined
    function reveal() {
      if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return
      entrance?.cancel()
      entrance = wheel.current?.animate?.(
        [{ opacity: 0.44, scale: 0.94 }, { opacity: 1, scale: 1 }],
        { duration: ENTRANCE_MS, easing: 'cubic-bezier(.2,.8,.25,1)' },
      )
    }
    reveal()
    window.addEventListener('focus', reveal)
    return () => {
      window.removeEventListener('focus', reveal)
      entrance?.cancel()
    }
  }, [])

  useEffect(() => {
    function handleKey(event: KeyboardEvent) {
      if (event.key === 'Escape') {
        event.preventDefault()
        changeRing(false)
        onClose()
        return
      }
      const slice = /^[1-8]$/.test(event.key) ? visible[Number(event.key) - 1] : undefined
      if (slice) {
        event.preventDefault()
        changeRing(false)
        onChoose(slice.target)
        return
      }
      const step = ARROW_STEP[event.key]
      if (!step || !visible.length) return
      event.preventDefault()
      const current = visible.findIndex((_, index) => buttons.current[index] === document.activeElement)
      const next = current < 0 ? (step > 0 ? 0 : visible.length - 1) : (current + step + visible.length) % visible.length
      buttons.current[next]?.focus()
    }
    function reset() { changeRing(false) }
    window.addEventListener('keydown', handleKey)
    window.addEventListener('blur', reset)
    return () => {
      window.removeEventListener('keydown', handleKey)
      window.removeEventListener('blur', reset)
    }
  }, [visible, onChoose, onClose])

  return (
    <div ref={wheel} role="menu" aria-label="Radial menu" className="shortcut-wheel">
      <div aria-hidden="true" className="shortcut-wheel-title">Switch view</div>
      <WheelGlass segments={segments} lit={lit} />
      {visible.map(({ id, label, icon: Icon, target }, index) => {
        const segment = segments[index]!
        return (
          <button key={id} type="button" role="menuitem" aria-label={label}
            aria-keyshortcuts={String(index + 1)} data-lit={index === lit}
            className="shortcut-wheel-wedge" style={{ clipPath: `path("${segment.path}")` }}
            ref={(node) => { buttons.current[index] = node }}
            onPointerEnter={() => setPointer(index)} onPointerLeave={() => setPointer(null)}
            onFocus={() => { setPointer(null); setFocus(index) }} onBlur={() => setFocus(null)}
            onClick={() => choose(target)}
          >
            <span className="shortcut-wheel-label" style={{ left: segment.x, top: segment.y }} aria-hidden="true">
              <Icon size={19} />
              <span title={label}>{label}</span>
            </span>
          </button>
        )
      })}
      <button className="shortcut-wheel-hub" type="button" role="menuitem" aria-label={`Open ${BRAND.name} home`} title="Open Home"
        onClick={() => { changeRing(false); onOpenMain() }}
      >
        <strong>Today</strong>
        <span className="shortcut-wheel-mark" aria-hidden="true" />
        <span className="shortcut-wheel-brand">{BRAND.name}</span>
      </button>
      {Boolean(alternateSlices?.length) && (
        <button className="shortcut-wheel-more" type="button" role="menuitem"
          aria-label={showMore ? 'Back to main shortcuts' : 'More shortcuts'}
          onClick={() => changeRing(!showMore)}
        >
          <Ellipsis size={15} aria-hidden="true" />
          {showMore ? 'Back' : 'More'}
        </button>
      )}
    </div>
  )
}

interface GlassProps {
  readonly segments: ReturnType<typeof wheelSegments>
  readonly lit: number
}

function WheelGlass({ segments, lit }: GlassProps) {
  const id = useId()
  return (
    <svg className="shortcut-wheel-glass" viewBox="0 0 320 320" aria-hidden="true">
      <defs>
        <radialGradient id={`${id}-base`} cx="50%" cy="48%">
          <stop stopColor="#141c3d" /><stop offset="1" stopColor="#080e22" />
        </radialGradient>
        <linearGradient id={`${id}-rim`} x2="1" y2="1">
          <stop stopColor="#66eaff" /><stop offset=".36" stopColor="#213963" />
          <stop offset=".67" stopColor="#9d71f4" /><stop offset="1" stopColor="#65e8ff" />
        </linearGradient>
        <radialGradient id={`${id}-glass`} cx="27%" cy="16%" r="100%">
          <stop stopColor="#3e5788" /><stop offset=".62" stopColor="#162447" /><stop offset="1" stopColor="#101935" />
        </radialGradient>
        <radialGradient id={`${id}-violet`} cx="50%" cy="19%" r="100%">
          <stop stopColor="#514678" /><stop offset=".62" stopColor="#252c57" /><stop offset="1" stopColor="#161f42" />
        </radialGradient>
        <radialGradient id={`${id}-lit`} cx="64%" cy="19%" r="96%">
          <stop stopColor="#1188a5" /><stop offset=".53" stopColor="#0d4d72" /><stop offset="1" stopColor="#163d62" />
        </radialGradient>
      </defs>
      <circle className="shortcut-wheel-base" cx="160" cy="160" r="138" fill={`url(#${id}-base)`} stroke={`url(#${id}-rim)`} />
      <circle cx="160" cy="160" r="143" fill="none" stroke={`url(#${id}-rim)`} strokeWidth=".65" opacity=".7" />
      <circle className="shortcut-wheel-orbit" cx="160" cy="160" r="145" fill="none" stroke={`url(#${id}-rim)`}
        pathLength="100" strokeDasharray="6 29 2 21 3 39" strokeLinecap="round" />
      {segments.map(({ path, rotation }, index) => (
        <g key={rotation}>
          <path d={path} className="shortcut-wheel-sector" fill={`url(#${id}-${index % 2 ? 'violet' : 'glass'})`} />
          <path d={path} className="shortcut-wheel-sector-lit" data-lit={index === lit} fill={`url(#${id}-lit)`} />
        </g>
      ))}
      {segments[lit] && (
        <g className="shortcut-wheel-needle" style={{ transform: `rotate(${segments[lit].rotation}deg)` }}>
          <path d="M 160 93 L 153 111 L 167 111 Z" />
        </g>
      )}
    </svg>
  )
}
