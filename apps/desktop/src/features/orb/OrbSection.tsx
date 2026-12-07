import { useState } from 'react'

import { Section } from '../../components/Section'
import { setOrbEnabled } from '../../lib/tauri'
import { isOrbEnabled, saveOrbEnabled } from './orbSetting'

interface Props {
  send?: (enabled: boolean) => Promise<void>
}

/** Settings → Floating orb (SPEC-P6.2). */
export function OrbSection({ send = setOrbEnabled }: Props) {
  const [enabled, setEnabled] = useState(() => isOrbEnabled())
  const toggle = (next: boolean) => {
    setEnabled(next)
    saveOrbEnabled(next)
    void send(next)
  }
  return (
    <Section title="Floating orb" description="While the app window is closed or minimized, a small orb stays on top of other apps. Click it for a quick chat, double-click it to open the app.">
      <label className="flex cursor-pointer items-center gap-2 text-sm text-fg">
        <input type="checkbox" checked={enabled} onChange={(e) => toggle(e.target.checked)} />
        Show the orb when the app is hidden
      </label>
    </Section>
  )
}
