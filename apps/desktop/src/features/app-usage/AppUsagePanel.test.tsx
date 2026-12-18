import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import type { ApiClient, AppUsageSummary } from 'api-client'
import { vi } from 'vitest'

import { formatDuration } from 'shared/format'

import { renderWithApi } from '../../test/api'
import { AppUsagePanel } from './AppUsagePanel'

function summary(overrides: Partial<AppUsageSummary> = {}): AppUsageSummary {
  return {
    available: true, reason: null, period: 'day', screen_time_s: 3725,
    apps: [{ app: 'code.exe', seconds: 2700, share: 0.72, sessions: 4 },
           { app: 'chrome.exe', seconds: 1025, share: 0.28, sessions: 9 }],
    days: [{ date: '2026-12-06', seconds: 3725 }],
    ...overrides,
  }
}

describe('AppUsagePanel', () => {
  it('formats durations', () => {
    expect(formatDuration(30)).toBe('< 1 min')
    expect(formatDuration(600)).toBe('10 min')
    expect(formatDuration(3725)).toBe('1 h 2 min')
  })

  it('shows today and switches to the week', async () => {
    const appUsage = vi.fn(async (period: 'day' | 'week') =>
      period === 'day' ? summary() : summary({ period: 'week', days: [{ date: '2026-12-05', seconds: 100 },
                                                                    { date: '2026-12-06', seconds: 3725 }] }))
    renderWithApi(<AppUsagePanel />, { system: { appUsage } } as unknown as ApiClient)
    expect(await screen.findByRole('status', { name: 'Screen time' })).toHaveTextContent('1 h 2 min')
    expect(screen.getByRole('list', { name: 'Apps' })).toHaveTextContent('code.exe')
    expect(screen.queryByRole('list', { name: 'Per day' })).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('tab', { name: 'Last 7 days' }))
    await waitFor(() => expect(appUsage).toHaveBeenCalledWith('week'))
    const chart = await screen.findByRole('list', { name: 'Per day' })
    const bars = screen.getAllByTestId('day-bar')
    expect(bars.map((bar) => bar.style.height)).toEqual(['3%', '100%'])
    const firstDay = within(chart).getAllByRole('button')[0]!
    fireEvent.click(firstDay)
    expect(firstDay).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByText(/1 min$/)).toBeInTheDocument()
    // jsdom has no layout: guard the structure that gives the % height a sized parent (bars were 0 px tall)
    for (const bar of bars) {
      expect(bar.parentElement).toHaveClass('flex-1')
      expect(bar.parentElement?.parentElement).toHaveClass('h-full')
    }
  })

  it('says when collection is off', async () => {
    const appUsage = vi.fn(async () => summary({ available: false, reason: 'Background collection is off.', apps: [] }))
    renderWithApi(<AppUsagePanel />, { system: { appUsage } } as unknown as ApiClient)
    expect(await screen.findByText('Background collection is off.')).toBeInTheDocument()
  })
})
