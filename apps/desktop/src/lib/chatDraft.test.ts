import { vi } from 'vitest'

import { onChatDraft, setChatDraft, takeChatDraft } from './chatDraft'

describe('chat draft', () => {
  it('is read once and tells an open Chat panel about new drafts', () => {
    const listener = vi.fn()
    const stop = onChatDraft(listener)
    setChatDraft('Using Notes: ')
    expect(listener).toHaveBeenCalledOnce()
    expect(takeChatDraft()).toBe('Using Notes: ')
    expect(takeChatDraft()).toBe('')
    stop()
    setChatDraft('later')
    expect(listener).toHaveBeenCalledOnce()
    expect(takeChatDraft()).toBe('later')
  })
})
