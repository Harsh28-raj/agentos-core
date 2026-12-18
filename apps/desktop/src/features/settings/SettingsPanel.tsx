import { SlidersHorizontal } from 'lucide-react'
import { useState } from 'react'

import { PageHeader } from '../../components/PageHeader'
import { Section } from '../../components/Section'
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
    <div className="workspace-page @container">
      <PageHeader icon={SlidersHorizontal} title="Settings" description="Keys, accounts, and how the app behaves on this computer." />
      {restartNeeded && <RestartBanner onRestarted={() => setRestartNeeded(false)} />}
      {isPending && <p className={ui.hint} role="status">Waiting for the assistant to start…</p>}
      {error && <p className={ui.error} role="alert">{error.message}</p>}
      <div className={data ? 'grid gap-4 @3xl:grid-cols-[minmax(0,1.45fr)_minmax(17rem,1fr)]' : 'grid gap-4'}>
        {data && (
          <div className="grid min-w-0 content-start gap-4" role="group" aria-label="Assistant settings">
            <KeysSection keys={data.keys} onRestartNeeded={needRestart} />
            <GoogleSection onRestartNeeded={needRestart} />
            <PreferencesForm key={JSON.stringify(data.effective)} effective={data.effective} onRestartNeeded={needRestart} />
          </div>
        )}
        <div className={data ? 'grid min-w-0 content-start gap-4' : 'grid min-w-0 content-start gap-4 @3xl:grid-cols-2'} role="group" aria-label="Desktop settings">
          <AppearanceSection />
          <OrbSection />
          <UpdatesSection />
          {data && <Storage dataFolder={data.data_dir} configFile={data.config_file} />}
        </div>
      </div>
    </div>
  )
}

function Storage({ dataFolder, configFile }: { dataFolder: string; configFile: string }) {
  return (
    <Section title="Storage">
      <dl className="grid gap-3">
        <div>
          <dt className="text-sm text-fg-muted">Data folder</dt>
          <dd className="selectable break-all font-mono text-xs text-fg">{dataFolder}</dd>
        </div>
        <div>
          <dt className="text-sm text-fg-muted">Settings file</dt>
          <dd className="selectable break-all font-mono text-xs text-fg">{configFile}</dd>
        </div>
      </dl>
    </Section>
  )
}
