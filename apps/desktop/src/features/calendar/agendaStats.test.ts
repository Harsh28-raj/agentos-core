import type { AgendaEvent } from 'api-client'
import { describe, expect, it } from 'vitest'

import { freeMinutes, nextEvent } from './agendaStats'

const event = (title: string, start: string, end: string, allDay = false): AgendaEvent =>
  ({ title, start, end, all_day: allDay, location: null }) as AgendaEvent

const NOW = Date.parse('2026-12-18T10:00:00+05:30')
const events = [
  event('Lunch', '2026-12-18T13:00:00+05:30', '2026-12-18T14:00:00+05:30'),
  event('Standup', '2026-12-18T10:30:00+05:30', '2026-12-18T10:45:00+05:30'),
  event('Holiday', '2026-12-18T00:00:00+05:30', '2026-12-19T00:00:00+05:30', true),
]

describe('nextEvent', () => {
  it('counts down to the earliest timed event after now, ignoring all-day ones', () => {
    expect(nextEvent(events, NOW)).toEqual({ kind: 'upcoming', event: events[1], inSeconds: 30 * 60 })
  })

  it('reports a meeting that is under way', () => {
    expect(nextEvent(events, Date.parse('2026-12-18T13:20:00+05:30'))).toEqual({ kind: 'now', event: events[0] })
  })

  it('says none once the day is over', () => {
    expect(nextEvent(events, Date.parse('2026-12-18T15:00:00+05:30'))).toEqual({ kind: 'none' })
  })
})

describe('freeMinutes', () => {
  it('adds up the free slots', () => {
    expect(freeMinutes([{ start: 'a', end: 'b', minutes: 30 }, { start: 'c', end: 'd', minutes: 95 }])).toBe(125)
  })
})
