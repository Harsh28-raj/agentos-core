import { screen, waitFor } from '@testing-library/react'
import type { ApiClient, BriefSummaryEvent, MorningBrief } from 'api-client'
import { vi } from 'vitest'

import { renderWithApi } from '../../test/api'
import { BriefPanel } from './BriefPanel'
import { BRIEF_PANEL_ID, isFirstOpenToday, markBriefOpened, startPanelId } from './firstOfDay'

const complete: MorningBrief = {
  date: '2026-12-07',
  generated_at: '2026-12-07T08:30:00+00:00',
  complete: true,
  sections: {
    calendar: {
      status: 'ok',
      events: [{ title: 'Standup', start: '2026-12-07T09:00:00+05:30', end: '2026-12-07T09:15:00+05:30', all_day: false }],
      next_free: { start: '2026-12-07T09:15:00+05:30', end: '2026-12-07T10:15:00+05:30', minutes: 60 },
    },
    mail: { status: 'ok', total: 12, counts: { important: 1 }, important: [{ sender: 'Boss', subject: 'Quarterly plan' }] },
    usage: { status: 'ok', today_usd: 0.12, today_requests: 9, week_usd: 2.5, budget_status: 'over' },
    health: { status: 'ok', level: 'warning', warnings: [{ severity: 'critical', title: 'Disk almost full' }] },
    watches: { status: 'ok', followup_due: [{ id: 2, label: 'Acme' }], replies: [{ id: 1, label: 'Stripe', category: 'interview', sender: 'HR' }] },
  },
}

function clientWith(card: MorningBrief, events: BriefSummaryEvent[] = [{ type: 'text', text: 'Busy ' }, { type: 'text', text: 'day.' }, { type: 'done' }]) {
  const service = {
    card: vi.fn(async () => card),
    summary: vi.fn(async (onEvent: (e: BriefSummaryEvent) => void) => events.forEach(onEvent)),
  }
  return { client: { brief: service } as unknown as ApiClient, service }
}

describe('BriefPanel', () => {
  beforeEach(() => localStorage.clear())

  it('shows every section and streams the summary once the card is complete', async () => {
    const { client, service } = clientWith(complete)
    renderWithApi(<BriefPanel />, client)
    expect(await screen.findByText('Standup')).toBeInTheDocument()
    expect(screen.getByText('09:00–09:15')).toBeInTheDocument()
    expect(screen.getByRole('list', { name: 'Important mail' })).toHaveTextContent('Quarterly plan')
    expect(screen.getByRole('list', { name: 'Watches news' })).toHaveTextContent('Stripe: interview invite')
    expect(screen.getByRole('list', { name: 'Watches news' })).toHaveTextContent('Acme: no reply in 7 days')
    expect(screen.getByText('Over budget')).toBeInTheDocument()
    expect(screen.getByText('Disk almost full')).toBeInTheDocument()
    expect(await screen.findByText('Busy day.')).toBeInTheDocument()
    expect(service.summary).toHaveBeenCalledOnce()
    expect(isFirstOpenToday()).toBe(false) // opening the Brief marks the day
  })

  it('waits for pending sections before the summary and explains missing ones', async () => {
    const pending: MorningBrief = {
      ...complete,
      complete: false,
      sections: { ...complete.sections, calendar: { status: 'pending' }, mail: { status: 'not_connected' }, health: { status: 'unavailable' } },
    }
    const { client, service } = clientWith(pending)
    renderWithApi(<BriefPanel />, client)
    expect(await screen.findByText('Loading…')).toBeInTheDocument()
    expect(screen.getByText(/Google is not connected/)).toBeInTheDocument()
    expect(screen.getByText('Not available right now.')).toBeInTheDocument()
    expect(screen.getByText('Writing your summary…')).toBeInTheDocument()
    expect(service.summary).not.toHaveBeenCalled()
  })

  it('shows the plain error when the summary fails', async () => {
    renderWithApi(<BriefPanel />, clientWith(complete, [{ type: 'error', message: 'The summary is not available right now.' }]).client)
    await waitFor(() => expect(screen.getByText('The summary is not available right now.')).toBeInTheDocument())
    expect(screen.queryByText('Writing your summary…')).not.toBeInTheDocument()
  })
})

describe('first open of the day', () => {
  const store = () => {
    const data = new Map<string, string>()
    return { getItem: (k: string) => data.get(k) ?? null, setItem: (k: string, v: string) => void data.set(k, v) }
  }

  it('is true until the Brief is opened, and again the next day', () => {
    const s = store()
    const today = new Date(2026, 11, 7, 8)
    expect(isFirstOpenToday(s, today)).toBe(true)
    markBriefOpened(s, today)
    expect(isFirstOpenToday(s, new Date(2026, 11, 7, 20))).toBe(false)
    expect(isFirstOpenToday(s, new Date(2026, 11, 8, 7))).toBe(true)
  })

  it('starts on the Brief only on the first open and only when the panel exists', () => {
    expect(startPanelId(['home', BRIEF_PANEL_ID], true)).toBe(BRIEF_PANEL_ID)
    expect(startPanelId(['home', BRIEF_PANEL_ID], false)).toBe('home')
    expect(startPanelId(['home'], true)).toBe('home')
  })
})
