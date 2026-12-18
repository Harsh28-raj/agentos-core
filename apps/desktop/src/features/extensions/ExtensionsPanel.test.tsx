import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import type { ApiClient, ExtensionsOverview, ExtensionView, RegistryEntry, RegistryOverview } from 'api-client'
import { vi } from 'vitest'

import { renderWithApi } from '../../test/api'
import { ExtensionsPanel } from './ExtensionsPanel'

function ext(overrides: Partial<ExtensionView> = {}): ExtensionView {
  return {
    id: 'health', name: 'Health', version: '0.1.0', publisher: 'AgentOS', description: 'Laptop health checks',
    builtin: true, enabled: true, state: 'running', tools: ['health_report'], last_error: null, recent_crashes: 0,
    missing_secrets: [], full_trust: false, permissions: [], secrets: [], ui_slot: null,
    usage: { calls: 3, tool_errors: 1, failures: 0, denied: 0, approved: 0, busy_s: 1.25, last_call_at: null },
    ...overrides,
  }
}

function offer(overrides: Partial<RegistryEntry> = {}): RegistryEntry {
  return {
    id: 'notes-plus', name: 'Notes Plus', version: '1.0.0', publisher: 'AgentOS', description: 'Better notes', size: 1000,
    permissions: [{ id: 'files.read', label: 'Read files', description: 'Can read files on this computer.', risk: 'medium' }],
    full_trust: false, installed_version: null, builtin: false, update_available: false,
    ...overrides,
  }
}

