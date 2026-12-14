import { QueryClient } from '@tanstack/react-query'
import { fireEvent, screen, waitFor } from '@testing-library/react'
import { vi } from 'vitest'

import { fakeClient, renderWithApi } from '../../test/api'
import { GoogleSection } from './GoogleSection'

describe('GoogleSection', () => {
  it('explains the setup when no OAuth client is configured', async () => {
    const { client } = fakeClient()
    renderWithApi(<GoogleSection />, client)
    expect(await screen.findByText(/Not set up yet/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Connect' })).not.toBeInTheDocument()
  })

  it('saves the OAuth client id from the card and asks for a restart', async () => {
    const { client, settings } = fakeClient()
    const onRestartNeeded = vi.fn()
    renderWithApi(<GoogleSection onRestartNeeded={onRestartNeeded} />, client)
    const save = await screen.findByRole('button', { name: 'Save' })
    expect(save).toBeDisabled()
    fireEvent.change(screen.getByRole('textbox', { name: 'Google OAuth client ID' }), {
      target: { value: '  123-abc.apps.googleusercontent.com ' },
    })
    fireEvent.click(save)
    await waitFor(() => expect(settings.update).toHaveBeenCalledWith({ google_client_id: '123-abc.apps.googleusercontent.com' }))
    expect(await screen.findByText('Saved. Restart to use it.')).toBeInTheDocument()
    expect(onRestartNeeded).toHaveBeenCalledTimes(1)
  })

  it('connects: start, poll the status, then show Connected', async () => {
    const { client, integrations } = fakeClient(undefined, { configured: true, connected: false })
    renderWithApi(<GoogleSection pollMs={20} />, client)
    fireEvent.click(await screen.findByRole('button', { name: 'Connect' }))
    await waitFor(() => expect(integrations.googleDesktopStart).toHaveBeenCalledTimes(1))
    expect(await screen.findByText('Finish signing in in your browser…')).toBeInTheDocument()
    integrations.googleStatus.mockResolvedValue({ configured: true, connected: true })
    expect(await screen.findByText('Connected')).toBeInTheDocument()
    const calls = integrations.googleStatus.mock.calls.length
    await new Promise((r) => setTimeout(r, 100))
    expect(integrations.googleStatus.mock.calls.length).toBe(calls) // polling stops once connected
  })

  it('refreshes Mail, Calendar, Watches and the Brief once Google connects', async () => {
    const { client, integrations } = fakeClient(undefined, { configured: true, connected: false })
    const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    queries.setQueryData(['mail', 'digest', 24], { connected: false })
    queries.setQueryData(['search', 'status'], { available: true })
    renderWithApi(<GoogleSection pollMs={20} />, client, queries)
    fireEvent.click(await screen.findByRole('button', { name: 'Connect' }))
    integrations.googleStatus.mockResolvedValue({ configured: true, connected: true })
    expect(await screen.findByText('Connected')).toBeInTheDocument()
    await waitFor(() => expect(queries.getQueryState(['mail', 'digest', 24])?.isInvalidated).toBe(true))
    expect(queries.getQueryState(['search', 'status'])?.isInvalidated).toBe(false)
  })

  it('gives up waiting after the time limit', async () => {
    const { client } = fakeClient(undefined, { configured: true, connected: false })
    renderWithApi(<GoogleSection pollMs={20} waitLimitMs={60} />, client)
    fireEvent.click(await screen.findByRole('button', { name: 'Connect' }))
    expect(await screen.findByText(/did not finish in time/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Connect' })).toBeEnabled()
  })

  it('disconnects', async () => {
    const { client, integrations } = fakeClient(undefined, { configured: true, connected: true })
    renderWithApi(<GoogleSection />, client)
    fireEvent.click(await screen.findByRole('button', { name: 'Disconnect' }))
    await waitFor(() => expect(integrations.googleDisconnect).toHaveBeenCalledTimes(1))
    expect(await screen.findByText('Not connected')).toBeInTheDocument()
  })
})
