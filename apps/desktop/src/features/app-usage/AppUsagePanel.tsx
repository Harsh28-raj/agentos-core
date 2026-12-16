import type { AppUsageSummary } from 'api-client'
import { useState } from 'react'
import { formatDuration } from 'shared/format'

import { Section } from '../../components/Section'
import { cx, ui } from '../../components/ui'
import { useAppUsage } from './queries'

const PERIODS = [
  { id: 'day', label: 'Today' },
  { id: 'week', label: 'Last 7 days' },
] as const

/** Screen time (SPEC-P6.4): total, the apps used most, time per day. */
export function AppUsagePanel() {
  const [period, setPeriod] = useState<'day' | 'week'>('day')
  const { data, error, isPending } = useAppUsage(period)
  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-4 p-8">
      <h1 className="font-display text-2xl font-semibold">Screen time</h1>
      <div role="tablist" aria-label="Period" className="flex gap-2">
        {PERIODS.map((p) => (
          <button key={p.id} type="button" role="tab" aria-selected={period === p.id}
                  className={cx(ui.button, period === p.id ? ui.primary : ui.secondary)} onClick={() => setPeriod(p.id)}>
            {p.label}
          </button>
        ))}
      </div>
      {isPending && <p className={ui.hint}>Waiting for the assistant to start…</p>}
      {error && <p className={ui.error}>{error.message}</p>}
      {data && <SummaryView summary={data} />}
      <p className={ui.hint}>Only app names and times are kept on this computer, for 30 days. Window titles are never stored.</p>
    </div>
  )
}

function SummaryView({ summary }: { summary: AppUsageSummary }) {
  if (!summary.available) return <p className={ui.hint}>{summary.reason}</p>
  const maxDay = Math.max(1, ...summary.days.map((d) => d.seconds))
  return (
    <>
      <p className="font-display text-3xl font-semibold tabular-nums" role="status" aria-label="Screen time">
        {formatDuration(summary.screen_time_s)}
      </p>
      {summary.apps.length === 0 ? (
        <p className={ui.hint}>Nothing recorded yet.</p>
      ) : (
        <Section title="Apps">
          <ul className="flex flex-col gap-2" aria-label="Apps">
            {summary.apps.map((app) => (
              <li key={app.app} className="flex flex-col gap-1">
                <div className="flex justify-between text-sm">
                  <span className="selectable font-medium">{app.app}</span>
                  <span className="tabular-nums text-fg-muted">{formatDuration(app.seconds)}</span>
                </div>
                <div className="h-1.5 rounded-full bg-subtle">
                  <div className="h-full rounded-full bg-accent" style={{ width: `${Math.round(app.share * 100)}%` }} />
                </div>
              </li>
            ))}
          </ul>
        </Section>
      )}
      {summary.days.length > 1 && (
        <Section title="Per day">
          <ul className="flex h-32 items-end gap-2" aria-label="Per day">
            {summary.days.map((day) => (
              <li key={day.date} className="flex h-full flex-1 flex-col items-center gap-1" title={formatDuration(day.seconds)}>
                {/* the bar's % height needs a parent with a real height: the column's area above the day name */}
                <div className="flex min-h-0 w-full flex-1 items-end">
                  <div className="w-full rounded-sm bg-accent" data-testid="day-bar"
                       style={{ height: `${Math.round((day.seconds / maxDay) * 100)}%` }} />
                </div>
                <span className="text-xs text-fg-subtle">
                  {new Date(`${day.date}T00:00:00`).toLocaleDateString(undefined, { weekday: 'short' })}
                </span>
              </li>
            ))}
          </ul>
        </Section>
      )}
    </>
  )
}
