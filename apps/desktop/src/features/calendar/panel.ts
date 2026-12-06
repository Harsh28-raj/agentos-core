import { CalendarDays } from 'lucide-react'

import type { Panel } from '../../app/panels'
import { CalendarPanel } from './CalendarPanel'

export const calendarPanel: Panel = { id: 'calendar', title: 'Calendar', icon: CalendarDays, Component: CalendarPanel }
