import { HeartPulse } from 'lucide-react'

import type { Panel } from '../../app/panels'
import { HealthPanel } from './HealthPanel'

export const healthPanel: Panel = { id: 'health', title: 'Health', icon: HeartPulse, Component: HealthPanel }
