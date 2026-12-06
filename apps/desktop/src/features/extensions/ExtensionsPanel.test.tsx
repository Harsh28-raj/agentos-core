import { fireEvent, screen, waitFor } from '@testing-library/react'
import type { ApiClient, ExtensionsOverview, ExtensionView } from 'api-client'
import { vi } from 'vitest'

import { renderWithApi } from '../../test/api'
import { ExtensionsPanel } from './ExtensionsPanel'

function ext(overrides: Partial<ExtensionView> = {}): ExtensionView {
  return {
    id: 'health', name: 'Health', version: '0.1.0', publisher: 'AgentOS', description: 'Laptop health checks',
    builtin: true, enabled: true, state: 'running', tools: ['health_report'], last_error: null, recent_crashes: 0,
    missing_secrets: [], full_trust: false, permissions: [], secrets: [],
    usage: { calls: 3, tool_errors: 1, failures: 0, denied: 0, approved: 0, busy_s: 1.25, last_call_at: null },
    ...overrides,
  }
}

function fake(overview: Partial<ExtensionsOverview> = {}) {
  const extensions = {
    list: vi.fn(async (): Promise<ExtensionsOverview> => ({
      available: true, reason: null, problems: [],
      extensions: [ext(), ext({ id: 'notes', name: 'Notes', builtin: false, state: 'failed',
                                last_error: 'server exited with code 1', usage: { ...ext().usage, calls: 0 } })],
      ...overview,
    })),
    setEnabled: vi.fn(async (id: string, enabled: boolean) => ext({ id, enabled })),
    restart: vi.fn(async (id: string) => ext({ id })),
    setSecret: vi.fn(async (id: string) => ext({ id })),
    deleteSecret: vi.fn(async (id: string) => ext({ id })),
    logs: vi.fn(async () => ({ lines: ['Traceback (most recent call last):', 'ValueError: boom'] })),
  }
  return { client: { extensions } as unknown as ApiClient, extensions }
}

describe('ExtensionsPanel', () => {
  it('lists extensions with state, tools, calls and errors', async () => {
    renderWithApi(<ExtensionsPanel />, fake().client)
    const health = await screen.findByRole('status', { name: 'Health state' })
    expect(health).toHaveTextContent('Running')
    expect(health).toHaveTextContent('tools: health_report')
    expect(screen.getByText('3 calls · 1 failed · 1.3 s busy')).toBeInTheDocument()
    expect(screen.getByText('Built-in')).toBeInTheDocument()
    expect(screen.getByRole('status', { name: 'Notes state' })).toHaveTextContent('Failed')
    expect(screen.getByText('server exited with code 1')).toBeInTheDocument()
    expect(screen.getByText('Not used yet.')).toBeInTheDocument()
  })

  it('turns an extension off and restarts a failed one', async () => {
    const { client, extensions } = fake()
    renderWithApi(<ExtensionsPanel />, client)
    fireEvent.click(await screen.findByRole('switch', { name: 'Health on' }))
    await waitFor(() => expect(extensions.setEnabled).toHaveBeenCalledWith('health', false))
    expect(screen.getAllByRole('button', { name: 'Restart' })).toHaveLength(1)
    fireEvent.click(screen.getByRole('button', { name: 'Restart' }))
    await waitFor(() => expect(extensions.restart).toHaveBeenCalledWith('notes'))
  })

  it('loads the log only when asked', async () => {
    const { client, extensions } = fake()
    renderWithApi(<ExtensionsPanel />, client)
    const button = (await screen.findAllByRole('button', { name: 'Show log' }))[0]!
    expect(extensions.logs).not.toHaveBeenCalled()
    fireEvent.click(button)
    expect(await screen.findByText(/ValueError: boom/)).toBeInTheDocument()
    expect(extensions.logs).toHaveBeenCalledWith('health')
  })

  it('shows load problems and the off state', async () => {
    renderWithApi(<ExtensionsPanel />, fake({ problems: [{ id: 'x', folder: 'broken-ext', reason: 'bad manifest' }] }).client)
    expect(await screen.findByText('broken-ext')).toBeInTheDocument()
    expect(screen.getByText('bad manifest')).toBeInTheDocument()
  })

  it('says when extensions are turned off', async () => {
    renderWithApi(<ExtensionsPanel />, fake({ available: false, reason: 'Extensions are turned off.', extensions: [] }).client)
    expect(await screen.findByText('Extensions are turned off.')).toBeInTheDocument()
  })

  it('shows permissions with full trust and saves a declared secret', async () => {
    const { client, extensions } = fake({
      extensions: [ext({
        id: 'notes', name: 'Notes', full_trust: true,
        permissions: [{ id: 'full_trust', label: 'Full trust', description: 'Can do anything you can.', risk: 'high' },
                      { id: 'network', label: 'Internet', description: 'Can connect to the internet.', risk: 'medium' }],
        secrets: [{ name: 'API_TOKEN', description: 'Your Notes token', set: false }],
      })],
    })
    renderWithApi(<ExtensionsPanel />, client)
    const list = await screen.findByRole('list', { name: 'Notes permissions' })
    expect(list).toHaveTextContent('Full trust: Can do anything you can.')
    expect(list).toHaveTextContent('Internet: Can connect to the internet.')
    expect(screen.getByText('· needed')).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Notes API_TOKEN'), { target: { value: 'tok-123' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(extensions.setSecret).toHaveBeenCalledWith('notes', 'API_TOKEN', 'tok-123'))
  })
})
