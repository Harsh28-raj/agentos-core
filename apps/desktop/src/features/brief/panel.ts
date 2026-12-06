import { Sunrise } from 'lucide-react'

import type { Panel } from '../../app/panels'
import { BriefPanel } from './BriefPanel'
import { BRIEF_PANEL_ID } from './firstOfDay'

export const briefPanel: Panel = { id: BRIEF_PANEL_ID, title: 'Brief', icon: Sunrise, Component: BriefPanel }
