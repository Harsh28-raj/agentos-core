import { fireEvent, screen, waitFor } from '@testing-library/react'
import type { ApiClient, UsageSummary, WasteSummary } from 'api-client'
import { vi } from 'vitest'

import { renderWithApi } from '../../test/api'
import { UsagePanel } from './UsagePanel'

const bucket = {
  requests: 42, input_tokens: 1_500_000, output_tokens: 20_000, cache_read_tokens: 0, cache_write_tokens: 0,
  cost_usd: 12.5, unpriced_requests: 0, cache_savings_usd: 3.25,
}

function summary(overrides: Partial<UsageSummary> = {}): UsageSummary {
  return {
    period: 'week', by: 'source', timezone: 'UTC', start: '', end: '', now: '',
    totals: bucket,
    breakdown: [{ ...bucket, key: 'Claude Code' }, { ...bucket, cost_usd: 0.4, key: 'Orbavel' }],
    forecast_cost_usd: 30,
    budget: { limit_usd: 20, spent_usd: 12.5, percent: 62.5, status: 'ok', forecast_status: 'over' },
    claude_code: true,
    cost_basis: 'API-equivalent list prices; free tiers and subscriptions are not charged these amounts',
    ...overrides,
  }
}

const waste: WasteSummary = {
  period: 'week', note: 'Upper-bound estimates.', more: 0, wasted_usd: 4, spent_usd: 12.5, share: 0.32,
  insights: [{ detector: 'bloated_context', title: 'Long sessions resend a huge context', evidence: '30 requests',
               wasted_tokens: 1000, wasted_usd: 4, fix: 'Start a new session', scope: 's1' }],
}

function fake(data: UsageSummary = summary(), wasteData: WasteSummary = waste) {
  const system = {
    usageSummary: vi.fn(async (period: string, by: string) => ({ ...data, period, by })),
    usageWaste: vi.fn(async () => wasteData),
  }
  return { client: { system } as unknown as ApiClient, system }
}

describe('UsagePanel', () => {
  it('shows totals, budget, breakdown and the top waste insight', async () => {
    renderWithApi(<UsagePanel />, fake().client)
    expect(await screen.findByText('$12.50', { selector: 'p' })).toBeInTheDocument()
    expect(screen.getAllByText('1.5M').length).toBeGreaterThan(0)
    expect(screen.getByText('$3.25')).toBeInTheDocument()
    expect(screen.getByText('Within budget')).toBeInTheDocument()
    expect(screen.getByRole('meter', { name: 'Budget used' })).toHaveAttribute('aria-valuenow', '63')
    expect(screen.getByText('Claude Code')).toBeInTheDocument()
    expect(screen.getByText(/Costs are API-equivalent list prices; .*subscriptions are not charged/)).toBeInTheDocument()
    expect(await screen.findByText('Fix: Start a new session')).toBeInTheDocument()
  })

  it('reloads for another period and grouping', async () => {
    const { client, system } = fake()
    renderWithApi(<UsagePanel />, client)
    await screen.findByText('Within budget')
    fireEvent.click(screen.getByRole('radio', { name: 'Today' }))
    await waitFor(() => expect(system.usageSummary).toHaveBeenCalledWith('day', 'source'))
    expect(system.usageWaste).toHaveBeenCalledWith('day')
    fireEvent.click(await screen.findByRole('radio', { name: 'Model' }))
    await waitFor(() => expect(system.usageSummary).toHaveBeenCalledWith('day', 'model'))
  })

  it('says so when nothing was used', async () => {
    renderWithApi(<UsagePanel />, fake(summary({ totals: null, breakdown: [], budget: null }),
                                       { ...waste, insights: [] }).client)
    expect(await screen.findByText('No AI usage recorded in this period yet.')).toBeInTheDocument()
    expect(screen.queryByText('Where you could save')).not.toBeInTheDocument()
  })

  it('shows a friendly error', async () => {
    const { client, system } = fake()
    system.usageSummary.mockRejectedValue(new Error('The server is busy'))
    renderWithApi(<UsagePanel />, client)
    expect(await screen.findByText('The server is busy')).toBeInTheDocument()
  })
})
