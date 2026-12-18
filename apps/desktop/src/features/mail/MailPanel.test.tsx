import { fireEvent, screen, waitFor } from '@testing-library/react'
import type { ApiClient, MailCode, MailDigest, MailTriage } from 'api-client'
import { vi } from 'vitest'

import { renderWithApi } from '../../test/api'
import { MailPanel } from './MailPanel'

const digest: MailDigest = {
  connected: true,
  hours: 24,
  total: 4,
  counts: { important: 1, fyi: 1, promo: 1, spam: 1 },
  messages: [
    { id: 'a', sender: 'Boss <boss@x.com>', subject: 'Quarterly plan', snippet: 'Please review', received: '2026-12-06T09:00:00Z', class: 'important', source: 'fallback' },
    { id: 'b', sender: 'Bank', subject: 'Your login code', snippet: 'Code [REDACTED_CODE]', received: '2026-12-06T08:00:00Z', class: 'fyi', source: 'fallback' },
    { id: 'c', sender: 'Shop', subject: 'Sale 50%', snippet: '', received: '2026-12-06T07:00:00Z', class: 'promo', source: 'labels' },
  ],
}

const code = (msFromNow: number): MailCode => ({
  message_id: 'b',
  sender: 'Bank',
  code: '482913',
  received: new Date().toISOString(),
  expires_at: new Date(Date.now() + msFromNow).toISOString(),
})

const untriaged: MailTriage = { ...digest, triaged: false, summary: null }

interface FakeMail {
  digest?: () => Promise<MailDigest>
  triage?: () => Promise<MailTriage>
  codes?: () => Promise<{ connected: boolean; codes: MailCode[] }>
}

function clientWith(mail: FakeMail) {
  const service = {
    digest: vi.fn(mail.digest ?? (async () => digest)),
    triage: vi.fn(mail.triage ?? (async () => untriaged)),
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
    const triage = async () => ({ ...notConnected, triaged: false, summary: null })
    renderWithApi(<MailPanel />, clientWith({ digest: async () => notConnected, triage }).client)
    expect(await screen.findByText(/Google is not connected/)).toBeInTheDocument()
  })

  it('shows the summary and marks mail the model classed', async () => {
    const triaged: MailTriage = {
      ...digest,
      triaged: true,
      summary: 'One plan to review; the rest can wait.',
      counts: { important: 0, fyi: 2, promo: 1, spam: 1 },
      messages: digest.messages.map((m) => (m.source === 'fallback' ? { ...m, class: 'fyi', source: 'model' } : m)),
    }
    renderWithApi(<MailPanel />, clientWith({ triage: async () => triaged }).client)
    expect(await screen.findByText('One plan to review; the rest can wait.')).toBeInTheDocument()
    expect(screen.getByRole('list', { name: 'FYI' })).toHaveTextContent('Quarterly plan')
    expect(screen.getAllByTitle('Classed by the assistant')).toHaveLength(2)
    expect(screen.getByText('Nothing important.')).toBeInTheDocument()
  })

  it('keeps the label lists and says so when no model answered', async () => {
    renderWithApi(<MailPanel />, clientWith({}).client)
    expect(await screen.findByText(/Summary unavailable right now/)).toBeInTheDocument()
    expect(screen.getByRole('list', { name: 'Important' })).toHaveTextContent('Quarterly plan')
  })

  it('shows the label digest while the summary is still coming', async () => {
    renderWithApi(<MailPanel />, clientWith({ triage: () => new Promise<MailTriage>(() => undefined) }).client)
    expect(await screen.findByText('Quarterly plan')).toBeInTheDocument()
    expect(screen.getByText('Summarising…')).toBeInTheDocument()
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

  it('hides a code even when its timer fires before the clock reaches the expiry', async () => {
    const clock = vi.spyOn(Date, 'now').mockReturnValue(Date.now())
    try {
      renderWithApi(<MailPanel />, clientWith({ codes: async () => ({ connected: true, codes: [code(200)] }) }).client)
      expect(await screen.findByText('482913')).toBeInTheDocument()
      await waitFor(() => expect(screen.queryByText('482913')).not.toBeInTheDocument(), { timeout: 2000 })
    } finally {
      clock.mockRestore()
    }
  })

  it('never shows an already expired code', async () => {
    const { client, service } = clientWith({ codes: async () => ({ connected: true, codes: [code(-1000)] }) })
    renderWithApi(<MailPanel />, client)
    await waitFor(() => expect(service.codes).toHaveBeenCalled())
    expect(await screen.findByText('Quarterly plan')).toBeInTheDocument()
    expect(screen.queryByText('482913')).not.toBeInTheDocument()
  })
})
