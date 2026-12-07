import { AnimatePresence, motion, MotionConfig } from 'motion/react'
import { useEffect, useState } from 'react'
import { BRAND } from 'shared/brand'

import { isFirstOpenToday, startPanelId } from '../features/brief/firstOfDay'
import { NotificationToasts } from '../features/notifications/NotificationToasts'
import { CommandPalette } from '../features/palette/CommandPalette'
import { setChatDraft } from '../lib/chatDraft'
import { NavigationContext } from '../lib/navigation/navigationValue'
import { onRadialOpen } from '../lib/tauri'
import { useDarkTheme } from '../theme/useDarkTheme'
import { type Panel, PANELS } from './panels'

interface AppProps {
  panels?: readonly Panel[]
}

/** Shell: HUD sidebar (labelled nav, animated active marker) + the active panel with a short fade/slide, the
 *  Ctrl+K command palette (SPEC-P6.3), notification toasts and panel-to-panel navigation (SPEC-P5.3).
 *  Motion respects the OS reduced-motion setting (`reducedMotion="user"`). */
export function App({ panels = PANELS }: AppProps) {
  useDarkTheme()
  // The Brief first on the day's first open (SPEC-P6.5); read once, on mount.
  const [activeId, setActiveId] = useState(() => startPanelId(panels.map((p) => p.id), isFirstOpenToday()))
  const active = panels.find((panel) => panel.id === activeId) ?? panels[0]
  useRadialOpen(panels, setActiveId)

  return (
    <NavigationContext value={setActiveId}>
      <MotionConfig reducedMotion="user" transition={{ duration: 0.18, ease: [0.2, 0, 0, 1] }}>
        <div className="hud-backdrop flex h-full text-fg">
          <nav aria-label="Main" className="flex w-56 shrink-0 flex-col gap-1 border-r border-line bg-surface/80 p-3">
            <div className="flex items-center gap-2 px-2 pb-5 pt-1">
              <span aria-hidden="true" className="h-2 w-2 rounded-full bg-accent shadow-[0_0_10px_rgb(var(--accent))]" />
              <span className="font-display text-sm font-semibold tracking-wide">{BRAND.name}</span>
            </div>
            <span className="hud-label px-2 pb-2 text-fg-subtle">Navigation</span>
            {panels.map(({ id, title, icon: Icon }) => {
              const current = id === active?.id
              return (
                <button
                  key={id}
                  type="button"
                  onClick={() => setActiveId(id)}
                  aria-current={current ? 'page' : undefined}
                  className="relative flex cursor-pointer items-center gap-2 rounded-md px-3 py-2 text-left text-sm text-fg-muted transition-colors duration-150 hover:text-fg aria-[current=page]:text-fg"
                >
                  {current && (
                    <motion.span
                      layoutId="nav-active"
                      aria-hidden="true"
                      className="absolute inset-0 rounded-md border border-accent/30 bg-accent/10"
                    />
                  )}
                  <Icon aria-hidden size={16} className="relative" />
                  <span className="relative">{title}</span>
                </button>
              )
            })}
          </nav>
          <main className="min-w-0 flex-1 overflow-y-auto">
            <AnimatePresence mode="wait" initial={false}>
              {active && (
                <motion.div
                  key={active.id}
                  className="h-full"
                  initial={{ opacity: 0, y: 6 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, y: -4, transition: { duration: 0.12 } }}
                >
                  <active.Component />
                </motion.div>
              )}
            </AnimatePresence>
          </main>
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
  useEffect(() => {
    let unlisten: (() => void) | undefined
    let live = true
    void onRadialOpen(({ panel, draft }) => {
      if (!panels.some((p) => p.id === panel)) return
      if (draft) setChatDraft(draft)
      open(panel)
    }).then((stop) => {
      if (live) unlisten = stop
      else stop()
    })
    return () => {
      live = false
      unlisten?.()
    }
  }, [panels, open])
}
