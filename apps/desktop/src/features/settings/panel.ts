import { Settings } from 'lucide-react'

import type { Panel } from '../../app/panels'
import { SettingsPanel } from './SettingsPanel'

export const settingsPanel: Panel = { id: 'settings', title: 'Settings', icon: Settings, Component: SettingsPanel }
