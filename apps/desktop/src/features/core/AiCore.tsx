import { useReducedMotion } from 'motion/react'
import { lazy, Suspense } from 'react'

import { CoreFallback } from './CoreFallback'
import { CoreRings } from './CoreRings'
import { type CoreState, coreLook } from './look'
import { hasWebGL } from './webgl'

/** three.js lives in its own chunk: the app paints first, the core streams in. */
const AiCoreCanvas = lazy(() => import('./AiCoreCanvas'))

interface Props {
  state: CoreState
  size?: number
}

/** The AI core (SPEC-P1.10): 3D when WebGL is available, the CSS core otherwise or while loading. */
export function AiCore({ state, size = 300 }: Props) {
  const look = coreLook(state)
  const reducedMotion = useReducedMotion() ?? false
  const webgl = hasWebGL() // checked once, then cached
  const fallback = <CoreFallback look={look} size={size} />

  return (
    <div className="relative" style={{ width: size, height: size }}>
      {webgl ? (
        <Suspense fallback={fallback}>
          <div data-testid="core-3d">
            <AiCoreCanvas look={look} size={size} reducedMotion={reducedMotion} />
          </div>
        </Suspense>
      ) : (
        fallback
      )}
      <CoreRings size={size} color={look.primary} />
    </div>
  )
}