function fake(overview: Partial<ExtensionsOverview> = {}, registry: Partial<RegistryOverview> = {}) {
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
    registry: vi.fn(async (): Promise<RegistryOverview> => ({ available: true, reason: null, entries: [], ...registry })),
    install: vi.fn(async (id: string) => ext({ id, builtin: false })),
    update: vi.fn(async (id: string) => ext({ id, builtin: false })),
    uninstall: vi.fn(async () => undefined),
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

  it('filters installed extensions by name without filtering the registry', async () => {
    renderWithApi(<ExtensionsPanel />, fake({}, { entries: [offer()] }).client)
    const input = await screen.findByRole('searchbox', { name: 'Find installed extensions' })
    fireEvent.change(input, { target: { value: '  HealTH ' } })
    expect(screen.getByRole('region', { name: 'Health' })).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Notes' })).not.toBeInTheDocument()
    const available = await screen.findByRole('region', { name: 'Available' })
    expect(await within(available).findByRole('article', { name: 'Notes Plus' })).toBeInTheDocument()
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
    expect(list).toHaveTextContent('Full trust (high risk): Can do anything you can.')
    expect(list).toHaveTextContent('Internet: Can connect to the internet.')
    expect(screen.getByText('· needed')).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Notes API_TOKEN'), { target: { value: 'tok-123' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(extensions.setSecret).toHaveBeenCalledWith('notes', 'API_TOKEN', 'tok-123'))
  })

  it('offers registry extensions that are new or have an update, never built-ins', async () => {
    renderWithApi(<ExtensionsPanel />, fake({}, { entries: [
      offer(),
      offer({ id: 'notes', name: 'Notes', installed_version: '0.9.0', update_available: true, version: '1.0.0' }),
      offer({ id: 'health', name: 'Health', installed_version: '0.1.0', builtin: true }),
      offer({ id: 'todo', name: 'Todo', installed_version: '1.0.0' }),
    ] }).client)
    const available = await screen.findByRole('region', { name: 'Available' })
    expect(await within(available).findByRole('article', { name: 'Notes Plus' })).toBeInTheDocument()
    expect(within(available).getByRole('article', { name: 'Notes' })).toHaveTextContent('Update')
    expect(within(available).queryByRole('article', { name: 'Health' })).toBeNull()
    expect(within(available).queryByRole('article', { name: 'Todo' })).toBeNull()
  })

  it('installs only after the permission prompt, with exactly what it showed', async () => {
    const { client, extensions } = fake({}, { entries: [offer()] })
    renderWithApi(<ExtensionsPanel />, client)
    fireEvent.click(await screen.findByRole('button', { name: 'Install' }))
    const prompt = screen.getByRole('form', { name: 'Install Notes Plus' })
    expect(within(prompt).getByRole('list', { name: 'Notes Plus asks for' })).toHaveTextContent('Read files')
    expect(extensions.install).not.toHaveBeenCalled()
    fireEvent.click(within(prompt).getByRole('button', { name: 'Install' }))
    await waitFor(() => expect(extensions.install).toHaveBeenCalledWith(
      'notes-plus', { version: '1.0.0', permissions: ['files.read'], full_trust: false }))
    await waitFor(() => expect(screen.queryByRole('form', { name: 'Install Notes Plus' })).toBeNull())
  })

  it('needs an explicit tick for full trust, and shows why an install failed', async () => {
    const { client, extensions } = fake({}, { entries: [offer({
      full_trust: true,
      permissions: [{ id: 'full_trust', label: 'Full trust', description: 'Can do anything.', risk: 'high' },
                    { id: 'shell', label: 'Run programs', description: 'Can run any program as you.', risk: 'high' }],
    })] })
    extensions.install.mockRejectedValueOnce(new Error('Notes-plus could not be verified: checksum does not match.'))
    renderWithApi(<ExtensionsPanel />, client)
    fireEvent.click(await screen.findByRole('button', { name: 'Install' }))
    const prompt = screen.getByRole('form', { name: 'Install Notes Plus' })
    const confirm = within(prompt).getByRole('button', { name: 'Install' })
    expect(confirm).toBeDisabled()
    fireEvent.click(within(prompt).getByRole('checkbox'))
    fireEvent.click(confirm)
    await waitFor(() => expect(extensions.install).toHaveBeenCalledWith(
      'notes-plus', { version: '1.0.0', permissions: ['shell'], full_trust: true }))
    expect(await within(prompt).findByRole('alert')).toHaveTextContent('could not be verified')
  })

  it('updates an installed extension through the same prompt', async () => {
    const { client, extensions } = fake({}, { entries: [
      offer({ installed_version: '0.9.0', update_available: true }),
    ] })
    renderWithApi(<ExtensionsPanel />, client)
    fireEvent.click(await screen.findByRole('button', { name: 'Update' }))
    expect(screen.getByText('Update Notes Plus from v0.9.0 to v1.0.0?')).toBeInTheDocument()
    fireEvent.click(within(screen.getByRole('form', { name: 'Update Notes Plus' })).getByRole('button', { name: 'Update' }))
    await waitFor(() => expect(extensions.update).toHaveBeenCalledWith(
      'notes-plus', { version: '1.0.0', permissions: ['files.read'], full_trust: false }))
  })

  it('uninstalls a user extension after a confirm; built-ins have no uninstall', async () => {
    const { client, extensions } = fake()
    renderWithApi(<ExtensionsPanel />, client)
    const health = await screen.findByRole('region', { name: 'Health' })
    expect(within(health).queryByRole('button', { name: 'Uninstall' })).toBeNull()
    const notes = screen.getByRole('region', { name: 'Notes' })
    fireEvent.click(within(notes).getByRole('button', { name: 'Uninstall' }))
    expect(extensions.uninstall).not.toHaveBeenCalled()
    fireEvent.click(within(notes).getByRole('button', { name: 'Remove' }))
    await waitFor(() => expect(extensions.uninstall).toHaveBeenCalledWith('notes'))
  })

  it('says when the registry cannot be read', async () => {
    renderWithApi(<ExtensionsPanel />, fake({}, { available: false, reason: 'The extension registry is unavailable.' }).client)
    expect(await screen.findByText('The extension registry is unavailable.')).toBeInTheDocument()
  })
})
