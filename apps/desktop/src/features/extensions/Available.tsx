import type { RegistryEntry } from 'api-client'
import { useState } from 'react'

import { Section } from '../../components/Section'
import { cx, ui } from '../../components/ui'
import { InstallPrompt } from './InstallPrompt'
import { useRegistry } from './queries'

/** Extensions the registry offers that are not installed yet, or have an update (SPEC-P3.3 / P3.5). */
export function Available() {
  const { data, error, isPending } = useRegistry()
  const offers = data?.entries.filter((e) => !e.builtin && (!e.installed_version || e.update_available)) ?? []
  return (
    <Section title="Available" description="Signed extensions from the registry.">
      {isPending && <p className={ui.hint}>Reading the registry…</p>}
      {error && <p className={ui.error}>{error.message}</p>}
      {data && !data.available && <p className={ui.hint}>{data.reason}</p>}
      {data?.available && offers.length === 0 && <p className={ui.hint}>Nothing new to install.</p>}
      {offers.map((entry) => <Offer key={entry.id} entry={entry} />)}
    </Section>
  )
}

function Offer({ entry }: { entry: RegistryEntry }) {
  const [reviewing, setReviewing] = useState(false)
  return (
    <article aria-label={entry.name} className="workspace-row flex min-w-0 flex-col gap-2 rounded-lg border border-line bg-canvas/25 p-3">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex flex-col gap-0.5">
          <h3 className="flex flex-wrap items-center gap-2 font-medium">
            {entry.name}
            <span className={ui.hint}>v{entry.version}</span>
            {entry.full_trust && <span className="rounded-sm bg-danger/10 px-1.5 py-0.5 text-xs text-danger">Full trust</span>}
          </h3>
          <p className="text-sm text-fg-muted">{entry.description || `By ${entry.publisher}`}</p>
        </div>
        {!reviewing && (
          <button type="button" className={cx(ui.button, ui.secondary)} onClick={() => setReviewing(true)}>
            {entry.installed_version ? 'Update' : 'Install'}
          </button>
        )}
      </header>
      {reviewing && <InstallPrompt entry={entry} onDone={() => setReviewing(false)} />}
    </article>
  )
}
