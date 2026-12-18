/* Calendar day navigation, agenda timeline and free time (SPEC-P5.4a, SPEC-P1.10d). */
import type { AgendaEvent, CalendarAgenda, FreeSlot } from 'api-client'
import { CalendarDays, Settings2 } from 'lucide-react'
import { useId, useState } from 'react'
import { formatDuration } from 'shared/format'

import { PageHeader } from '../../components/PageHeader'
import { Section } from '../../components/Section'
import { cx, ui } from '../../components/ui'
import { useNavigate } from '../../lib/navigation/useNavigate'
import { type AgendaDay, useAgenda } from './queries'

const DAYS = [
  { id: 'today', label: 'Today' },
  { id: 'tomorrow', label: 'Tomorrow' },
] as const

/** The backend sends ISO times in the user's timezone. */
const clock = (iso: string) => iso.slice(11, 16)

export function CalendarPanel() {
  const [day, setDay] = useState<AgendaDay>('today')
  const { data, error, isPending } = useAgenda(day)
  const agendaId = useId()
  return (
    <div className="workspace-page">
      <PageHeader icon={CalendarDays} title="Calendar" description="See what’s booked and when you’re free.">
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
    </div>
  )
}

function AgendaView({ agenda }: { agenda: CalendarAgenda }) {
  const navigate = useNavigate()
  if (!agenda.connected) return (
    <Section title="Google Calendar">
      <p className={ui.hint}>Google is not connected. Connect it in Settings → Google.</p>
      <button type="button" className={cx(ui.button, ui.secondary, 'self-start')} onClick={() => navigate('settings')}>
        <Settings2 aria-hidden className="size-4" /> Open Settings
      </button>
    </Section>
  )
  return (
    <div className="@container">
      <div className="grid items-start gap-4 @min-[40rem]:grid-cols-[minmax(0,1.55fr)_minmax(0,1fr)]">
        <Section title="Events">
          {agenda.events.length === 0 ? (
            <p className={ui.hint}>Nothing scheduled.</p>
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
    <li className="relative grid gap-1.5 rounded-lg border border-line bg-surface/55 py-3 pr-3 pl-5 text-sm before:absolute before:inset-y-3 before:left-0 before:w-0.5 before:rounded-full before:bg-accent/75">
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
    <li className="flex flex-wrap justify-between gap-2 rounded-lg border border-line bg-surface/55 px-3 py-2 text-sm">
      <span className="font-mono text-xs tabular-nums text-accent-text">{`${clock(slot.start)}–${clock(slot.end)}`}</span>
      <span className="text-fg-muted">{formatDuration(slot.minutes * 60)}</span>
    </li>
  )
}
