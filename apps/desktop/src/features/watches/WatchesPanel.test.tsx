import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import type { ApiClient, Watch, WatchSuggestion } from 'api-client'
import { vi } from 'vitest'

import { takeChatDraft } from '../../lib/chatDraft'
import { NavigationContext } from '../../lib/navigation/navigationValue'
import { renderWithApi } from '../../test/api'
import { WatchesPanel } from './WatchesPanel'

const base = { kind: 'job', created_at: '2026-12-01T09:00:00+00:00', last_checked: null, last_event: null, followup_due_at: null } as const

const watches: Watch[] = [
  { ...base, id: 1, label: 'Stripe', status: 'active', rules: { company: 'Stripe' } },
  { ...base, id: 2, label: 'Acme quote', status: 'followup_due', rules: { thread_id: 't2', contact: 'sales@acme.io' } },
  {
    ...base,
    id: 3,
    label: 'Finlytics',
    status: 'replied',
    rules: { domain: 'finlytics.io' },
    last_event: {
      type: 'reply',
      message_id: 'm',
      thread_id: 't',
      sender: 'HR <hr@finlytics.io>',
      subject: 'Interview invitation',
      received: '2026-12-06T10:00:00+00:00',
      category: 'interview',
      matched_by: 'domain',
    },
  },
]

const suggestion: WatchSuggestion = {
  thread_id: 't9',
  kind: 'job',
  label: 'Hiring: Application for Backend Engineer',
  contact: 'jobs@northwind.com',
  subject: 'Application for Backend Engineer',
  sent_at: '2026-12-04T08:00:00+00:00',
}

function fake() {
  const service = {
    list: vi.fn(async () => ({ watches })),
    suggestions: vi.fn(async () => ({ connected: true, suggestions: [suggestion] })),
    stop: vi.fn(async () => watches[0]),
    create: vi.fn(async () => watches[0]),
    dismiss: vi.fn(async () => undefined),
  }
  return { client: { watches: service } as unknown as ApiClient, service }
}

describe('WatchesPanel', () => {
  it('splits watching from done and shows the reply category', async () => {
    renderWithApi(<WatchesPanel />, fake().client)
    expect(await screen.findByText('Stripe')).toBeInTheDocument()
    expect(screen.getByText('No reply in 7 days')).toBeInTheDocument()
    const done = screen.getByRole('region', { name: 'Done' })
    expect(done).toHaveTextContent('Finlytics')
    expect(done).toHaveTextContent('Interview invite')
    expect(done).toHaveTextContent('HR <hr@finlytics.io>: Interview invitation')
  })

  it('filters the active queue to watches that need a follow-up', async () => {
    renderWithApi(<WatchesPanel />, fake().client)
    const watching = within(await screen.findByRole('region', { name: 'Watching' }))
    expect(watching.getByText('Stripe')).toBeInTheDocument()
    fireEvent.click(watching.getByRole('button', { name: 'Needs follow-up' }))
    expect(watching.queryByText('Stripe')).not.toBeInTheDocument()
    expect(watching.getByText('Acme quote')).toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Done' })).toHaveTextContent('Finlytics')
  })

  it('stops a watch', async () => {
    const { client, service } = fake()
    renderWithApi(<WatchesPanel />, client)
    fireEvent.click(await screen.findByRole('button', { name: 'Stop watching Stripe' }))
    await waitFor(() => expect(service.stop).toHaveBeenCalledWith(1))
  })

  it('hands a follow-up request to Chat', async () => {
    const navigate = vi.fn()
    renderWithApi(
      <NavigationContext value={navigate}>
        <WatchesPanel />
      </NavigationContext>,
      fake().client,
    )
    fireEvent.click(await screen.findByRole('button', { name: 'Draft follow-up' }))
    expect(navigate).toHaveBeenCalledWith('chat')
    const draft = takeChatDraft()
    expect(draft).toContain('watch #2')
    expect(draft).toContain('sales@acme.io')
    expect(draft).toContain('watch_followup_draft')
  })

  it('watches or dismisses a suggestion (thread only, from the sent date)', async () => {
    const { client, service } = fake()
    renderWithApi(<WatchesPanel />, client)
    fireEvent.click(await screen.findByRole('button', { name: `Watch ${suggestion.label}` }))
    await waitFor(() =>
      expect(service.create).toHaveBeenCalledWith({
        kind: 'job',
        label: suggestion.label,
        thread_id: 't9',
        contact: 'jobs@northwind.com',
        since: suggestion.sent_at,
      }),
    )
    fireEvent.click(screen.getByRole('button', { name: `Dismiss ${suggestion.label}` }))
    await waitFor(() => expect(service.dismiss).toHaveBeenCalledWith('t9'))
  })
})
