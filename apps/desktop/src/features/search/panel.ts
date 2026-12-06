import { Search } from 'lucide-react'

import type { Panel } from '../../app/panels'
import { SearchPanel } from './SearchPanel'

export const searchPanel: Panel = { id: 'search', title: 'Search', icon: Search, Component: SearchPanel }
