import type { AgendaEvent, CalendarAgenda, FreeSlot } from 'api-client'
import { useState } from 'react'
import { formatDuration } from 'shared/format'

import { Section } from '../../components/Section'
import { cx, ui } from '../../components/ui'
import { type AgendaDay, useAgenda } from './queries'

const DAYS = [
  { id: 'today', label: 'Today' },
  { id: 'tomorrow', label: 'Tomorrow' },
] as const

/** "HH:MM" from an ISO time; the backend already gives it in the user's timezone, so no conversion here. */
const clock = (iso: string) => iso.slice(11, 16)

/** Today / tomorrow from the primary Google Calendar, with free slots (SPEC-P5.4a). Read-only. */
export function CalendarPanel() {
  const [day, setDay] = useState<AgendaDay>('today')
  const { data, error, isPending } = useAgenda(day)
  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-4 p-8">
      <h1 className="font-display text-2xl font-semibold">Calendar</h1>
      <div role="tablist" aria-label="Day" className="flex gap-2">
        {DAYS.map((d) => (
          <button key={d.id} type="button" role="tab" aria-selected={day === d.id}
                  className={cx(ui.button, day === d.id ? ui.primary : ui.secondary)} onClick={() => setDay(d.id)}>
            {d.label}
          </button>
        ))}
      </div>
      {isPending && <p className={ui.hint}>Waiting for the assistant to start…</p>}
      {error && <p className={ui.error}>{error.message}</p>}
      {data && <AgendaView agenda={data} />}
    </div>
  )
}

function AgendaView({ agenda }: { agenda: CalendarAgenda }) {
  if (!agenda.connected) return <p className={ui.hint}>Google is not connected. Connect it in Settings → Google.</p>
  return (
    <>
      <Section title="Events">
        {agenda.events.length === 0 ? (
          <p className={ui.hint}>Nothing scheduled.</p>
        ) : (
          <ul className="flex flex-col gap-2" aria-label="Events">
            {agenda.events.map((event) => <EventRow key={`${event.start}-${event.title}`} event={event} />)}
          </ul>
        )}
      </Section>
      <Section title="Free" description="Between 09:00 and 18:00, at least 30 minutes.">
        {agenda.free.length === 0 ? (
          <p className={ui.hint}>No free time left in working hours.</p>
        ) : (
          <ul className="flex flex-col gap-1" aria-label="Free slots">
            {agenda.free.map((slot) => <FreeRow key={slot.start} slot={slot} />)}
          </ul>
        )}
      </Section>
    </>
  )
}

function EventRow({ event }: { event: AgendaEvent }) {
  return (
    <li className="flex gap-3 text-sm">
      <span className="w-28 shrink-0 tabular-nums text-fg-muted">
        {event.all_day ? 'All day' : `${clock(event.start)}–${clock(event.end)}`}
      </span>
      <span className="selectable flex flex-col">
        <span className="font-medium text-fg">{event.title}</span>
        {event.location && <span className="text-xs text-fg-muted">{event.location}</span>}
      </span>
    </li>
  )
}

function FreeRow({ slot }: { slot: FreeSlot }) {
  return (
    <li className="flex gap-3 text-sm">
      <span className="w-28 shrink-0 tabular-nums">{`${clock(slot.start)}–${clock(slot.end)}`}</span>
      <span className="text-fg-muted">{formatDuration(slot.minutes * 60)}</span>
    </li>
  )
}
