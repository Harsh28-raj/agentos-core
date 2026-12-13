import { act, fireEvent, render, renderHook, screen, waitFor } from '@testing-library/react'
import { ApiError, type StreamEvent } from 'api-client'

import { ApprovalCard } from './components/ApprovalCard'
import { Markdown } from './components/Markdown'
import { applyStreamEvent, EMPTY_STATE, stripEmoji } from './model'
import { type ChatService, useChatSession } from './useChatSession'

const EMAIL = { tool: 'send_email', recipient: 'a@b.co', subject: 'Hi', body: 'Hello' }

describe('applyStreamEvent', () => {
  it('streams tokens into one agent message, then the final reply replaces them', () => {
    let s = applyStreamEvent(EMPTY_STATE, { type: 'thinking', content: '' }, 'a1', '')
    expect(s.status).toBe('Planning')
    s = applyStreamEvent(s, { type: 'tool_start', tool: 'web_search', content: '', input: {} }, 'a1', '')
    expect(s.status).toBe('Using web search')
    s = applyStreamEvent(s, { type: 'token', content: 'Hel' }, 'a1', 'Hel')
    s = applyStreamEvent(s, { type: 'token', content: 'lo' }, 'a1', 'Hello')
    expect(s.messages).toEqual([{ id: 'a1', role: 'agent', content: 'Hello' }])
    s = applyStreamEvent(s, { type: 'done', reply: 'Final', tokens: { input: 1, output: 1, total: 2 } }, 'a1', 'Hello')
    expect(s.messages.map((m) => m.content)).toEqual(['Final'])
    expect(s.pending).toBeNull()
  })

  it('shows every pending action on a pause and errors as alerts', () => {
    const pause: StreamEvent = {
      type: 'hitl_pause',
      content: 'Approve?',
      pending_args: EMAIL,
      interrupts: [{ id: 'i1', data: EMAIL }, { id: 'i2', data: EMAIL }],
    }
    const paused = applyStreamEvent(EMPTY_STATE, pause, 'a1', '')
    expect(paused.pending?.map((p) => p.id)).toEqual(['i1', 'i2'])
    const failed = applyStreamEvent(EMPTY_STATE, { type: 'error', content: 'boom' }, 'a1', '')
    expect(failed.messages[0]).toMatchObject({ role: 'system', tone: 'error', content: 'boom' })
  })

  it('strips a leading emoji from server notices', () => {
    expect(stripEmoji('⏸️ Waiting for approval')).toBe('Waiting for approval')
  })
})

function fakeChat(overrides: Partial<ChatService> = {}): ChatService {
  return {
    threads: vi.fn(),
    renameThread: vi.fn(),
    history: vi.fn(async () => ({ history: [{ role: 'user' as const, content: 'earlier' }], pending: null })),
    clear: vi.fn(async () => ({ status: 'ok' })),
    approve: vi.fn(async () => ({ status: 'ok', reply: 'Sent.' })),
    logs: vi.fn(),
    upload: vi.fn(async () => ({ message: 'Stored.', stored_file: null })),
    stream: vi.fn(async (_t: string, _m: string, onEvent: (e: StreamEvent) => void) => {
      onEvent({ type: 'token', content: 'Hi' })
      onEvent({ type: 'done', reply: 'Hi there', tokens: { input: 1, output: 1, total: 2 } })
    }),
    ...overrides,
  } as unknown as ChatService
}

