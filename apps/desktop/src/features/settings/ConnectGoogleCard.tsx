/* Shown by pages that read Google (Mail, Calendar) while it is not connected: what is missing and the way to fix
   it (SPEC-P1.10d). */
import { type LucideIcon, Settings2 } from 'lucide-react'

import { EmptyState } from '../../components/EmptyState'
import { Section } from '../../components/Section'
import { cx, ui } from '../../components/ui'
import { useNavigate } from '../../lib/navigation/useNavigate'

interface ConnectGoogleCardProps {
  /** e.g. "Google Mail". */
  readonly service: string
  readonly icon: LucideIcon
  /** e.g. "Connect your inbox". */
  readonly invitation: string
}

export function ConnectGoogleCard({ service, icon, invitation }: ConnectGoogleCardProps) {
  const navigate = useNavigate()
  return (
    <Section title={service}>
      <EmptyState icon={icon} title={invitation}
                  actions={<button type="button" className={cx(ui.button, ui.primary)} onClick={() => navigate('settings')}>
                    <Settings2 aria-hidden className="size-4" /> Open Settings
                  </button>}>
        Google is not connected. Connect it in Settings → Google.
      </EmptyState>
    </Section>
  )
}
