import type { SettingValues } from 'api-client'
import { type FormEvent, useState } from 'react'

import { Section } from '../../components/Section'
import { cx, ui } from '../../components/ui'
import { FolderList } from './FolderList'
import { type SettingsChanges, useUpdateSettings } from './queries'

interface Props {
  effective: SettingValues
  onRestartNeeded: () => void
}

/** Text settings left empty go back to their default (the default model, this computer's timezone). */
const RESETTABLE: ReadonlySet<keyof SettingValues> = new Set(['groq_model', 'default_timezone'])

function saved<K extends keyof SettingValues>(key: K, value: SettingValues[K]): SettingValues[K] | null {
  return RESETTABLE.has(key) && typeof value === 'string' && value.trim() === '' ? null : value
}

/** Model, timezone, budgets, background collection and search folders; saved together. */
export function PreferencesForm({ effective, onRestartNeeded }: Props) {
  const [draft, setDraft] = useState<SettingValues>(effective)
  const mutation = useUpdateSettings()
  const set = <K extends keyof SettingValues>(key: K, value: SettingValues[K]) => setDraft((d) => ({ ...d, [key]: value }))

  const changes = (Object.keys(draft) as (keyof SettingValues)[]).reduce<SettingsChanges>((acc, key) => {
    if (JSON.stringify(draft[key]) !== JSON.stringify(effective[key])) Object.assign(acc, { [key]: saved(key, draft[key]) })
    return acc
  }, {})
  const dirty = Object.keys(changes).length > 0

  const save = (event: FormEvent) => {
    event.preventDefault()
    mutation.mutate(changes, { onSuccess: (view) => view.restart_required && onRestartNeeded() })
  }

  return (
    <form onSubmit={save} className="flex flex-col gap-4">
      <Section title="Assistant" description="Which model answers and which timezone it uses.">
        <label className={ui.label}>
          Groq model
          <input className={ui.input} value={draft.groq_model} placeholder="Empty: the default model"
                 onChange={(e) => set('groq_model', e.target.value)} />
        </label>
        <label className={ui.label}>
          Timezone
          <input
            className={ui.input}
            value={draft.default_timezone}
            placeholder="Empty: this computer's timezone"
            onChange={(e) => set('default_timezone', e.target.value)}
          />
        </label>
      </Section>

      <Section title="AI spending budgets" description="Warnings at 80% and when you go over. 0 turns a budget off.">
        <div className="grid grid-cols-2 gap-3">
          <BudgetField label="Weekly (USD)" value={draft.usage_budget_weekly_usd} onChange={(v) => set('usage_budget_weekly_usd', v)} />
          <BudgetField label="Monthly (USD)" value={draft.usage_budget_monthly_usd} onChange={(v) => set('usage_budget_monthly_usd', v)} />
        </div>
      </Section>

      <Section title="Search folders" description="Folders whose contents can be searched by meaning. File names on all drives are always searchable.">
        <FolderList folders={draft.search_folders} onChange={(folders) => set('search_folders', folders)} />
      </Section>

      <Section title="Background collection" description="Disk, memory and CPU samples every 30 seconds for the Health view. Stays on this computer.">
        <label className="flex cursor-pointer items-center gap-2 text-sm text-fg">
          <input
            type="checkbox"
            checked={draft.scheduler_enabled}
            onChange={(e) => set('scheduler_enabled', e.target.checked)}
          />
          Collect system health data
        </label>
      </Section>

      <div className="flex items-center gap-3">
        <button type="submit" className={cx(ui.button, ui.primary)} disabled={!dirty || mutation.isPending}>
          {mutation.isPending ? 'Saving…' : 'Save changes'}
        </button>
        {mutation.isSuccess && !dirty && <span className={ui.hint}>Saved.</span>}
        {mutation.error && <span className={ui.error}>{mutation.error.message}</span>}
      </div>
    </form>
  )
}

function BudgetField({ label, value, onChange }: { label: string; value: number; onChange: (value: number) => void }) {
  return (
    <label className={ui.label}>
      {label}
      <input
        type="number"
        min={0}
        step={1}
        className={ui.input}
        value={value}
        onChange={(e) => onChange(Math.max(0, Number(e.target.value) || 0))}
      />
    </label>
  )
}
