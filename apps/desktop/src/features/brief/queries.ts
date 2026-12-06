import { useQuery } from '@tanstack/react-query'
import type { BriefSummaryEvent } from 'api-client'
import { useEffect, useState } from 'react'

import { requireClient } from '../../lib/api/requireClient'
import { useApi } from '../../lib/api/useApi'

/** Pending sections finish in the background in the core; ask again soon. A complete card refreshes slowly. */
const PENDING_POLL_MS = 3_000
const CARD_REFRESH_MS = 5 * 60_000

export const briefKeys = { card: () => ['brief', 'card'] as const }

export function useBrief() {
  const { client } = useApi()
  return useQuery({
    queryKey: briefKeys.card(),
    queryFn: () => requireClient(client).brief.card(),
    enabled: Boolean(client),
    refetchInterval: (query) => (query.state.data?.complete === false ? PENDING_POLL_MS : CARD_REFRESH_MS),
  })
}

export type SummaryState = { status: 'idle' | 'streaming' | 'done' } | { status: 'error'; message: string }

/** Streams the written brief once `ready` (the card is complete): text grows chunk by chunk (SPEC-P6.5). */
export function useBriefSummary(ready: boolean) {
  const { client } = useApi()
  const [text, setText] = useState('')
  const [state, setState] = useState<SummaryState>({ status: 'idle' })
  useEffect(() => {
    if (!ready || !client) return
    let live = true
    let first = true // a new stream replaces the old text on its first chunk (no setState in the effect body)
    const onEvent = (event: BriefSummaryEvent) => {
      if (!live) return
      if (event.type === 'text') {
        const restart = first
        first = false
        setText((current) => (restart ? event.text : current + event.text))
        setState({ status: 'streaming' })
      } else if (event.type === 'done') setState({ status: 'done' })
      else setState({ status: 'error', message: event.message })
    }
    client.brief.summary(onEvent).catch((error: unknown) => {
      if (live) setState({ status: 'error', message: error instanceof Error ? error.message : 'The summary failed.' })
    })
    return () => {
      live = false
    }
  }, [ready, client])
  return { text, state }
}
