/* Keep the shared main element scrollable while decorative page scenes transition behind it. */
import { AnimatePresence, motion, useReducedMotion } from 'motion/react'
import { type PointerEvent, type ReactNode, useRef, useSyncExternalStore } from 'react'

import { SceneArtwork } from './SceneArtwork'
import { sceneColors, sceneFor } from './themes'

const BLEND_SECONDS = 0.52
const PARALLAX_PX = 22

function subscribeVisibility(onChange: () => void) {
  document.addEventListener('visibilitychange', onChange)
  return () => document.removeEventListener('visibilitychange', onChange)
}

function isHidden() {
  return document.hidden
}

interface WorkspaceStageProps {
  readonly panelId: string
  readonly children: ReactNode
}

export function WorkspaceStage({ panelId, children }: WorkspaceStageProps) {
  const scene = sceneFor(panelId)
  const reducedMotion = useReducedMotion()
  const hidden = useSyncExternalStore(subscribeVisibility, isHidden)
  const atmosphere = useRef<HTMLDivElement>(null)

  function resetLight() {
    atmosphere.current?.style.removeProperty('--parallax-x')
    atmosphere.current?.style.removeProperty('--parallax-y')
  }

  function moveLight(event: PointerEvent<HTMLDivElement>) {
    if (!atmosphere.current || event.pointerType !== 'mouse') return
    const rect = event.currentTarget.getBoundingClientRect()
    if (!rect.width || !rect.height) return
    const offsetX = (event.clientX - rect.left) / rect.width - 0.5
    const offsetY = (event.clientY - rect.top) / rect.height - 0.5
    atmosphere.current.style.setProperty('--parallax-x', `${offsetX * PARALLAX_PX}px`)
    atmosphere.current.style.setProperty('--parallax-y', `${offsetY * PARALLAX_PX}px`)
  }

  return (
    <div
      className="workspace-stage min-w-0 flex-1"
      data-paused={hidden}
      onPointerMove={scene && !reducedMotion ? moveLight : undefined}
      onPointerLeave={resetLight}
    >
      <div ref={atmosphere} className="workspace-atmosphere" aria-hidden="true">
        <AnimatePresence initial={false}>
          {scene && (
            <motion.div
              key={panelId}
              className="workspace-scene"
              data-testid="workspace-scene"
              data-scene={panelId}
              data-motif={scene.motif}
              style={sceneColors(scene)}
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              transition={{ duration: reducedMotion ? 0 : BLEND_SECONDS, ease: 'easeInOut' }}
            >
              <div className="scene-parallax">
                <div className="scene-drift" />
                <div className="scene-art"><SceneArtwork motif={scene.motif} /></div>
                <div className="scene-specks" />
              </div>
            </motion.div>
          )}
        </AnimatePresence>
      </div>
      <main className="h-full min-w-0 overflow-y-auto">
        {children}
      </main>
    </div>
  )
}
