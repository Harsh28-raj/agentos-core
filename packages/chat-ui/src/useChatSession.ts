import { type ApiClient, ApiError } from 'api-client'
import { useCallback, useEffect, useRef, useState } from 'react'

import { applyReply, applyStreamEvent, type ChatState, type Decision, EMPTY_STATE, message } from './model'

export type ChatService = ApiClient['chat']

interface Options {
  /** Injected (web: env URL + JWT; desktop: the local sidecar). `null` while the backend is not ready. */
  chat: ChatService | null
  threadId: string
  /** Called after anything that changes stored data (refresh thread lists, logs, usage). */
  onActivity?: () => void
}

const errorText = (err: unknown, fallback: string) => (err instanceof Error ? err.message : fallback)

/** The chat controller shared by both apps: history, streaming send, approvals, clear, upload. Layout-free. */
export function useChatSession({ chat, threadId, onActivity }: Options) {
  const [state, setState] = useState<ChatState>(EMPTY_STATE)
  const [busy, setBusy] = useState(false)
  const [reloadKey, setReloadKey] = useState(0)
  const activity = useRef(onActivity)
  /** Counts sends: a history load that finishes after a send started must not overwrite that turn. */
  const turns = useRef(0)
  useEffect(() => {
    activity.current = onActivity
  }, [onActivity])

  const note = useCallback((content: string, tone: 'error' | 'info') => {
    setState((s) => ({ ...s, messages: [...s.messages, message('system', content, tone)] }))
  }, [])

  // Load the stored conversation and any action still waiting for approval
  useEffect(() => {
    if (!chat) return
    let cancelled = false
    const turnsAtStart = turns.current
    chat
      .history(threadId)
      .then((res) => {
        if (cancelled || turns.current !== turnsAtStart) return
        const messages = res.history.map((h) => message(h.role === 'user' ? 'user' : 'agent', h.content))
        if (res.busy) messages.push(message('system', 'A previous request is still running. Refresh in a moment to see its result.', 'info'))
        const pending = res.pending ? applyReply(EMPTY_STATE, { ...res.pending, reply: '' }).pending : null
        setState({ messages, pending, status: '' })
      })
      .catch((err) => {
        if (cancelled || turns.current !== turnsAtStart) return
        const text = err instanceof ApiError ? err.message : 'Could not load history. Is the assistant running?'
        setState({ ...EMPTY_STATE, messages: [message('system', text, 'error')] })
      })
    return () => {
      cancelled = true
    }
  }, [chat, threadId, reloadKey])

  const finish = useCallback(() => {
    setBusy(false)
    setState((s) => ({ ...s, status: '' }))
    activity.current?.()
  }, [])

  const send = useCallback(
    async (raw: string) => {
      const text = raw.trim()
      if (!chat || busy || !text) return
      const agentId = message('agent', '').id
      let streamed = ''
      turns.current += 1
      setBusy(true)
      setState((s) => ({ ...s, messages: [...s.messages, message('user', text)], status: 'Thinking' }))
      try {
        await chat.stream(threadId, text, (event) => {
          if (event.type === 'token') streamed += event.content
          setState((s) => applyStreamEvent(s, event, agentId, streamed))
        })
      } catch (err) {
        note(errorText(err, 'Connection failed. Is the assistant running?'), 'error')
      } finally {
        finish()
      }
    },
    [chat, busy, threadId, note, finish],
  )

  const decide = useCallback(
    async ({ action, updatedArgs, interruptId }: Decision) => {
      if (!chat) return
      setBusy(true)
      setState((s) => ({ ...s, status: action === 'REJECT' ? 'Cancelling' : 'Running the approved action' }))
      // The ids of the actions on screen: the server refuses (409) if the pending set changed meanwhile
      const shown = (state.pending ?? []).map((a) => a.id).filter(Boolean)
      try {
        const reply = await chat.approve(threadId, action, {
          updatedArgs,
          interruptId: interruptId || undefined,
          interruptIds: shown.length ? shown : undefined,
        })
        setState((s) => applyReply(s, reply))
      } catch (err) {
        note(errorText(err, 'Approval failed'), 'error')
        if (err instanceof ApiError && err.status === 409) setReloadKey((k) => k + 1)
      } finally {
        finish()
      }
    },
    [chat, threadId, state.pending, note, finish],
  )

  /** Deletes the conversation (the caller asks for confirmation first). */
  const clear = useCallback(async () => {
    if (!chat || busy) return
    try {
      await chat.clear(threadId)
      setState(EMPTY_STATE)
      activity.current?.()
    } catch (err) {
      note(errorText(err, 'Could not delete the conversation'), 'error')
    }
  }, [chat, busy, threadId, note])

  const upload = useCallback(
    async (file: File) => {
      if (!chat) return
      setBusy(true)
      setState((s) => ({ ...s, status: `Reading ${file.name}` }))
      try {
        const res = await chat.upload(file)
        const stored = res.stored_file ? ` Ask the vision agent about it using the name ${res.stored_file}.` : ''
        note(`${res.message}${stored}`, 'info')
      } catch (err) {
        note(errorText(err, 'Upload failed'), 'error')
      } finally {
        finish()
      }
    },
    [chat, note, finish],
  )

  return { ...state, busy, send, decide, clear, upload, reload: () => setReloadKey((k) => k + 1) }
}
