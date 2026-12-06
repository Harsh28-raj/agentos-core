import { Puzzle } from 'lucide-react'

import type { Panel } from '../../app/panels'
import { ExtensionsPanel } from './ExtensionsPanel'

export const extensionsPanel: Panel = { id: 'extensions', title: 'Extensions', icon: Puzzle, Component: ExtensionsPanel }
