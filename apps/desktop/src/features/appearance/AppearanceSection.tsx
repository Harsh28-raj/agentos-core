/* Settings controls for the local startup presentation. */
import { useState } from 'react'
import { Section } from '../../components/Section'
import { readAppearance, saveAppearance, type AppearancePreferences } from './preferences'

export function AppearanceSection() {
  const [preferences, setPreferences] = useState(readAppearance)
  function setPreference(key: keyof AppearancePreferences, value: boolean) {
    const next = { ...preferences, [key]: value }
    setPreferences(next)
    saveAppearance(next)
  }
  return (
    <Section title="Appearance" description="Choose your startup experience. Changes apply the next time you open the app.">
      <label className="flex cursor-pointer items-center gap-3"><input type="checkbox" checked={preferences.splash} onChange={(event) => setPreference('splash', event.target.checked)} /> Show startup intro</label>
      <label className="flex cursor-pointer items-center gap-3"><input type="checkbox" checked={preferences.sound} onChange={(event) => setPreference('sound', event.target.checked)} /> Play startup sound</label>
      <p className="text-sm text-fg-muted">Reduced motion disables the intro animation and sound.</p>
    </Section>
  )
}
