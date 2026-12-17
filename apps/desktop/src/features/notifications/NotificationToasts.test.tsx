import { fireEvent, screen, waitFor } from '@testing-library/react'
import type { ApiClient, AppNotification } from 'api-client'
import { vi } from 'vitest'

import { renderWithApi } from '../../test/api'
import { NotificationToasts } from './NotificationToasts'

const note = (id: number, extra: Partial<AppNotification> = {}): AppNotification => ({
  id,
  kind: 'watch_reply',
  title: `Note ${id}`,
  body: 'HR <hr@x.com>: Interview invitation',
  priority: 'normal',
  link: 'watches',
  created_at: '2026-12-07T10:00:00+00:00',
  read: false,
  ...extra,
})

function fake(items: AppNotification[]) {
  const service = { unread: vi.fn(async () => ({ notifications: items })), markRead: vi.fn(async () => undefined) }
  return { client: { notifications: service } as unknown as ApiClient, service }
}

describe('NotificationToasts', () => {
  it('shows at most three, high priority marked', async () => {
    const { client } = fake([note(1, { priority: 'high' }), note(2), note(3), note(4)])
    renderWithApi(<NotificationToasts onOpen={vi.fn()} />, client)
    expect(await screen.findByText('Note 1')).toBeInTheDocument()
    expect(screen.getByText('Important ·')).toBeInTheDocument()
    expect(screen.queryByText('Note 4')).not.toBeInTheDocument()
  })

  it('never hides an important notification behind newer routine ones', async () => {
    const { client } = fake([note(9), note(8), note(7), note(6, { priority: 'high' })])
    renderWithApi(<NotificationToasts onOpen={vi.fn()} />, client)
    const titles = (await screen.findAllByRole('heading')).map((h) => h.textContent)
    expect(titles).toEqual(['Important ·Note 6', 'Note 9', 'Note 8'])
  })

  it('opens the linked panel and marks the notification read', async () => {
    const onOpen = vi.fn()
    const { client, service } = fake([note(5)])
    renderWithApi(<NotificationToasts onOpen={onOpen} />, client)
    fireEvent.click(await screen.findByRole('button', { name: 'Open' }))
    expect(onOpen).toHaveBeenCalledWith('watches')
    await waitFor(() => expect(service.markRead).toHaveBeenCalledWith(5))
  })

  it('dismisses without opening', async () => {
    const onOpen = vi.fn()
    const { client, service } = fake([note(6)])
    renderWithApi(<NotificationToasts onOpen={onOpen} />, client)
    fireEvent.click(await screen.findByRole('button', { name: 'Dismiss Note 6' }))
    await waitFor(() => expect(service.markRead).toHaveBeenCalledWith(6))
    expect(onOpen).not.toHaveBeenCalled()
  })

  it('renders nothing without unread notifications', async () => {
    const { client, service } = fake([])
    renderWithApi(<NotificationToasts onOpen={vi.fn()} />, client)
    await waitFor(() => expect(service.unread).toHaveBeenCalled())
    expect(screen.queryByRole('region', { name: 'Notifications' })).not.toBeInTheDocument()
  })
})
