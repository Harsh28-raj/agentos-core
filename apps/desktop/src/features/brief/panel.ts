import { Sunrise } from 'lucide-react'

import type { Panel } from '../../app/panels'
import { BriefPanel } from './BriefPanel'

export const briefPanel: Panel = { id: 'brief', title: 'Brief', icon: Sunrise, Component: BriefPanel }
