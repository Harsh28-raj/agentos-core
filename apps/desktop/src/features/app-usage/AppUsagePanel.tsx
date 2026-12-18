import type { AppUsageSummary } from 'api-client'
import { AppWindow, Hourglass } from 'lucide-react'
import { useState } from 'react'
import { formatDuration } from 'shared/format'

import { EmptyState } from '../../components/EmptyState'
import { PageHeader } from '../../components/PageHeader'
import { Section } from '../../components/Section'
import { StatTile } from '../../components/StatTile'
import { cx, ui } from '../../components/ui'
import { WorkspacePage } from '../../components/WorkspacePage'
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
    <WorkspacePage className="@container">
      <PageHeader icon={Hourglass} title="Screen time" description="Which apps you used and for how long."
                  stats={data?.available && <ScreenStats summary={data} />}>
        <div role="tablist" aria-label="Period" className="flex flex-wrap gap-2">
          {PERIODS.map((option) => (
            <button key={option.id} type="button" role="tab" aria-selected={period === option.id}
                    className={cx(ui.button, period === option.id ? ui.primary : ui.secondary)}
                    onClick={() => setPeriod(option.id)}>
              {option.label}
            </button>
          ))}
        </div>
      </PageHeader>
      {isPending && <p className={ui.hint} role="status">Waiting for the assistant to start…</p>}
      {error && <p className={ui.error} role="alert">{error.message}</p>}
      {data && <SummaryView key={period} summary={data} />}
      <p className={ui.hint}>Only app names and times are kept on this computer, for 30 days. Window titles are never stored.</p>
    </WorkspacePage>
  )
}

const dayDate = (date: string) => new Date(`${date}T00:00:00`)
const weekday = (date: string) => dayDate(date).toLocaleDateString(undefined, { weekday: 'long' })

/** The total is the page's live figure; then the app count, the top app and, over a week, the busiest day. */
function ScreenStats({ summary }: { summary: AppUsageSummary }) {
  const [top] = summary.apps
  const busiest = summary.days.length > 1
    ? summary.days.reduce((most, day) => (day.seconds > most.seconds ? day : most))
    : undefined
  return (
    <>
      <StatTile label="Screen time" value={formatDuration(summary.screen_time_s)} announce
                hint={summary.period === 'day' ? 'today' : 'last 7 days'} />
      <StatTile label="Apps used" value={summary.apps.length} hint="with time recorded" />
      <StatTile label="Top app" value={top?.app ?? '—'} hint={top ? `${Math.round(top.share * 100)}% of the time` : 'nothing yet'} />
      {busiest && <StatTile label="Busiest day" value={weekday(busiest.date)} hint={formatDuration(busiest.seconds)} />}
    </>
  )
}

function SummaryView({ summary }: { summary: AppUsageSummary }) {
  if (!summary.available) return (
    <Section title="Screen time">
      <EmptyState icon={Hourglass} title="Nothing is being recorded">{summary.reason}</EmptyState>
    </Section>
  )
  return (
    <>
      <div className={summary.days.length > 1 ? 'grid items-start gap-4 @3xl:grid-cols-2' : 'grid gap-4'}>
        <AppList apps={summary.apps} />
        {summary.days.length > 1 && <DayChart days={summary.days} />}
      </div>
    </>
  )
}

function AppList({ apps }: { apps: AppUsageSummary['apps'] }) {
  return (
    <Section title="Apps">
      {apps.length === 0 ? <EmptyState icon={AppWindow} title="Nothing recorded yet.">Use your computer for a while and check back.</EmptyState> : (
        <ul className="flex min-w-0 flex-col gap-3" aria-label="Apps">
          {apps.map((app) => (
            <li key={app.app} className="workspace-row flex min-w-0 flex-col gap-1.5 rounded-lg border border-line bg-canvas/25 p-2.5">
              <div className="flex justify-between gap-2 text-sm">
                <span className="selectable min-w-0 truncate font-medium" title={app.app}>{app.app}</span>
                <span className="shrink-0 tabular-nums text-fg-muted">{formatDuration(app.seconds)}</span>
              </div>
              <div className="h-1.5 rounded-full bg-subtle" aria-hidden>
                <div className="h-full rounded-full bg-linear-to-r from-accent/60 to-accent"
                     style={{ width: `${Math.round(app.share * 100)}%` }} />
              </div>
            </li>
          ))}
        </ul>
      )}
    </Section>
  )
}

const fullDate = (date: string) => dayDate(date).toLocaleDateString(undefined, { weekday: 'long', month: 'short', day: 'numeric' })

function DayChart({ days }: { days: AppUsageSummary['days'] }) {
  const [selectedDay, setSelectedDay] = useState<string | null>(null)
  const maxDay = Math.max(1, ...days.map((day) => day.seconds))
  const selection = days.find((day) => day.date === selectedDay)
  return (
    <Section title="Per day">
      <ul className="flex h-36 items-end gap-2" aria-label="Per day">
        {days.map((day) => (
          <li key={day.date} className="relative flex h-full min-w-0 flex-1 flex-col items-center gap-1">
            {/* The column sets the absolute height used by each bar's percentage. */}
            <div className="flex min-h-0 w-full flex-1 items-end rounded-t-md bg-subtle/45" aria-hidden>
              <div className={cx('w-full rounded-sm bg-linear-to-t from-accent/30 to-accent',
                                 selectedDay === day.date && 'ring-2 ring-accent-text')}
                   data-testid="day-bar" style={{ height: `${Math.round((day.seconds / maxDay) * 100)}%` }} />
            </div>
            <span className="truncate text-xs text-fg-subtle" aria-hidden>
              {dayDate(day.date).toLocaleDateString(undefined, { weekday: 'short' })}
            </span>
            <button type="button" aria-label={`${fullDate(day.date)}: ${formatDuration(day.seconds)}`}
                    aria-pressed={selectedDay === day.date}
                    className="absolute inset-0 cursor-pointer rounded-md hover:bg-accent/10"
                    onClick={() => setSelectedDay(day.date)} />
          </li>
        ))}
      </ul>
      <p className="min-h-5 text-sm text-fg-muted" aria-live="polite">
        {selection && `${fullDate(selection.date)} · ${formatDuration(selection.seconds)}`}
      </p>
    </Section>
  )
}
