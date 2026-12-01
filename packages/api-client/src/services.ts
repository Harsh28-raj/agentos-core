import type { Http } from './http'
import { readSse } from './sse'
import type {
  ApprovalAction,
  ChatReply,
  HistoryResponse,
  LoginResponse,
  LogEntry,
  Metrics,
  StreamEvent,
  SystemStatus,
  ThreadSummary,
  Usage,
  UsageGroup,
  UsagePeriod,
  UsageSummary,
  User,
  WasteSummary,
} from './types'

export function createAuthService(http: Http) {
  return {
    login: (email: string, password: string) => http.post<LoginResponse>('/auth/login', { email, password }),
    register: (email: string, password: string) => http.post<{ user: User }>('/auth/register', { email, password }),
    getMe: () => http.get<User>('/auth/me'),
  }
}

export function createChatService(http: Http) {
  return {
    threads: () => http.get<{ threads: ThreadSummary[] }>('/chat/threads'),
    renameThread: (threadId: string, title: string) =>
      http.patch<{ thread_id: string; title: string }>(`/chat/threads/${threadId}`, { title }),
    history: (threadId: string) => http.get<HistoryResponse>(`/chat/history/${threadId}`),
    clear: (threadId: string) => http.delete<{ status: string }>(`/chat/history/${threadId}`),
    /** `interruptIds` are the actions the user was shown; the server refuses (409) if they changed.
     *  `interruptId` names the action `updatedArgs` applies to (EDIT). */
    approve: (
      threadId: string,
      action: ApprovalAction,
      options: { updatedArgs?: Record<string, unknown>; interruptId?: string; interruptIds?: string[] } = {},
    ) =>
      http.post<ChatReply & { status: string }>('/chat/approve', {
        thread_id: threadId,
        action,
        updated_args: options.updatedArgs,
        interrupt_id: options.interruptId,
        interrupt_ids: options.interruptIds,
      }),
    logs: (threadId: string) => http.get<{ logs: LogEntry[] }>(`/logs/${threadId}`),
    upload: (file: File) => {
      const form = new FormData()
      form.append('file', file)
      return http.post<{ message: string; stored_file: string | null }>('/upload', form)
    },
    /** POST /chat/stream and call `onEvent` for every Server-Sent Event. */
    async stream(threadId: string, message: string, onEvent: (event: StreamEvent) => void): Promise<void> {
      const response = await http.send('POST', '/chat/stream', { message, thread_id: threadId })
      if (!response.body) throw new Error('The server sent no stream')
      await readSse<StreamEvent>(response.body, onEvent)
    },
  }
}

export function createSystemService(http: Http) {
  return {
    status: () => http.get<SystemStatus>('/system/status'),
    usage: () => http.get<Usage>('/system/usage'),
    metrics: (days: number) => http.get<Metrics>(`/system/metrics?days=${days}`),
    usageSummary: (period: UsagePeriod, by: UsageGroup) =>
      http.get<UsageSummary>(`/usage/summary?period=${period}&by=${by}`),
    usageWaste: (period: UsagePeriod) => http.get<WasteSummary>(`/usage/waste?period=${period}`),
  }
}

export function createIntegrationsService(http: Http) {
  return {
    googleStatus: () => http.get<{ configured: boolean; connected: boolean }>('/integrations/google/status'),
    googleAuthorize: () => http.post<{ url: string }>('/integrations/google/authorize'),
    googleComplete: (code: string, state: string) =>
      http.post<{ connected: boolean }>('/integrations/google/complete', { code, state }),
    googleDisconnect: () => http.delete<{ connected: boolean }>('/integrations/google'),
  }
}
