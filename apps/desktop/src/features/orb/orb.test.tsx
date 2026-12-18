import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import type { ApiClient, StreamEvent } from 'api-client'
import { vi } from 'vitest'

import { renderWithApi } from '../../test/api'
import { DOUBLE_CLICK_MS, OrbButton } from './OrbButton'
import { OrbSection } from './OrbSection'
import { OrbRoot } from './OrbRoot'
import { isOrbEnabled, saveOrbEnabled } from './orbSetting'
import { QuickChat } from './QuickChat'

const EMAIL = { tool: 'send_email', recipient: 'a@b.co', subject: 'Hi', body: 'Hello' }

function fakeChat() {
  return {
    history: vi.fn(async (threadId: string) => ({ history: [], pending: null, threadId })),
    approve: vi.fn(async () => ({ status: 'ok', reply: 'Email sent.' })),
    stream: vi.fn(async (_t: string, _m: string, onEvent: (e: StreamEvent) => void) => {
      onEvent({ type: 'hitl_pause', content: 'Send this email?', pending_args: EMAIL, interrupts: [{ id: 'i1', data: EMAIL }] })
    }),
  }
}

describe('orb setting', () => {
  it('is on by default and remembers a change', () => {
    const data = new Map<string, string>()
    const storage = { getItem: (k: string) => data.get(k) ?? null, setItem: (k: string, v: string) => void data.set(k, v) }
    expect(isOrbEnabled(storage)).toBe(true)
    saveOrbEnabled(false, storage)
    expect(isOrbEnabled(storage)).toBe(false)
    saveOrbEnabled(true, storage)
    expect(isOrbEnabled(storage)).toBe(true)
  })

  it('the Settings toggle saves the choice and tells the shell', () => {
    localStorage.clear()
    const send = vi.fn(async () => {})
    render(<OrbSection send={send} />)
    const box = screen.getByRole('checkbox', { name: /Show the orb/ })
    expect(box).toBeChecked()
    fireEvent.click(box)
    expect(send).toHaveBeenCalledWith(false)
    expect(isOrbEnabled()).toBe(false)
  })
})

describe('OrbButton', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => vi.useRealTimers())

  function setup(unread = 0) {
    const props = { onExpand: vi.fn(), onOpenMain: vi.fn() }
    render(<OrbButton state="ready" unread={unread} {...props} />)
    return { ...props, button: screen.getByRole('button', { name: /quick chat/ }) }
  }

  it('a click expands after the double-click window', () => {
    const { button, onExpand, onOpenMain } = setup()
    fireEvent.click(button)
    expect(onExpand).not.toHaveBeenCalled()
    act(() => vi.advanceTimersByTime(DOUBLE_CLICK_MS))
    expect(onExpand).toHaveBeenCalledOnce()
    expect(onOpenMain).not.toHaveBeenCalled()
  })

  it('a double-click opens the app and does not expand', () => {
    const { button, onExpand, onOpenMain } = setup()
    fireEvent.click(button)
    fireEvent.click(button)
    fireEvent.doubleClick(button)
    act(() => vi.advanceTimersByTime(DOUBLE_CLICK_MS * 2))
    expect(onOpenMain).toHaveBeenCalledOnce()
    expect(onExpand).not.toHaveBeenCalled()
  })

  it('shows the unread badge only when there is something unread', () => {
    setup(0)
    expect(screen.queryByRole('status')).not.toBeInTheDocument()
  })

  it('caps the badge at 9+', () => {
    setup(12)
    expect(screen.getByRole('status', { name: '12 unread notifications' })).toHaveTextContent('9+')
  })
})

describe('QuickChat', () => {
  it('sends through the chat service and approves the paused action', async () => {
    const chat = fakeChat()
    renderWithApi(<QuickChat threadId="t_1" onNewChat={vi.fn()} onCollapse={vi.fn()} onOpenMain={vi.fn()} />, { chat } as unknown as ApiClient)
    fireEvent.change(screen.getByLabelText('Message'), { target: { value: 'email Ana' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send message' }))
    expect(await screen.findByText('Send this email?')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Approve' }))
    await waitFor(() => expect(chat.approve).toHaveBeenCalledWith(expect.stringMatching(/^t_/), 'CONFIRM', expect.anything()))
    expect(await screen.findByText('Email sent.')).toBeInTheDocument()
  })

  it('collapses on Esc and the header buttons, opens the app, and starts a new chat', async () => {
    const chat = fakeChat()
    const onCollapse = vi.fn()
    const onOpenMain = vi.fn()
    const onNewChat = vi.fn()
    renderWithApi(<QuickChat threadId="t_1" onNewChat={onNewChat} onCollapse={onCollapse} onOpenMain={onOpenMain} />, { chat } as unknown as ApiClient)
    await waitFor(() => expect(chat.history).toHaveBeenCalledOnce())
    fireEvent.keyDown(window, { key: 'Escape' })
    fireEvent.click(screen.getByRole('button', { name: 'Collapse' }))
    expect(onCollapse).toHaveBeenCalledTimes(2)
    fireEvent.click(screen.getByRole('button', { name: 'Open app' }))
    expect(onOpenMain).toHaveBeenCalledOnce()
    fireEvent.click(screen.getByRole('button', { name: 'New chat' }))
    expect(onNewChat).toHaveBeenCalledOnce()
  })
})

describe('OrbRoot', () => {
  it('keeps the conversation when the quick chat is collapsed and opened again, until a new chat (D-54)', async () => {
    const chat = fakeChat()
    const notifications = { unread: vi.fn(async () => ({ notifications: [] })) }
    renderWithApi(<OrbRoot />, { chat, notifications } as unknown as ApiClient)
    const open = async () => {
      fireEvent.click(screen.getByRole('button', { name: /quick chat/ }))
      return screen.findByRole('button', { name: 'Collapse' })
    }
    fireEvent.click(await open())
    await open()
    await waitFor(() => expect(chat.history).toHaveBeenCalledTimes(2))
    expect(chat.history.mock.calls[1]![0]).toBe(chat.history.mock.calls[0]![0])

    fireEvent.click(screen.getByRole('button', { name: 'New chat' }))
    await waitFor(() => expect(chat.history).toHaveBeenCalledTimes(3))
    expect(chat.history.mock.calls[2]![0]).not.toBe(chat.history.mock.calls[1]![0])
  })
})
