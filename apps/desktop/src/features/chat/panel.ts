import { MessageSquare } from 'lucide-react'

import type { Panel } from '../../app/panels'
import { ChatPanel } from './ChatPanel'

export const chatPanel: Panel = { id: 'chat', title: 'Chat', icon: MessageSquare, Component: ChatPanel }
