import type { KeyStatus, SettingValues } from 'api-client'
import { SlidersHorizontal } from 'lucide-react'
import { useState } from 'react'

import { formatUsd } from 'shared/format'

import { PageHeader } from '../../components/PageHeader'
import { ProgressRing } from '../../components/ProgressRing'
import { Section } from '../../components/Section'
import { StatTile } from '../../components/StatTile'
import { ui } from '../../components/ui'
import { WorkspacePage } from '../../components/WorkspacePage'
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
    <WorkspacePage className="@container">
      <PageHeader icon={SlidersHorizontal} title="Settings" description="Keys, accounts, and how the app behaves on this computer."
                  stats={data && <SettingsStats keys={data.keys} effective={data.effective} />} />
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
    </WorkspacePage>
  )
}

function SettingsStats({ keys, effective }: { keys: Record<string, KeyStatus>; effective: SettingValues }) {
  const statuses = Object.values(keys)
  const saved = statuses.filter((status) => status === 'set').length
  const budget = effective.usage_budget_weekly_usd
  return (
    <>
      <StatTile label="AI keys" value={`${saved} of ${statuses.length}`} hint="saved in the keychain" tone={saved ? 'good' : 'warning'}
                visual={<ProgressRing percent={statuses.length ? (saved / statuses.length) * 100 : 0} />} />
      <StatTile label="Model" value={effective.groq_model} hint="answers in Chat" />
      <StatTile label="Time zone" value={effective.default_timezone} hint="for the brief and calendar" />
      <StatTile label="Weekly budget" value={budget > 0 ? formatUsd(budget) : 'Off'} hint="AI spending warning" />
    </>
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
