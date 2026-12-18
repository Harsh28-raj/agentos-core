/* Compact dashboard previews of the Brief, Calendar and Health panels (SPEC-P1.10c). */
import type { BriefStatus, HealthStatus, MorningBrief } from 'api-client'
import type { LucideIcon } from 'lucide-react'
import { Activity, BatteryCharging, CalendarClock, ChevronRight, Clock3, HardDrive, Mail, MemoryStick, Radar } from 'lucide-react'

import { useApi } from '../../lib/api/useApi'
import { useNavigate } from '../../lib/navigation/useNavigate'
import { useBrief } from '../brief/queries'
import { useAgenda } from '../calendar/queries'
import { useHealthReport } from '../health/queries'
import { WidgetBadge } from './WidgetBadge'

/** HH:MM as sent: the backend already uses the user's timezone. */
const clock = (iso: string) => iso.slice(11, 16)

/** Informational only. The shell and Settings own connection and recovery actions. */
function useSummaryStatus(error: Error | null) {
  const { status, client } = useApi()
  if (status?.state === 'starting' || status?.state === 'restarting') return 'Connecting to the assistant…'
  if (!client) return 'Assistant offline'
  return error ? 'Temporarily unavailable' : 'Loading…'
}

const BRIEF_STATES: Record<Exclude<BriefStatus, 'ok'>, string> = {
  pending: 'Loading…',
  not_connected: 'Google account required',
  unavailable: 'Temporarily unavailable',
}

function nextEvent({ sections: { calendar }, generated_at }: MorningBrief): string {
  if (calendar.status !== 'ok') return BRIEF_STATES[calendar.status]
  const next = calendar.events.find(({ all_day, end }) => !all_day && Date.parse(end) > Date.parse(generated_at))
  return next ? `${next.title} at ${clock(next.start)}` : 'Nothing left today'
}

function mailSummary({ sections: { mail } }: MorningBrief): string {
  return mail.status === 'ok' ? `${mail.counts.important ?? 0} important of ${mail.total}` : BRIEF_STATES[mail.status]
}

function followUps({ sections: { watches } }: MorningBrief): string {
  return watches.status === 'ok' ? `${watches.followup_due.length} due` : BRIEF_STATES[watches.status]
}

function computerState({ sections: { health } }: MorningBrief): string {
  return health.status === 'ok' ? (health.warnings[0]?.title ?? 'On track') : BRIEF_STATES[health.status]
}

interface BriefRow {
  readonly title: string
  readonly panel: string
  readonly Icon: LucideIcon
  readonly detail: (brief: MorningBrief) => string
}

const BRIEF_ROWS: readonly BriefRow[] = [
  { title: 'Next event', panel: 'calendar', Icon: CalendarClock, detail: nextEvent },
  { title: 'Mail summary', panel: 'mail', Icon: Mail, detail: mailSummary },
  { title: 'Follow-ups', panel: 'watches', Icon: Radar, detail: followUps },
  { title: 'Computer', panel: 'health', Icon: Activity, detail: computerState },
]

const BADGE_DATE = new Intl.DateTimeFormat('en', { weekday: 'short', month: 'short', day: 'numeric' })

export function BriefBadge() {
  const date = useBrief().data?.date
  return date ? <WidgetBadge>{BADGE_DATE.format(new Date(`${date}T00:00`))}</WidgetBadge> : null
}

export function TodayBriefSummary() {
  const { data, error } = useBrief()
  const status = useSummaryStatus(error)
  const navigate = useNavigate()
  return (
    <ul className="command-rows" aria-label="Brief highlights">
      {BRIEF_ROWS.map(({ title, panel, Icon, detail }) => (
        <li key={title}>
          <button type="button" onClick={() => navigate(panel)}>
            <Icon aria-hidden className="command-row-icon" />
            <span className="command-row-copy"><strong>{title}</strong><small>{data ? detail(data) : status}</small></span>
            <ChevronRight aria-hidden className="command-row-arrow" />
          </button>
        </li>
      ))}
    </ul>
  )
}

const MAX_CALENDAR_ROWS = 4

export function CalendarBadge() {
  return <WidgetBadge>Today</WidgetBadge>
}

