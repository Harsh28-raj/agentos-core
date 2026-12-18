/* Startup artwork and an optional synthesized chime for the main window (SPEC-P1.10b). */
import { useReducedMotion } from 'motion/react'
import { useEffect, useRef } from 'react'
import { BRAND } from 'shared/brand'

import { readAppearance } from '../appearance/preferences'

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
    for (const frequency of [220, 330, 440]) {
      const tone = context.createOscillator()
      tone.type = 'sine'
      tone.frequency.setValueAtTime(frequency, now)
      tone.connect(gain)
      tone.start(now)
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
    <div className="startup-splash" role="status" aria-label={`${BRAND.name} starting`}>
      <div className="startup-grid" aria-hidden="true" />
      <div className="startup-art" aria-hidden="true">
        <div className="startup-ring startup-ring-one" />
        <div className="startup-ring startup-ring-two" />
        <div className="startup-chip"><div className="startup-orb" /></div>
      </div>
      <div className="startup-title">{BRAND.name}</div>
      <p className="startup-caption">Initializing your workspace</p>
      <div className="startup-progress" aria-hidden="true"><span /></div>
      <button className="startup-skip" type="button" onClick={onComplete}>Skip intro</button>
    </div>
  )
}
