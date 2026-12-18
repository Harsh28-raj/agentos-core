/* Home displays data from existing endpoints and useful empty states (SPEC-P1.10c). */
import { screen, within } from '@testing-library/react'
import type { HealthReport, MorningBrief } from 'api-client'

import { fakeClient, renderWithApi } from '../../test/api'
import { renderWithQuery } from '../../test/render'
import { AssistantWidget } from './HomeDashboard'
import { CalendarSummary, SystemHealthSummary, TodayBriefSummary } from './HomeSummaries'

/** A Brief generated at 15:30 local time (UTC+5:30); sections not given are unavailable. */
function clientWithBrief(sections: Partial<MorningBrief['sections']>) {
  const { client } = fakeClient()
  const missing = { status: 'unavailable' } as const
  const card = async (): Promise<MorningBrief> => ({
    date: '2026-12-18', generated_at: '2026-12-18T10:00:00Z', complete: true,
    sections: { calendar: missing, mail: missing, watches: missing, health: missing, usage: missing, ...sections },
  })
  return { ...client, brief: { ...client.brief, card } }
}

describe('Home summaries', () => {
  it('renders every summary even while the assistant is offline', () => {
    renderWithQuery(<><TodayBriefSummary /><CalendarSummary /><SystemHealthSummary /></>)
    expect(within(screen.getByRole('list', { name: 'Brief highlights' })).getAllByText('Assistant offline')).toHaveLength(4)
    expect(screen.getAllByText('Assistant offline')).toHaveLength(6) // plus Calendar and Health
    expect(screen.queryByRole('meter')).not.toBeInTheDocument()
  })

  it('renders calendar events in the timezone returned by the backend', async () => {
    const { client } = fakeClient()
    renderWithApi(<CalendarSummary />, {
      ...client,
      calendar: { agenda: async () => ({
        connected: true, day: 'today', date: '2026-12-18', timezone: 'Asia/Kolkata', free: [],
        events: [{ title: 'Design review', all_day: false, location: null,
          start: '2026-12-18T14:30:00+05:30', end: '2026-12-18T15:00:00+05:30' }],
      }) },
    })
    expect(await screen.findByText('Design review')).toBeInTheDocument()
    expect(screen.getByText('14:30')).toBeInTheDocument()
  })

  it('shows Brief details alongside the availability of individual sources', async () => {
    renderWithApi(<TodayBriefSummary />, clientWithBrief({
      calendar: { status: 'not_connected' },
      mail: { status: 'ok', total: 9, counts: { important: 4 }, important: [] },
      watches: { status: 'ok', replies: [], followup_due: [{ id: 1, label: 'Check in' }] },
    }))
    const brief = within(screen.getByRole('list', { name: 'Brief highlights' }))
    expect(await brief.findByText('Google account required')).toBeInTheDocument()
    expect(brief.getByText('4 important of 9')).toBeInTheDocument()
    expect(brief.getByText('1 due')).toBeInTheDocument()
  })

  it('names the next event that has not ended yet', async () => {
    const event = (title: string, start: string, end: string) => ({
      title, start: `2026-12-18T${start}:00+05:30`, end: `2026-12-18T${end}:00+05:30`, all_day: false,
    })
    renderWithApi(<TodayBriefSummary />, clientWithBrief({
      calendar: { status: 'ok', next_free: null,
        events: [event('Standup', '09:00', '09:30'), event('Team sync', '18:00', '18:30')] },
    }))
    expect(await screen.findByText('Team sync at 18:00')).toBeInTheDocument()
  })

  it('greets with real numbers only, and leaves out sources without data', async () => {
    renderWithApi(<AssistantWidget />, clientWithBrief({ mail: { status: 'ok', total: 9, counts: { important: 1 }, important: [] } }))
    const facts = within(await screen.findByRole('list', { name: 'Your day' }))
    expect(facts.getAllByRole('listitem').map((item) => item.textContent)).toEqual(['1 important email'])
  })

  it('shows measured CPU and memory without inventing a missing battery', async () => {
    const { client } = fakeClient()
    const report: HealthReport = {
      status: 'ok', checked_at: '2026-12-18T10:00:00Z', top_processes: [], startup_apps: null, findings: [],
      metrics: { sampled_at: '2026-12-18T10:00:00Z', cpu_percent: 27, ram_percent: 41,
        ram_used_bytes: 4e9, ram_total_bytes: 10e9, disks: [], battery_percent: null,
        battery_plugged: null, battery_health_percent: null },
    }
    renderWithApi(<SystemHealthSummary />, {
      ...client,
      system: { ...client.system, healthReport: async () => report },
    })
    expect(await screen.findByRole('meter', { name: 'CPU' })).toHaveAttribute('aria-valuenow', '27')
    expect(screen.getByRole('meter', { name: 'Memory' })).toHaveAttribute('aria-valuenow', '41')
    expect(screen.queryByRole('meter', { name: 'Battery' })).not.toBeInTheDocument()
  })
})
