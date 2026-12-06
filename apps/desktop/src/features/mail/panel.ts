import { Mail } from 'lucide-react'

import type { Panel } from '../../app/panels'
import { MailPanel } from './MailPanel'

export const mailPanel: Panel = { id: 'mail', title: 'Mail', icon: Mail, Component: MailPanel }