export function CalendarSummary() {
  const { data, error } = useAgenda('today')
  const status = useSummaryStatus(error)
  const navigate = useNavigate()

  if (!data) return <CalendarEmpty message={status} />
  if (!data.connected) return <CalendarEmpty message="Google Calendar is disconnected" onConnect={() => navigate('settings')} />
  if (!data.events.length) return <CalendarEmpty message="Nothing scheduled today" />

  return (
    <ul className="command-events" aria-label="Today's events">
      {data.events.slice(0, MAX_CALENDAR_ROWS).map((event, index) => (
        <li key={`${event.start}-${event.title}-${index}`}>
          <time dateTime={event.start}>{event.all_day ? 'All day' : clock(event.start)}</time>
          <span title={event.title}>{event.title}</span>
        </li>
      ))}
    </ul>
  )
}

function CalendarEmpty({ message, onConnect }: { readonly message: string; readonly onConnect?: () => void }) {
  return (
    <div className="command-empty">
      <Clock3 aria-hidden />
      <p>{message}</p>
      {onConnect && <button type="button" onClick={onConnect}>Open Google settings</button>}
    </div>
  )
}

const HEALTH_STATES: Record<HealthStatus, { label: string; tone?: 'good' | 'warning' }> = {
  ok: { label: 'All good', tone: 'good' },
  info: { label: 'All good', tone: 'good' },
  warning: { label: 'Needs attention', tone: 'warning' },
  critical: { label: 'Needs attention now', tone: 'warning' },
  unknown: { label: 'Measuring' },
}

export function HealthBadge() {
  const { data } = useHealthReport()
  if (!data) return null
  const { label, tone } = HEALTH_STATES[data.status]
  return <WidgetBadge tone={tone}>{label}</WidgetBadge>
}

export function SystemHealthSummary() {
  const { data, error } = useHealthReport()
  const status = useSummaryStatus(error)
  const metrics = data?.metrics
  const drive = metrics?.disks[0]

  return (
    <div className="command-health">
      <CpuGauge percent={metrics?.cpu_percent} />
      <div className="command-health-details">
        {!data && <p>{status}</p>}
        <ul aria-label="System measurements">
          <HealthMeter icon={MemoryStick} label="Memory" percent={metrics?.ram_percent} />
          {(!metrics || drive) && <HealthMeter icon={HardDrive} label="Drive" percent={drive?.percent} />}
          {metrics?.battery_percent != null && <HealthMeter icon={BatteryCharging} label="Battery" percent={metrics.battery_percent} />}
        </ul>
      </div>
    </div>
  )
}

const clampPercent = (percent?: number) =>
  percent === undefined ? undefined : Math.round(Math.max(0, Math.min(100, percent)))
const percentText = (value?: number) => (value === undefined ? '—' : `${value}%`)

/** Meter semantics only when there is a measurement: an unknown value is not zero. */
const meterProps = (label: string, value?: number) =>
  value === undefined
    ? {}
    : { role: 'meter', 'aria-label': label, 'aria-valuenow': value, 'aria-valuemin': 0, 'aria-valuemax': 100 }

function CpuGauge({ percent }: { readonly percent?: number }) {
  const value = clampPercent(percent)
  return (
    <div className="command-gauge" {...meterProps('CPU', value)}>
      <svg aria-hidden="true" viewBox="0 0 100 100">
        <defs>
          <linearGradient id="command-gauge-light" x1="0" y1="0" x2="1" y2="1">
            <stop stopColor="#8A6BFF" />
            <stop offset="0.45" stopColor="#3FE3FF" />
            <stop offset="1" stopColor="#7DF5FF" />
          </linearGradient>
        </defs>
        <circle cx="50" cy="50" r="43" />
        {!!value && (
          <circle className="command-gauge-value" cx="50" cy="50" r="43" pathLength="100" strokeDasharray={`${value} 100`} />
        )}
      </svg>
      <strong>{percentText(value)}</strong>
      <span>CPU</span>
    </div>
  )
}

interface MeterProps {
  readonly icon: LucideIcon
  readonly label: string
  readonly percent?: number
}

function HealthMeter({ icon: Icon, label, percent }: MeterProps) {
  const value = clampPercent(percent)
  return (
    <li>
      <Icon aria-hidden />
      <span>{label}</span>
      <span className="command-meter" {...meterProps(label, value)}><i style={{ width: `${value ?? 0}%` }} /></span>
      <span className="command-meter-value">{percentText(value)}</span>
    </li>
  )
}
