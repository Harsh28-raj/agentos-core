/* Startup artwork and an optional synthesized chime for the main window (SPEC-P1.10b). */
import { useReducedMotion } from 'motion/react'
import { useEffect, useRef } from 'react'
import { BRAND } from 'shared/brand'

import { readAppearance } from '../appearance/preferences'
import { StartupScene } from './StartupScene'
import './startup.css'

const SPLASH_DURATION_MS = 2500

function playChime() {
  try {
    const context = new AudioContext()
    const now = context.currentTime
    const gain = context.createGain()
    gain.gain.setValueAtTime(0.0001, now)
    gain.gain.exponentialRampToValueAtTime(0.045, now + 0.12)
    gain.gain.exponentialRampToValueAtTime(0.0001, now + 1.5)
    gain.connect(context.destination)
    for (const [index, frequency] of [146.83, 293.66, 440, 587.33].entries()) {
      const tone = context.createOscillator()
      tone.type = 'sine'
      const start = now + index * 0.095
      tone.frequency.setValueAtTime(frequency * 0.85, start)
      tone.frequency.exponentialRampToValueAtTime(frequency, start + 0.17)
      const layer = context.createGain()
      layer.gain.setValueAtTime(0.0001, start)
      layer.gain.exponentialRampToValueAtTime(0.6, start + 0.08)
      tone.connect(layer).connect(gain)
      tone.start(start)
      tone.stop(now + 1.5)
    }
    window.setTimeout(() => { void context.close().catch(() => undefined) }, 1700)
  } catch {
    // Audio can be unavailable or blocked by the system; startup must still complete.
  }
}

export function StartupSplash({ onComplete }: { onComplete: () => void }) {
  const reducedMotion = useReducedMotion()
  const played = useRef(false)
  useEffect(() => {
    if (!reducedMotion && readAppearance().sound && !played.current) {
      played.current = true
      playChime()
    }
    const timer = window.setTimeout(onComplete, SPLASH_DURATION_MS)
    return () => window.clearTimeout(timer)
  }, [onComplete, reducedMotion])

  return (
    <div className="startup-splash">
      <StartupScene />
      <div className="boot-caption" role="status" aria-label={`${BRAND.name} starting`}>
        <span className="startup-title">{BRAND.name}</span>
        <p className="startup-caption">Initializing your workspace</p>
      </div>
      <button className="startup-skip" type="button" onClick={onComplete}>Skip intro</button>
    </div>
  )
}
