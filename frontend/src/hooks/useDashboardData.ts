import { useCallback, useEffect, useState } from 'react'
import { chatService } from '../services/chatService'
import type { LogEntry, SystemStatus, ThreadSummary, Usage } from '../types'

/** Audit log of one thread, re-fetched whenever `refreshKey` changes. */
export function useThreadLogs(threadId: string, refreshKey: number) {
  const [logs, setLogs] = useState<LogEntry[]>([])
  const [error, setError] = useState('')

  useEffect(() => {
    let cancelled = false
    // Tool rows are written in the background right after a turn, so give them a moment
    const timer = setTimeout(() => {
      chatService
        .logs(threadId)
        .then((res) => !cancelled && (setLogs(res.logs), setError('')))
        .catch((err) => !cancelled && setError(err instanceof Error ? err.message : 'Could not load logs'))
    }, refreshKey ? 400 : 0)
    return () => {
      cancelled = true
      clearTimeout(timer)
    }
  }, [threadId, refreshKey])

  return { logs, error }
}

/** Today's message count against the daily quota, refreshed after every turn. */
export function useUsage(refreshKey: number) {
  const [usage, setUsage] = useState<Usage | null>(null)
  useEffect(() => {
    let cancelled = false
    chatService
      .usage()
      .then((u) => !cancelled && setUsage(u))
      .catch(() => undefined)
    return () => {
      cancelled = true
    }
  }, [refreshKey])
  return usage
}

/** The user's conversations for the history sidebar, re-fetched whenever `refreshKey` changes. */
export function useThreads(refreshKey: number) {
  const [threads, setThreads] = useState<ThreadSummary[]>([])
  const [loaded, setLoaded] = useState(false)

  useEffect(() => {
    let cancelled = false
    chatService
      .threads()
      .then((res) => !cancelled && setThreads(res.threads))
      .catch(() => undefined) // the list is a convenience; chat keeps working without it
      .finally(() => !cancelled && setLoaded(true))
    return () => {
      cancelled = true
    }
  }, [refreshKey])

  return { threads, loaded, setThreads }
}

/** Live tool/integration status from GET /system/status, polled every minute. */
export function useSystemStatus(refreshKey = 0) {
  const [status, setStatus] = useState<SystemStatus | null>(null)
  const [error, setError] = useState('')

  const load = useCallback(() => {
    chatService
      .systemStatus()
      .then((res) => (setStatus(res), setError('')))
      .catch((err) => setError(err instanceof Error ? err.message : 'Backend unreachable'))
  }, [])

  useEffect(() => {
    load()
    const timer = setInterval(load, 60_000)
    return () => clearInterval(timer)
  }, [load, refreshKey])

  return { status, error, reload: load }
}
