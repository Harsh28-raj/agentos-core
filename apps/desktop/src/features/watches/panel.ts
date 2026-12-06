import { BellRing } from 'lucide-react'

import type { Panel } from '../../app/panels'
import { WatchesPanel } from './WatchesPanel'

export const watchesPanel: Panel = { id: 'watches', title: 'Watches', icon: BellRing, Component: WatchesPanel }
