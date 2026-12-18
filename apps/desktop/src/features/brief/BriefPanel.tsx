/* The morning overview and links to its source screens (SPEC-P6.5, SPEC-P1.10d). */
import type { MorningBrief } from 'api-client'
import { ArrowUpRight, Sunrise } from 'lucide-react'
import type { ReactNode } from 'react'
import { formatDuration, formatUsd } from 'shared/format'

import { PageHeader } from '../../components/PageHeader'
import { Section } from '../../components/Section'
import { StatTile } from '../../components/StatTile'
import { cx, ui } from '../../components/ui'
import { WorkspacePage } from '../../components/WorkspacePage'
import { useNavigate } from '../../lib/navigation/useNavigate'
import { useBrief, useBriefSummary } from './queries'

type Sections = MorningBrief['sections']

const NOT_OK: Record<string, string> = {
  pending: 'Loading…',
  not_connected: 'Google is not connected. Connect it in Settings → Google.',
  unavailable: 'Not available right now.',
}

/** "HH:MM" from an ISO time with offset (the backend sends the user's timezone). */
const clock = (iso: string) => iso.slice(11, 16)

/** The day at a glance (SPEC-P6.5): the card from cache first, then the written summary streams in. */
export function BriefPanel() {
  const { data, error, isPending } = useBrief()
  const { text, state } = useBriefSummary(Boolean(data?.complete))
  return (
    <WorkspacePage>
      <PageHeader icon={Sunrise} title="Brief" description="Your meetings, important mail, and follow-ups for the day."
                  stats={data && <BriefStats sections={data.sections} />} />
      {isPending && <Section title="Summary"><p className={ui.hint}>Waiting for the assistant to start…</p></Section>}
      {error && <p className={ui.error}>{error.message}</p>}
      {data && (
        <>
          <Section title="Summary">
            {text && <p className="selectable max-w-prose whitespace-pre-line text-base leading-relaxed text-fg" aria-live="polite">{text}</p>}
            {!text && state.status !== 'error' && <p className={ui.hint}>Writing your summary…</p>}
            {state.status === 'error' && <p className={ui.hint}>{state.message}</p>}
          </Section>
          <CardSections sections={data.sections} />
        </>
      )}
    </WorkspacePage>
  )
}

/** The day in four numbers; a section that is not ready shows a dash. */
function BriefStats({ sections }: { sections: Sections }) {
  const { calendar, mail, watches, usage } = sections
  const updates = watches.status === 'ok' ? watches.replies.length + watches.followup_due.length : undefined
  return (
    <>
      <StatTile label="Meetings" value={calendar.status === 'ok' ? calendar.events.length : '—'}
                hint={calendar.status === 'ok' && calendar.next_free ? `Free at ${clock(calendar.next_free.start)}` : 'today'} />
      <StatTile label="Important" value={mail.status === 'ok' ? (mail.counts.important ?? 0) : '—'}
                hint={mail.status === 'ok' ? `of ${mail.total} in the last day` : 'mail'} />
      <StatTile label="Watch news" value={updates ?? '—'} hint="replies and follow-ups"
                tone={updates ? 'warning' : undefined} />
      <StatTile label="AI today" value={usage.status === 'ok' ? formatUsd(usage.today_usd) : '—'}
                hint={usage.status === 'ok' ? `${usage.today_requests} requests` : 'spend'}
                tone={usage.status === 'ok' && usage.budget_status === 'over' ? 'danger' : undefined} />
    </>
  )
}

function CardSections({ sections }: { sections: Sections }) {
  return (
    <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,17rem),1fr))] gap-4">
      <Part title="Today" destination="calendar" action="Open Calendar" section={sections.calendar}>{(s) => <Calendar data={s} />}</Part>
      <Part title="Mail" destination="mail" action="Open Mail" section={sections.mail}>{(s) => <Mail data={s} />}</Part>
      <Part title="Watches" destination="watches" action="Open Watches" section={sections.watches}>{(s) => <Watches data={s} />}</Part>
      <Part title="AI spend" destination="usage" action="Open AI Usage" section={sections.usage}>{(s) => <Usage data={s} />}</Part>
      <Part title="Computer" destination="health" action="Open Health" section={sections.health}>{(s) => <Health data={s} />}</Part>
    </div>
  )
}

