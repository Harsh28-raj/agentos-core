import { fireEvent, screen, waitFor } from '@testing-library/react'
import type { ApiClient, CalendarAgenda } from 'api-client'
import { vi } from 'vitest'

import { renderWithApi } from '../../test/api'
import { CalendarPanel } from './CalendarPanel'

const today: CalendarAgenda = {
  connected: true,
  day: 'today',
  date: '2026-12-07',
  timezone: 'Asia/Kolkata',
  events: [
    { title: 'Holiday', start: '2026-12-07T00:00:00+05:30', end: '2026-12-08T00:00:00+05:30', all_day: true, location: null },
    { title: 'Standup', start: '2026-12-07T10:00:00+05:30', end: '2026-12-07T10:30:00+05:30', all_day: false, location: 'Room 1' },
  ],
  free: [{ start: '2026-12-07T10:30:00+05:30', end: '2026-12-07T12:00:00+05:30', minutes: 90 }],
}

function clientWith(agenda: (day: string) => Promise<CalendarAgenda>) {
  const calendar = { agenda: vi.fn(agenda) }
  return { client: { calendar } as unknown as ApiClient, calendar }
}

describe('CalendarPanel', () => {
  it('shows events and free slots in the backend timezone', async () => {
    const { client } = clientWith(async () => today)
    renderWithApi(<CalendarPanel />, client)
    expect(await screen.findByText('Standup')).toBeInTheDocument()
    expect(screen.getByText('10:00–10:30')).toBeInTheDocument()
    expect(screen.getByText('Room 1')).toBeInTheDocument()
    expect(screen.getByText('All day')).toBeInTheDocument()
    expect(screen.getByText('10:30–12:00')).toBeInTheDocument()
  })

  it('asks to connect Google when not connected', async () => {
    const { client } = clientWith(async (day) => ({ connected: false, day: day as 'today', events: [], free: [] }))
    renderWithApi(<CalendarPanel />, client)
    expect(await screen.findByText(/Google is not connected/)).toBeInTheDocument()
  })

  it('switches to tomorrow', async () => {
    const { client, calendar } = clientWith(async (day) => ({ ...today, day: day as 'tomorrow', events: [], free: [] }))
    renderWithApi(<CalendarPanel />, client)
    fireEvent.click(await screen.findByRole('tab', { name: 'Tomorrow' }))
    await waitFor(() => expect(calendar.agenda).toHaveBeenCalledWith('tomorrow'))
    expect(await screen.findByText('Nothing scheduled.')).toBeInTheDocument()
  })
})
