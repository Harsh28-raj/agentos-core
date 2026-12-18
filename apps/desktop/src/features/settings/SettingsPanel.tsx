import { useState } from 'react'

import { ui } from '../../components/ui'
import { AppearanceSection } from '../appearance/AppearanceSection'
import { OrbSection } from '../orb/OrbSection'
import { GoogleSection } from './GoogleSection'
import { KeysSection } from './KeysSection'
import { PreferencesForm } from './PreferencesForm'
import { useSettings } from './queries'
import { RestartBanner } from './RestartBanner'
import { UpdatesSection } from './UpdatesSection'

/** Desktop settings (SPEC-P1.6): keys, Google, preferences, where data lives, the floating orb (SPEC-P6.2), updates
 *  (SPEC-P7.1). */
export function SettingsPanel() {
  const { data, error, isPending } = useSettings()
  const [restartNeeded, setRestartNeeded] = useState(false)
  const needRestart = () => setRestartNeeded(true)

  return (
    <div className="mx-auto flex max-w-2xl flex-col gap-4 p-8">
      <h1 className="font-display text-2xl font-semibold">Settings</h1>
      {restartNeeded && <RestartBanner onRestarted={() => setRestartNeeded(false)} />}
      {isPending && <p className={ui.hint}>Waiting for the assistant to start…</p>}
      {error && <p className={ui.error}>{error.message}</p>}
      {data && (
        <>
          <KeysSection keys={data.keys} onRestartNeeded={needRestart} />
          <GoogleSection onRestartNeeded={needRestart} />
          <PreferencesForm key={JSON.stringify(data.effective)} effective={data.effective} onRestartNeeded={needRestart} />
          <p className={ui.hint}>
            Data folder: <span className="selectable font-mono">{data.data_dir}</span>
            <br />
            Settings file: <span className="selectable font-mono">{data.config_file}</span>
          </p>
        </>
      )}
      <AppearanceSection />
      <OrbSection />
      <UpdatesSection />
    </div>
  )
}
