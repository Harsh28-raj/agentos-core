import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import type { ApiClient, StreamEvent } from 'api-client'
import type { ReactElement } from 'react'

import { ApiContext } from '../../lib/api/apiContextValue'
import type { BackendStatus } from '../../lib/tauri'
import { ChatPanel } from './ChatPanel'

const EMAIL = { tool: 'send_email', recipient: 'a@b.co', subject: 'Hi', body: 'Hello' }

function fakeChat() {
  return {
    threads: vi.fn(async () => ({ threads: [{ thread_id: 't_old', title: 'Old chat', created_at: null, updated_at: null }] })),
    renameThread: vi.fn(),
    history: vi.fn(async () => ({ history: [], pending: null })),
    clear: vi.fn(async () => ({ status: 'ok' })),
    approve: vi.fn(async () => ({ status: 'ok', reply: 'Email sent.' })),
    logs: vi.fn(),
    upload: vi.fn(),
    stream: vi.fn(async (_t: string, _m: string, onEvent: (e: StreamEvent) => void) => {
      onEvent({ type: 'hitl_pause', content: 'Send this email?', pending_args: EMAIL, interrupts: [{ id: 'i1', data: EMAIL }] })
    }),
  }
}

function renderPanel(client: ApiClient | null, status: BackendStatus | null = { state: 'ready' }): ReactElement {
  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const ui = (
    <QueryClientProvider client={queries}>
      <ApiContext value={{ status, client }}>
        <ChatPanel />
      </ApiContext>
    </QueryClientProvider>
  )
  render(ui)
  return ui
}

describe('ChatPanel', () => {
  beforeEach(() => localStorage.clear())

  it('lists conversations, streams a reply that pauses, and confirms the approval', async () => {
    const chat = fakeChat()
    renderPanel({ chat } as unknown as ApiClient)

    expect(await screen.findByText('Old chat')).toBeInTheDocument()
    expect(screen.getByText('What can I do for you?')).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText('Message'), { target: { value: 'email Ana' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send message' }))

    expect(await screen.findByText('Send this email?')).toBeInTheDocument()
    expect(screen.getByRole('group', { name: 'Actions waiting for your approval' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Approve' }))

    await waitFor(() => expect(chat.approve).toHaveBeenCalledWith(expect.stringMatching(/^t_/), 'CONFIRM', expect.objectContaining({ interruptIds: ['i1'] })))
    expect(await screen.findByText('Email sent.')).toBeInTheDocument()
    expect(chat.threads).toHaveBeenCalledTimes(3) // initial + after the turn + after the approval
  })

  it('shows "Reading <file>…" for an upload in a new, empty chat instead of the welcome', async () => {
    const chat = fakeChat()
    let finish: (value: { message: string; stored_file: null }) => void = () => {}
    chat.upload.mockReturnValue(new Promise((resolve) => (finish = resolve)))
    const { container } = render(
      <QueryClientProvider client={new QueryClient()}>
        <ApiContext value={{ status: { state: 'ready' }, client: { chat } as unknown as ApiClient }}>
          <ChatPanel />
        </ApiContext>
      </QueryClientProvider>,
    )
    expect(await screen.findByText('What can I do for you?')).toBeInTheDocument()

    const input = container.querySelector('input[type="file"]') as HTMLInputElement
    fireEvent.change(input, { target: { files: [new File(['x'], 'poster.jpeg', { type: 'image/jpeg' })] } })

    expect(await screen.findByText(/Reading poster\.jpeg/)).toBeInTheDocument()
    expect(screen.queryByText('What can I do for you?')).not.toBeInTheDocument()
    finish({ message: "File 'poster.jpeg' processed and saved to memory!", stored_file: null })
    expect(await screen.findByText(/processed and saved to memory/)).toBeInTheDocument()
  })

  it('toggles conversation history without clearing the draft', async () => {
    renderPanel({ chat: fakeChat() } as unknown as ApiClient)
    const history = await screen.findByRole('navigation', { name: 'Conversations' })
    const toggle = screen.getByRole('button', { name: 'Conversations' })
    const draft = screen.getByLabelText('Message')

    fireEvent.change(draft, { target: { value: 'what is next today?' } })
    fireEvent.click(toggle)
    expect(toggle).toHaveAttribute('aria-expanded', 'false')
    expect(history).not.toBeVisible()
    expect(draft).toHaveValue('what is next today?')

    fireEvent.click(toggle)
    expect(history).toBeVisible()
  })

  it('shows the backend state instead of the chat until it is ready', () => {
    renderPanel(null, { state: 'starting' })
    expect(screen.getByRole('status')).toHaveTextContent('Starting the assistant')
    expect(screen.queryByLabelText('Message')).not.toBeInTheDocument()
  })
})
