import { AnimatePresence, motion, MotionConfig } from 'motion/react'
import { useState } from 'react'

import { NotificationToasts } from '../features/notifications/NotificationToasts'
import { CommandPalette } from '../features/palette/CommandPalette'
import { setChatDraft } from '../lib/chatDraft'
import { NavigationContext } from '../lib/navigation/navigationValue'
import { onRadialOpen, type RadialTarget } from '../lib/tauri'
import { useShellEvent } from '../lib/useShellEvent'
import { useDarkTheme } from '../theme/useDarkTheme'
import { DesktopSidebar } from './DesktopSidebar'
import { type Panel, PANELS } from './panels'
import { sceneColors, sceneFor } from './scenes/themes'
import { WorkspaceStage } from './scenes/WorkspaceStage'

interface AppProps {
  panels?: readonly Panel[]
}

/** Shell: HUD sidebar (labelled nav, animated active marker) + the active panel with a short fade/slide, the
 *  Ctrl+K command palette (SPEC-P6.3), notification toasts and panel-to-panel navigation (SPEC-P5.3).
 *  Motion respects the OS reduced-motion setting (`reducedMotion="user"`). */
export function App({ panels = PANELS }: AppProps) {
  useDarkTheme()
  const [activeId, setActiveId] = useState(() => panels.find(({ id }) => id === 'home')?.id ?? panels[0]?.id ?? '')
  const active = panels.find((panel) => panel.id === activeId) ?? panels[0]
  const scene = sceneFor(active?.id ?? '')
  useRadialOpen(panels, setActiveId)

  return (
    <NavigationContext value={setActiveId}>
      <MotionConfig reducedMotion="user" transition={{ duration: 0.18, ease: [0.2, 0, 0, 1] }}>
        <div className="hud-backdrop desktop-shell flex h-full text-fg">
          <DesktopSidebar panels={panels} activeId={active?.id} onOpen={setActiveId} />
          <WorkspaceStage panelId={active?.id ?? ''}>
            <AnimatePresence mode="wait" initial={false}>
              {active && (
                <motion.div
                  key={active.id}
                  className={scene ? 'workspace-destination h-full' : 'h-full'}
                  style={scene ? sceneColors(scene) : undefined}
                  initial={{ opacity: 0, y: 6 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, y: -4, transition: { duration: 0.12 } }}
                >
                  <active.Component />
                </motion.div>
              )}
            </AnimatePresence>
          </WorkspaceStage>
          <CommandPalette panels={panels} onNavigate={setActiveId} />
          <NotificationToasts onOpen={setActiveId} />
        </div>
      </MotionConfig>
    </NavigationContext>
  )
}

/** A radial menu slice was chosen (SPEC-P6.1): fill the chat composer if asked, then open the panel. An unknown
 *  panel id leaves the current panel open. */
function useRadialOpen(panels: readonly Panel[], open: (id: string) => void) {
  useShellEvent<RadialTarget>(onRadialOpen, ({ panel, draft }) => {
    if (!panels.some((p) => p.id === panel)) return
    if (draft) setChatDraft(draft)
    open(panel)
  })
}
