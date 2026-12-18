/* Calendar day navigation, agenda timeline and free time (SPEC-P5.4a, SPEC-P1.10d). */
import type { AgendaEvent, CalendarAgenda, FreeSlot } from 'api-client'
import { CalendarDays, MessageSquare } from 'lucide-react'
import { useId, useState } from 'react'
import { formatDuration } from 'shared/format'

import { EmptyState } from '../../components/EmptyState'
import { PageHeader } from '../../components/PageHeader'
import { Section } from '../../components/Section'
import { StatTile } from '../../components/StatTile'
import { cx, ui } from '../../components/ui'
import { WorkspacePage } from '../../components/WorkspacePage'
import { setChatDraft } from '../../lib/chatDraft'
import { useNavigate } from '../../lib/navigation/useNavigate'
import { useNow } from '../../lib/useNow'
import { ConnectGoogleCard } from '../settings/ConnectGoogleCard'
import { freeMinutes, nextEvent } from './agendaStats'
import { type AgendaDay, useAgenda } from './queries'

const DAYS = [
  { id: 'today', label: 'Today' },
  { id: 'tomorrow', label: 'Tomorrow' },
] as const

/** The backend sends ISO times in the user's timezone. */
const clock = (iso: string) => iso.slice(11, 16)

/** The countdown moves in whole minutes, so twice a minute is enough. */
const COUNTDOWN_TICK_MS = 30_000
const ASK_WEEK = "What's on my calendar this week?"

export function CalendarPanel() {
  const [day, setDay] = useState<AgendaDay>('today')
  const { data, error, isPending } = useAgenda(day)
  const agendaId = useId()
  return (
    <WorkspacePage>
      <PageHeader icon={CalendarDays} title="Calendar" description="See what’s booked and when you’re free."
                  stats={data?.connected && <AgendaStats agenda={data} />}>
        <div role="tablist" aria-label="Day" className="flex gap-1 rounded-lg border border-line-strong bg-canvas/65 p-1">
          {DAYS.map((d) => (
            <button key={d.id} type="button" role="tab" aria-selected={day === d.id} aria-controls={agendaId}
                    className={cx(ui.button, day === d.id ? ui.primary : ui.secondary)} onClick={() => setDay(d.id)}>
              {d.label}
            </button>
          ))}
        </div>
      </PageHeader>
      <div id={agendaId} role="tabpanel" aria-label={day === 'today' ? 'Today' : 'Tomorrow'}>
        {isPending && <Section title="Agenda"><p className={ui.hint}>Waiting for the assistant to start…</p></Section>}
        {error && <p className={ui.error}>{error.message}</p>}
        {data && <AgendaView agenda={data} />}
      </div>
    </WorkspacePage>
  )
}

function AgendaStats({ agenda }: { agenda: CalendarAgenda }) {
  const now = useNow(COUNTDOWN_TICK_MS)
  const next = nextEvent(agenda.events, now)
  const free = freeMinutes(agenda.free)
  let countdown = { value: 'Clear', hint: 'Nothing else timed' }
  if (next.kind === 'now') countdown = { value: 'Now', hint: next.event.title }
  if (next.kind === 'upcoming') countdown = { value: `in ${formatDuration(next.inSeconds)}`, hint: next.event.title }
  return (
    <>
      <StatTile label="Next event" value={countdown.value} hint={countdown.hint} tone={next.kind === 'now' ? 'warning' : undefined} />
      <StatTile label="Events" value={agenda.events.length} hint="on this day" />
      <StatTile label="Free time" value={free ? formatDuration(free * 60) : 'None'}
                hint={`${agenda.free.length} ${agenda.free.length === 1 ? 'slot' : 'slots'} in working hours`}
                tone={free ? 'good' : undefined} />
    </>
  )
}

function AgendaView({ agenda }: { agenda: CalendarAgenda }) {
  const navigate = useNavigate()
  if (!agenda.connected) return <ConnectGoogleCard service="Google Calendar" icon={CalendarDays} invitation="Connect your calendar" />
  const askWeek = () => {
    setChatDraft(ASK_WEEK)
    navigate('chat')
  }
  return (
    <div className="@container">
      <div className="grid items-start gap-4 @min-[40rem]:grid-cols-[minmax(0,1.55fr)_minmax(0,1fr)]">
        <Section title="Events">
          {agenda.events.length === 0 ? (
            <EmptyState icon={CalendarDays} title="Nothing scheduled."
                        actions={<button type="button" className={cx(ui.button, ui.secondary)} onClick={askWeek}>
                          <MessageSquare aria-hidden className="size-4" /> Ask about your week
                        </button>}>
              The whole day is yours.
            </EmptyState>
          ) : (
            <ul className="flex flex-col gap-3" aria-label="Events">
              {agenda.events.map((event) => <EventRow key={`${event.start}-${event.title}`} event={event} />)}
            </ul>
          )}
        </Section>
        <Section title="Free" description="Between 09:00 and 18:00, at least 30 minutes.">
          {agenda.free.length === 0 ? (
            <p className={ui.hint}>No free time left in working hours.</p>
          ) : (
            <ul className="flex flex-col gap-2" aria-label="Free slots">
              {agenda.free.map((slot) => <FreeRow key={slot.start} slot={slot} />)}
            </ul>
          )}
        </Section>
      </div>
    </div>
  )
}

function EventRow({ event }: { event: AgendaEvent }) {
  return (
    <li className="workspace-row relative grid gap-1.5 rounded-lg border border-line bg-surface/55 py-3 pr-3 pl-5 text-sm before:absolute before:inset-y-3 before:left-0 before:w-0.5 before:rounded-full before:bg-accent/75">
      <span className="font-mono text-xs tabular-nums text-accent-text">
        {event.all_day ? 'All day' : `${clock(event.start)}–${clock(event.end)}`}
      </span>
      <span className="selectable flex flex-col">
        <span className="break-words font-medium text-fg">{event.title}</span>
        {event.location && <span className="text-xs text-fg-muted">{event.location}</span>}
      </span>
    </li>
  )
}

function FreeRow({ slot }: { slot: FreeSlot }) {
  return (
    <li className="workspace-row flex flex-wrap justify-between gap-2 rounded-lg border border-line bg-surface/55 px-3 py-2 text-sm">
      <span className="font-mono text-xs tabular-nums text-accent-text">{`${clock(slot.start)}–${clock(slot.end)}`}</span>
      <span className="text-fg-muted">{formatDuration(slot.minutes * 60)}</span>
    </li>
  )
}
