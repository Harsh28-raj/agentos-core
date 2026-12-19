import { fireEvent, screen, waitFor } from '@testing-library/react'
import type { ApiClient, HealthReport } from 'api-client'
import { vi } from 'vitest'

import { renderWithApi } from '../../test/api'
import { HealthPanel } from './HealthPanel'

const GIB = 2 ** 30

function report(overrides: Partial<HealthReport> = {}): HealthReport {
  return {
    status: 'warning',
    checked_at: '2026-12-06T12:00:00+00:00',
    metrics: {
      sampled_at: '2026-12-06T11:59:30+00:00', cpu_percent: 12, ram_percent: 48, ram_used_bytes: 8 * GIB,
      ram_total_bytes: 16 * GIB, disks: [{ mount: 'C:\\', percent: 93, used_bytes: 465 * GIB, total_bytes: 500 * GIB }],
      battery_percent: 81, battery_plugged: true, battery_health_percent: 76,
    },
    top_processes: [{ name: 'miner.exe', pid: 7, cpu_percent: 61, rss_bytes: GIB },
                    { name: 'dwm.exe', pid: 8, cpu_percent: 3, rss_bytes: 90 * 2 ** 20 }],
    startup_apps: ['OneDrive'],
    findings: [{ rule: 'disk_full', severity: 'warning', title: 'Drive C:\\ is 93% full', evidence: '35.0 GB free',
                 fix: 'Run Disk Cleanup.' }],
    ...overrides,
  }
}

const fake = (data: HealthReport) =>
  ({ system: { healthReport: vi.fn(async () => data) } }) as unknown as ApiClient

describe('HealthPanel', () => {
  it('shows status, meters, findings and top processes', async () => {
    renderWithApi(<HealthPanel />, fake(report()))
    expect(await screen.findByRole('status')).toHaveTextContent('Needs attention')
    expect(screen.getByRole('meter', { name: 'Drive C:\\' })).toHaveAttribute('aria-valuenow', '93')
    expect(screen.getByText('health 76%')).toBeInTheDocument()
    expect(screen.getByText('Drive C:\\ is 93% full')).toBeInTheDocument()
    expect(screen.getByText('Run Disk Cleanup.')).toBeInTheDocument()
    expect(screen.getByText(/automatic suggestions/)).toBeInTheDocument()
    expect(screen.getByText('miner.exe')).toBeInTheDocument()
    expect(screen.getByText('1.0 GB')).toBeInTheDocument()
    expect(screen.getByText('90 MB')).toBeInTheDocument() // small processes are not rounded to 0.0 GB
  })

  it('requests a new health report when refreshed', async () => {
    const client = fake(report())
    renderWithApi(<HealthPanel />, client)
    fireEvent.click(await screen.findByRole('button', { name: 'Refresh' }))
    await waitFor(() => expect(client.system.healthReport).toHaveBeenCalledTimes(2))
  })

  it('explains when nothing was measured yet', async () => {
    renderWithApi(<HealthPanel />, fake(report({ status: 'unknown', metrics: null, findings: [], top_processes: [],
                                                 reason: 'Background collection is off.' })))
    expect(await screen.findByRole('status')).toHaveTextContent('Not measured yet')
    expect(screen.getByText('Background collection is off.')).toBeInTheDocument()
    expect(screen.queryByText('Findings')).not.toBeInTheDocument()
  })
})
