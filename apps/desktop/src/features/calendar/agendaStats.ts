/* Figures for the Calendar hero band (SPEC-P1.10d): what is next and how much free time is left. Pure, so the
   countdown is tested without a clock. */
import type { AgendaEvent, FreeSlot } from 'api-client'

export type NextEvent =
  | { readonly kind: 'now'; readonly event: AgendaEvent }
  | { readonly kind: 'upcoming'; readonly event: AgendaEvent; readonly inSeconds: number }
  | { readonly kind: 'none' }

/** The meeting under way, else the next one that starts after `nowMs`. All-day events are not countdowns. */
export function nextEvent(events: readonly AgendaEvent[], nowMs: number): NextEvent {
  const timed = events
    .filter((event) => !event.all_day)
    .map((event) => ({ event, start: Date.parse(event.start), end: Date.parse(event.end) }))
    .sort((a, b) => a.start - b.start)
  const current = timed.find(({ start, end }) => start <= nowMs && nowMs < end)
  if (current) return { kind: 'now', event: current.event }
  const upcoming = timed.find(({ start }) => start > nowMs)
  if (!upcoming) return { kind: 'none' }
  return { kind: 'upcoming', event: upcoming.event, inSeconds: Math.round((upcoming.start - nowMs) / 1000) }
}

export function freeMinutes(slots: readonly FreeSlot[]): number {
  return slots.reduce((total, slot) => total + slot.minutes, 0)
}