type Ok<K extends keyof Sections> = Extract<Sections[K], { status: 'ok' }>

function Part<T extends { status: string }>({ title, section, children, destination, action }: {
  title: string
  section: T
  destination: string
  action: string
  children: (ok: Extract<T, { status: 'ok' }>) => ReactNode
}) {
  const navigate = useNavigate()
  return (
    <Section title={title}>
      {section.status === 'ok' ? children(section as Extract<T, { status: 'ok' }>) : <p className={ui.hint}>{NOT_OK[section.status]}</p>}
      <button type="button" className={cx(ui.button, ui.secondary, 'mt-auto self-start')} onClick={() => navigate(destination)}>
        {action} <ArrowUpRight aria-hidden className="size-3.5" />
      </button>
    </Section>
  )
}

function Calendar({ data }: { data: Ok<'calendar'> }) {
  return (
    <>
      {data.events.length === 0 ? (
        <p className={ui.hint}>No meetings today.</p>
      ) : (
        <ul className="flex flex-col gap-1 text-sm" aria-label="Meetings">
          {data.events.map((e) => (
            <li key={`${e.start}-${e.title}`} className="flex gap-3">
              <span className="w-24 shrink-0 tabular-nums text-fg-muted">{e.all_day ? 'All day' : `${clock(e.start)}–${clock(e.end)}`}</span>
              <span className="truncate">{e.title}</span>
            </li>
          ))}
        </ul>
      )}
      {data.next_free && (
        <p className={ui.hint}>{`Next free: ${clock(data.next_free.start)} for ${formatDuration(data.next_free.minutes * 60)}`}</p>
      )}
    </>
  )
}

function Mail({ data }: { data: Ok<'mail'> }) {
  return (
    <>
      <p className="text-sm text-fg-muted">{`${data.total} in the last day · ${data.counts.important ?? 0} important`}</p>
      {data.important.length > 0 && (
        <ul className="flex flex-col gap-1 text-sm" aria-label="Important mail">
          {data.important.map((m) => (
            <li key={`${m.sender}-${m.subject}`} className="selectable truncate">
              <span className="font-medium">{m.subject}</span> <span className="text-fg-muted">· {m.sender}</span>
            </li>
          ))}
        </ul>
      )}
    </>
  )
}

function Watches({ data }: { data: Ok<'watches'> }) {
  if (data.replies.length === 0 && data.followup_due.length === 0) return <p className={ui.hint}>Nothing new.</p>
  return (
    <ul className="flex flex-col gap-1 text-sm" aria-label="Watches news">
      {data.replies.map((r) => (
        <li key={`r${r.id}`} className={cx(r.category === 'interview' && 'font-semibold text-accent')}>
          {`${r.label}: ${r.category === 'interview' ? 'interview invite' : r.category === 'other' ? 'replied' : r.category}`}
        </li>
      ))}
      {data.followup_due.map((w) => <li key={`f${w.id}`}>{`${w.label}: no reply in 7 days`}</li>)}
    </ul>
  )
}

function Usage({ data }: { data: Ok<'usage'> }) {
  return (
    <p className="text-sm">
      {`Today ${formatUsd(data.today_usd)} (${data.today_requests} requests) · this week ${formatUsd(data.week_usd)}`}
      {data.budget_status && data.budget_status !== 'ok' && (
        <span className={cx('ml-2 font-semibold', data.budget_status === 'over' ? 'text-danger' : 'text-warning')}>
          {data.budget_status === 'over' ? 'Over budget' : 'Near budget'}
        </span>
      )}
    </p>
  )
}

function Health({ data }: { data: Ok<'health'> }) {
  if (data.warnings.length === 0) return <p className="text-sm text-fg-muted">All good.</p>
  return (
    <ul className="flex flex-col gap-1 text-sm" aria-label="Warnings">
      {data.warnings.map((w) => (
        <li key={w.title} className={cx(w.severity === 'critical' ? 'text-danger' : 'text-warning')}>{w.title}</li>
      ))}
    </ul>
  )
}
