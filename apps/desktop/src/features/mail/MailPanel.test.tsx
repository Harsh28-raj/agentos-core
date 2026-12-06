import { fireEvent, screen, waitFor } from '@testing-library/react'
import type { ApiClient, MailCode, MailDigest } from 'api-client'
import { vi } from 'vitest'

import { renderWithApi } from '../../test/api'
import { MailPanel } from './MailPanel'

const digest: MailDigest = {
  connected: true,
  hours: 24,
  total: 4,
  counts: { important: 1, fyi: 1, promo: 1, spam: 1 },
  messages: [
    { id: 'a', sender: 'Boss <boss@x.com>', subject: 'Quarterly plan', snippet: 'Please review', received: '2026-12-06T09:00:00Z', class: 'important' },
    { id: 'b', sender: 'Bank', subject: 'Your login code', snippet: 'Code [REDACTED_CODE]', received: '2026-12-06T08:00:00Z', class: 'fyi' },
    { id: 'c', sender: 'Shop', subject: 'Sale 50%', snippet: '', received: '2026-12-06T07:00:00Z', class: 'promo' },
  ],
}

const code = (msFromNow: number): MailCode => ({
  message_id: 'b',
  sender: 'Bank',
  code: '482913',
  received: new Date().toISOString(),
  expires_at: new Date(Date.now() + msFromNow).toISOString(),
})

function clientWith(mail: { digest?: () => Promise<MailDigest>; codes?: () => Promise<{ connected: boolean; codes: MailCode[] }> }) {
  const service = {
    digest: vi.fn(mail.digest ?? (async () => digest)),
    codes: vi.fn(mail.codes ?? (async () => ({ connected: true, codes: [] }))),
  }
  return { client: { mail: service } as unknown as ApiClient, service }
}

describe('MailPanel', () => {
  it('lists the digest by class and only counts spam', async () => {
    renderWithApi(<MailPanel />, clientWith({}).client)
    expect(await screen.findByText('Quarterly plan')).toBeInTheDocument()
    expect(screen.getByRole('list', { name: 'Important' })).toHaveTextContent('Quarterly plan')
    expect(screen.getByRole('list', { name: 'FYI' })).toHaveTextContent('[REDACTED_CODE]')
    expect(screen.getByRole('list', { name: 'Promotions' })).toHaveTextContent('Sale 50%')
    expect(screen.getByText(/1 spam, not shown/)).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Login codes' })).not.toBeInTheDocument()
  })

  it('asks to connect Google when not connected', async () => {
    const notConnected: MailDigest = { connected: false, hours: 24, total: 0, counts: {}, messages: [] }
    renderWithApi(<MailPanel />, clientWith({ digest: async () => notConnected }).client)
    expect(await screen.findByText(/Google is not connected/)).toBeInTheDocument()
  })

  it('shows a login code with Copy on the OTP card', async () => {
    const writeText = vi.fn(async () => undefined)
    Object.assign(navigator, { clipboard: { writeText } })
    renderWithApi(<MailPanel />, clientWith({ codes: async () => ({ connected: true, codes: [code(60_000)] }) }).client)
    expect(await screen.findByText('482913')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Copy code from Bank' }))
    await waitFor(() => expect(writeText).toHaveBeenCalledWith('482913'))
    expect(await screen.findByText('Copied')).toBeInTheDocument()
  })

  it('hides a code when it expires', async () => {
    renderWithApi(<MailPanel />, clientWith({ codes: async () => ({ connected: true, codes: [code(300)] }) }).client)
    expect(await screen.findByText('482913')).toBeInTheDocument()
    await waitFor(() => expect(screen.queryByText('482913')).not.toBeInTheDocument(), { timeout: 2000 })
  })

  it('never shows an already expired code', async () => {
    const { client, service } = clientWith({ codes: async () => ({ connected: true, codes: [code(-1000)] }) })
    renderWithApi(<MailPanel />, client)
    await waitFor(() => expect(service.codes).toHaveBeenCalled())
    expect(await screen.findByText('Quarterly plan')).toBeInTheDocument()
    expect(screen.queryByText('482913')).not.toBeInTheDocument()
  })
})
