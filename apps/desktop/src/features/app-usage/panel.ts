import { Hourglass } from 'lucide-react'

import type { Panel } from '../../app/panels'
import { AppUsagePanel } from './AppUsagePanel'

export const appUsagePanel: Panel = { id: 'app-usage', title: 'Screen time', icon: Hourglass, Component: AppUsagePanel }
