import { House } from 'lucide-react'

import type { Panel } from '../../app/panels'
import { HomePanel } from './HomePanel'

export const homePanel: Panel = { id: 'home', title: 'Home', icon: House, Component: HomePanel }
