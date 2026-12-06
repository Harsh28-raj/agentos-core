import { Coins } from 'lucide-react'

import type { Panel } from '../../app/panels'
import { UsagePanel } from './UsagePanel'

export const usagePanel: Panel = { id: 'usage', title: 'AI Usage', icon: Coins, Component: UsagePanel }
