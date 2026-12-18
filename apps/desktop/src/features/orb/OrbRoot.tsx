import { newThreadId } from 'chat-ui'
import { useCallback, useLayoutEffect, useState } from 'react'

import { useApi } from '../../lib/api/useApi'
import { expandOrb, onOrbCollapsed, openMainFromOrb } from '../../lib/tauri'
import { useShellEvent } from '../../lib/useShellEvent'
import { useDarkTheme } from '../../theme/useDarkTheme'
import { useUnreadNotifications } from '../notifications/queries'
import { OrbButton } from './OrbButton'
import { QuickChat } from './QuickChat'

/** Root of the `orb` window (SPEC-P6.2): the orb, or the quick chat after a click. The window is resized by the
 *  shell first, then the content switches, so the chat never renders in an orb-sized window. */
export function OrbRoot() {
  useDarkTheme()
  useLayoutEffect(() => {
    document.documentElement.classList.add('floating-window')
    return () => document.documentElement.classList.remove('floating-window')
  }, [])
  const { status } = useApi()
  const unread = useUnreadNotifications().data?.notifications.length ?? 0
  const [expanded, setExpanded] = useState(false)
  // Kept here, not in QuickChat: collapsing unmounts the chat, and opening it again must show the same conversation.
  const [threadId, setThreadId] = useState(newThreadId)

  useShellEvent<void>(onOrbCollapsed, () => setExpanded(false))
  const expand = useCallback(() => {
    void expandOrb(true).then(() => setExpanded(true))
  }, [])
  const collapse = useCallback(() => {
    setExpanded(false)
    void expandOrb(false)
  }, [])
  const openMain = useCallback(() => {
    setExpanded(false)
    void expandOrb(false).then(openMainFromOrb)
  }, [])

  return expanded ? (
    <QuickChat threadId={threadId} onNewChat={() => setThreadId(newThreadId())} onCollapse={collapse} onOpenMain={openMain} />
  ) : (
    <OrbButton state={status?.state ?? 'offline'} unread={unread} onExpand={expand} onOpenMain={openMain} />
  )
}
