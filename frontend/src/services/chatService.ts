import { API_BASE_URL } from '../env'
import { ApiError, apiClient, authHeaders, errorMessage, notifyUnauthorized } from './apiClient'
import type { ApprovalAction, ChatReply, HistoryResponse, LogEntry, StreamEvent, Metrics, SystemStatus, ThreadSummary, Usage, UsageGroup, UsagePeriod, UsageSummary, WasteSummary } from '../types'

export const chatService = {
  threads: () => apiClient.get<{ threads: ThreadSummary[] }>('/chat/threads'),
  renameThread: (threadId: string, title: string) =>
    apiClient.patch<{ thread_id: string; title: string }>(`/chat/threads/${threadId}`, { title }),
  history: (threadId: string) => apiClient.get<HistoryResponse>(`/chat/history/${threadId}`),
  clear: (threadId: string) => apiClient.delete<{ status: string }>(`/chat/history/${threadId}`),
  /** `interruptIds` are the actions the user was shown; the server refuses (409) if they changed.
   *  `interruptId` names the action `updatedArgs` applies to (EDIT). */
  approve: (
    threadId: string,
    action: ApprovalAction,
    options: { updatedArgs?: Record<string, unknown>; interruptId?: string; interruptIds?: string[] } = {},
  ) =>
    apiClient.post<ChatReply & { status: string }>('/chat/approve', {
      thread_id: threadId,
      action,
      updated_args: options.updatedArgs,
      interrupt_id: options.interruptId,
      interrupt_ids: options.interruptIds,
    }),
  logs: (threadId: string) => apiClient.get<{ logs: LogEntry[] }>(`/logs/${threadId}`),
  systemStatus: () => apiClient.get<SystemStatus>('/system/status'),
  usage: () => apiClient.get<Usage>('/system/usage'),
  metrics: (days: number) => apiClient.get<Metrics>(`/system/metrics?days=${days}`),
  usageSummary: (period: UsagePeriod, by: UsageGroup) =>
    apiClient.get<UsageSummary>(`/usage/summary?period=${period}&by=${by}`),
  usageWaste: (period: UsagePeriod) => apiClient.get<WasteSummary>(`/usage/waste?period=${period}`),
  googleStatus: () => apiClient.get<{ configured: boolean; connected: boolean }>('/integrations/google/status'),
  googleAuthorize: () => apiClient.post<{ url: string }>('/integrations/google/authorize'),
  googleComplete: (code: string, state: string) =>
    apiClient.post<{ connected: boolean }>('/integrations/google/complete', { code, state }),
  googleDisconnect: () => apiClient.delete<{ connected: boolean }>('/integrations/google'),
  upload: (file: File) => {
    const form = new FormData()
    form.append('file', file)
    return apiClient.post<{ message: string; stored_file: string | null }>('/upload', form)
  },

  /** POST /chat/stream and call `onEvent` for every Server-Sent Event. */
  async stream(threadId: string, message: string, onEvent: (event: StreamEvent) => void): Promise<void> {
    const headers = authHeaders({ 'Content-Type': 'application/json' })
    const response = await fetch(`${API_BASE_URL}/chat/stream`, {
      method: 'POST',
      headers,
      body: JSON.stringify({ message, thread_id: threadId }),
    })
    notifyUnauthorized(response)
    if (!response.ok || !response.body) throw new ApiError(response.status, await errorMessage(response))

    const reader = response.body.getReader()
    const decoder = new TextDecoder()
    let buffer = ''
    for (;;) {
      const { value, done } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      const frames = buffer.split('\n\n')
      buffer = frames.pop() ?? ''
      for (const frame of frames) {
        const line = frame.split('\n').find((l) => l.startsWith('data: '))
        if (!line) continue
        try {
          onEvent(JSON.parse(line.slice(6)) as StreamEvent)
        } catch {
          // Ignore a malformed frame rather than aborting the whole stream
        }
      }
    }
  },
}
