import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import type { StreamEvent, Usage } from 'api-client'
import type { ChatService } from 'chat-ui'

import { ChatPanel } from './ChatPanel'

function fakeChat(history: { role: 'user' | 'agent'; content: string }[] = []): ChatService {
  return {
    threads: vi.fn(),
    renameThread: vi.fn(),
    history: vi.fn(async () => ({ history, pending: null })),
    clear: vi.fn(async () => ({ status: 'ok' })),
    approve: vi.fn(),
    logs: vi.fn(),
    upload: vi.fn(),
    stream: vi.fn(async (_t: string, _m: string, onEvent: (e: StreamEvent) => void) => {
      onEvent({ type: 'token', content: 'Hi' })
      onEvent({ type: 'done', reply: 'Hello from the agent', tokens: { input: 1, output: 1, total: 2 } })
    }),
  } as unknown as ChatService
}

const usage = (messagesToday: number): Usage => ({
  messages_today: messagesToday,
  daily_message_quota: 20,
  tokens_today: 1200,
  chat_per_minute: 6,
  resets_in_seconds: 3700,
})

function renderPanel(chat: ChatService, quota: Usage | null = usage(3)) {
  return render(<ChatPanel chat={chat} threadId="t_1" onNewThread={vi.fn()} onActivity={vi.fn()} usage={quota} />)
}

describe('ChatPanel', () => {
  it('shows the stored conversation through the shared chat components', async () => {
    renderPanel(fakeChat([{ role: 'user', content: 'earlier question' }, { role: 'agent', content: '**bold** answer' }]))
    expect(await screen.findByText('earlier question')).toBeInTheDocument()
    expect(screen.getByText('bold').tagName).toBe('STRONG')
    expect(screen.getByText('3 of 20 messages today')).toBeInTheDocument()
  })

  it('fills the composer from a suggestion, sends it and shows the streamed reply', async () => {
    const chat = fakeChat()
    renderPanel(chat)
    fireEvent.click(await screen.findByRole('button', { name: /latest AI agent news/ }))
    const box = screen.getByRole('textbox', { name: 'Message' })
    expect(box).toHaveValue('Search the web for the latest AI agent news')
    fireEvent.click(screen.getByRole('button', { name: 'Send message' }))
    expect(await screen.findByText('Hello from the agent')).toBeInTheDocument()
    expect(chat.stream).toHaveBeenCalledWith('t_1', 'Search the web for the latest AI agent news', expect.any(Function), [])
    expect(box).toHaveValue('')
  })

  it('replaces the composer with the quota banner once today is used up', async () => {
    renderPanel(fakeChat(), usage(20))
    expect(await screen.findByText(/used all 20 messages for today/)).toBeInTheDocument()
    expect(screen.queryByRole('textbox', { name: 'Message' })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: /latest AI agent news/ })).toBeDisabled()
    expect(screen.getByRole('link', { name: /Install/ })).toHaveAttribute('target', '_blank')
  })

  it('shows a backend failure as an alert', async () => {
    const chat = fakeChat()
    chat.history = vi.fn(async () => {
      throw new TypeError('Failed to fetch')
    })
    renderPanel(chat)
    await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent(/Could not load history/))
  })
})
