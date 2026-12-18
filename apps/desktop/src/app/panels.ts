import type { LucideIcon } from 'lucide-react'
import type { ComponentType } from 'react'

import { appUsagePanel } from '../features/app-usage/panel'
import { briefPanel } from '../features/brief/panel'
import { calendarPanel } from '../features/calendar/panel'
import { chatPanel } from '../features/chat/panel'
import { extensionsPanel } from '../features/extensions/panel'
import { healthPanel } from '../features/health/panel'
import { homePanel } from '../features/home/panel'
import { mailPanel } from '../features/mail/panel'
import { searchPanel } from '../features/search/panel'
import { settingsPanel } from '../features/settings/panel'
import { usagePanel } from '../features/usage/panel'
import { watchesPanel } from '../features/watches/panel'

/** A screen in the main window. Features export one `Panel`; adding a feature is one line in `PANELS`
 *  (extensions will register theirs at runtime from Phase 2). */
export interface Panel {
  id: string
  title: string
  icon: LucideIcon
  Component: ComponentType
}

export const PANELS: readonly Panel[] = [
  homePanel, chatPanel, briefPanel, searchPanel, calendarPanel, mailPanel, healthPanel, settingsPanel,
  watchesPanel, usagePanel, appUsagePanel, extensionsPanel,
]