describe('useChatSession', () => {
  it('loads history, then sends and streams a reply', async () => {
    const chat = fakeChat()
    const onActivity = vi.fn()
    const { result } = renderHook(() => useChatSession({ chat, threadId: 't1', onActivity }))
    await waitFor(() => expect(result.current.messages.map((m) => m.content)).toEqual(['earlier']))
    await act(() => result.current.send('  hello  '))
    expect(chat.stream).toHaveBeenCalledWith('t1', 'hello', expect.any(Function), [])
    expect(result.current.messages.map((m) => m.content)).toEqual(['earlier', 'hello', 'Hi there'])
    expect(result.current.busy).toBe(false)
    expect(onActivity).toHaveBeenCalled()
  })

  it('keeps a turn sent before the history load finished', async () => {
    let finishHistory: (value: { history: never[]; pending: null }) => void = () => {}
    const chat = fakeChat({ history: vi.fn(() => new Promise((resolve) => { finishHistory = resolve })) as never })
    const { result } = renderHook(() => useChatSession({ chat, threadId: 't1' }))
    await act(() => result.current.send('hello'))
    await act(async () => finishHistory({ history: [], pending: null }))
    expect(result.current.messages.map((m) => m.content)).toEqual(['hello', 'Hi there'])
  })

  it('sends an uploaded file with the next message only, so the agents know about it', async () => {
    const chat = fakeChat({ upload: vi.fn(async () => ({ message: 'Stored.', stored_file: 'abc.jpeg' })) })
    const { result } = renderHook(() => useChatSession({ chat, threadId: 't1' }))
    await act(() => result.current.upload(new File(['x'], 'cat.jpeg')))
    expect(result.current.attachments).toEqual([{ name: 'cat.jpeg', stored_file: 'abc.jpeg' }])
    expect(result.current.messages.at(-1)?.content).toBe('Stored. Ask me about it in your next message.')
    await act(() => result.current.send('what is in it?'))
    expect(chat.stream).toHaveBeenLastCalledWith('t1', 'what is in it?', expect.any(Function), [
      { name: 'cat.jpeg', stored_file: 'abc.jpeg' },
    ])
    await act(() => result.current.send('and now?'))
    expect(chat.stream).toHaveBeenLastCalledWith('t1', 'and now?', expect.any(Function), [])
  })

  it('drops pending uploads when the conversation changes', async () => {
    const chat = fakeChat({ upload: vi.fn(async () => ({ message: 'Stored.', stored_file: null })) })
    const { result, rerender } = renderHook(({ threadId }) => useChatSession({ chat, threadId }), {
      initialProps: { threadId: 't1' },
    })
    await act(() => result.current.upload(new File(['x'], 'notes.pdf')))
    expect(result.current.attachments).toHaveLength(1)
    rerender({ threadId: 't2' })
    expect(result.current.attachments).toEqual([])
  })

  it('does nothing without a chat service (backend not ready)', async () => {
    const { result } = renderHook(() => useChatSession({ chat: null, threadId: 't1' }))
    await act(() => result.current.send('hello'))
    expect(result.current.messages).toEqual([])
  })

  it('reloads the thread when an approval is refused with 409', async () => {
    const chat = fakeChat({ approve: vi.fn(async () => Promise.reject(new ApiError(409, 'Already handled'))) })
    const { result } = renderHook(() => useChatSession({ chat, threadId: 't1' }))
    await waitFor(() => expect(chat.history).toHaveBeenCalledTimes(1))
    await act(() => result.current.decide({ action: 'CONFIRM' }))
    await waitFor(() => expect(chat.history).toHaveBeenCalledTimes(2))
  })
})

describe('ApprovalCard', () => {
  it('sends only edited fields with the action id', () => {
    const onDecide = vi.fn()
    render(<ApprovalCard actions={[{ id: 'i1', data: EMAIL }]} busy={false} onDecide={onDecide} />)
    fireEvent.click(screen.getByRole('button', { name: /Edit/ }))
    fireEvent.change(screen.getByLabelText('subject'), { target: { value: 'Hello again' } })
    fireEvent.click(screen.getByRole('button', { name: /Save & approve/ }))
    expect(onDecide).toHaveBeenCalledWith({ action: 'EDIT', updatedArgs: { subject: 'Hello again' }, interruptId: 'i1' })
  })

  it('shows an extension call and lets only its arguments be edited', () => {
    const onDecide = vi.fn()
    const data = {
      tool: 'extension_tool',
      action: 'Run extension tool',
      extension: 'Demo (demo-ext, user-installed)',
      extension_id: 'demo-ext',
      extension_tool: 'write',
      tool_description: 'Writes a file.',
      arguments_json: '{"path":"a.txt"}',
    }
    render(<ApprovalCard actions={[{ id: 'i1', data }]} busy={false} onDecide={onDecide} />)
    expect(screen.getByText('Run an extension tool')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: /Edit/ }))
    expect(screen.queryByRole('textbox', { name: 'extension tool' })).toBeNull()
    expect(screen.getByText('write')).toBeTruthy()
    const args = screen.getByLabelText('arguments json')
    expect(args.tagName).toBe('TEXTAREA')
    fireEvent.change(args, { target: { value: '{"path":"b.txt"}' } })
    fireEvent.click(screen.getByRole('button', { name: /Save & approve/ }))
    expect(onDecide).toHaveBeenCalledWith({
      action: 'EDIT',
      updatedArgs: { arguments_json: '{"path":"b.txt"}' },
      interruptId: 'i1',
    })
  })

  it('approves or rejects everything shown', () => {
    const onDecide = vi.fn()
    render(<ApprovalCard actions={[{ id: 'i1', data: EMAIL }, { id: 'i2', data: EMAIL }]} busy={false} onDecide={onDecide} />)
    fireEvent.click(screen.getByRole('button', { name: 'Reject all 2' }))
    expect(onDecide).toHaveBeenCalledWith({ action: 'REJECT' })
  })
})

describe('Markdown', () => {
  it('renders formatting but never javascript: links or raw HTML', () => {
    render(<Markdown text={'**bold** [x](javascript:alert(1)) <img src=x onerror=alert(1)>'} />)
    expect(screen.getByText('bold').tagName).toBe('STRONG')
    expect(document.querySelector('a[href^="javascript"]')).toBeNull()
    expect(document.querySelector('img')).toBeNull()
  })
})
