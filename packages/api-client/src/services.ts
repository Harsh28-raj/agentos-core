import type { Http } from './http'
import { readSse } from './sse'
import type {
  ChatAttachment,
  ApprovalAction,
  AppUsageSummary,
  CalendarAgenda,
  ChatReply,
  ContentResult,
  ExtensionsOverview,
  ExtensionView,
  FastAnswer,
  FileResult,
  FileSearchOptions,
  GoogleDesktopStart,
  GoogleStatus,
  HealthReport,
  HistoryResponse,
  InstallApproval,
  KeyResult,
  LoginResponse,
  MailCode,
  MailDigest,
  MailTriage,
  AppNotification,
  BriefSummaryEvent,
  MorningBrief,
  NewWatch,
  Watch,
  WatchSuggestion,
  LogEntry,
  Metrics,
  Provider,
  RegistryOverview,
  SearchIntent,
  SearchResults,
  SearchStatus,
  SettingsView,
  SettingValues,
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
    /** POST /chat/stream and call `onEvent` for every Server-Sent Event.
     *  `attachments` are files uploaded since the last message, so the agents know about them. */
    async stream(
      threadId: string,
      message: string,
      onEvent: (event: StreamEvent) => void,
      attachments: ChatAttachment[] = [],
    ): Promise<void> {
      const body = { message, thread_id: threadId, ...(attachments.length ? { attachments } : {}) }
      const response = await http.send('POST', '/chat/stream', body)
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
    healthReport: () => http.get<HealthReport>('/health/report'),
    appUsage: (period: 'day' | 'week') => http.get<AppUsageSummary>(`/app-usage/summary?period=${period}`),
  }
}

export function createIntegrationsService(http: Http) {
  return {
    googleStatus: () => http.get<GoogleStatus>('/integrations/google/status'),
    googleAuthorize: () => http.post<{ url: string }>('/integrations/google/authorize'),
    googleComplete: (code: string, state: string) =>
      http.post<{ connected: boolean }>('/integrations/google/complete', { code, state }),
    googleDisconnect: () => http.delete<{ connected: boolean }>('/integrations/google'),
    /** Desktop only (SPEC-P5.1b): opens Google's consent page in the default browser; poll `googleStatus` after. */
    googleDesktopStart: () => http.post<GoogleDesktopStart>('/integrations/google/desktop/start'),
  }
}

function fileFilters({ exts, after, before }: FileSearchOptions): string {
  const parts: string[] = []
  if (exts?.length) parts.push(`exts=${encodeURIComponent(exts.join(','))}`)
  if (after !== undefined) parts.push(`after=${after}`)
  if (before !== undefined) parts.push(`before=${before}`)
  return parts.map((part) => `&${part}`).join('')
}

/** Search (SPEC-P4.5): filenames on every drive, contents of the chosen folders, opening a result. */
export function createSearchService(http: Http) {
  const q = (text: string, limit: number) => `q=${encodeURIComponent(text)}&limit=${limit}`
  return {
    /** `text` may be empty when a filter is given (SPEC-P4.4): then the newest matches are listed. */
    files: (text: string, options: FileSearchOptions = {}) =>
      http.get<SearchResults<FileResult>>(`/search/files?${q(text, options.limit ?? 50)}${fileFilters(options)}`),
    /** What a plain-language query means; `model` asks the model too (only when a key is set). */
    understand: (text: string, model = false) =>
      http.get<SearchIntent>(`/search/understand?q=${encodeURIComponent(text)}&model=${model}`),
    content: (text: string, limit = 20) => http.get<SearchResults<ContentResult>>(`/search/content?${q(text, limit)}`),
    status: () => http.get<SearchStatus>('/search/status'),
    /** 204 without a body: `send`, not the JSON helpers. */
    open: async (path: string, action: 'open' | 'reveal'): Promise<void> => {
      await http.send('POST', '/search/open', { path, action })
    },
  }
}

/** Calendar agenda (SPEC-P5.4a): events and free slots for today or tomorrow. */
export function createCalendarService(http: Http) {
  return {
    agenda: (day: 'today' | 'tomorrow' = 'today') => http.get<CalendarAgenda>(`/calendar/agenda?day=${day}`),
  }
}

/** Mail: the redacted past-day digest (SPEC-P5.2a), the model's triage + summary (SPEC-P5.2b) and, on desktop, the
 *  OTP card's codes. */
export function createMailService(http: Http) {
  return {
    digest: (hours = 24) => http.get<MailDigest>(`/mail/digest?hours=${hours}`),
    triage: (hours = 24) => http.get<MailTriage>(`/mail/triage?hours=${hours}`),
    codes: () => http.get<{ connected: boolean; codes: MailCode[] }>('/mail/codes'),
  }
}

/** Watches (SPEC-P5.3, desktop only): what to wait for in the user's mail. */
export function createWatchesService(http: Http) {
  return {
    list: () => http.get<{ watches: Watch[] }>('/watches'),
    create: (watch: NewWatch) => http.post<Watch>('/watches', watch),
    stop: (id: number) => http.post<Watch>(`/watches/${id}/stop`),
    suggestions: () => http.get<{ connected: boolean; suggestions: WatchSuggestion[] }>('/watches/suggestions'),
    dismiss: async (threadId: string) => {
      await http.send('POST', '/watches/suggestions/dismiss', { thread_id: threadId })
    },
  }
}

/** Morning Brief (SPEC-P6.5, desktop only): the card, then its summary as a stream. */
export function createBriefService(http: Http) {
  return {
    card: () => http.get<MorningBrief>('/brief'),
    /** GET /brief/summary and call `onEvent` for every frame (text chunks, then done or error). */
    async summary(onEvent: (event: BriefSummaryEvent) => void): Promise<void> {
      const response = await http.send('GET', '/brief/summary')
      if (!response.body) throw new Error('The server sent no stream')
      await readSse<BriefSummaryEvent>(response.body, onEvent)
    },
  }
}

/** In-app notifications (SPEC-P5.3, desktop only). */
export function createNotificationsService(http: Http) {
  return {
    unread: () => http.get<{ notifications: AppNotification[] }>('/notifications?unread=true'),
    markRead: async (id: number) => {
      await http.send('POST', `/notifications/${id}/read`)
    },
  }
}

/** Fast commands for the command palette (SPEC-P6.3): math and Start Menu apps, no model. */
export function createFastService(http: Http) {
  return {
    parse: (text: string) => http.post<FastAnswer>('/fast/parse', { text }),
    /** 204 without a body: `send`, not the JSON helpers. */
    openApp: async (id: string): Promise<void> => {
      await http.send('POST', '/fast/open-app', { id })
    },
  }
}

/** The Extensions page (SPEC-P2.6) and registry installs (SPEC-P3.3). */
export function createExtensionsService(http: Http) {
  const path = (id: string) => `/extensions/${encodeURIComponent(id)}`
  return {
    list: () => http.get<ExtensionsOverview>('/extensions'),
    setEnabled: (id: string, enabled: boolean) => http.put<ExtensionView>(`${path(id)}/enabled`, { enabled }),
    restart: (id: string) => http.post<ExtensionView>(`${path(id)}/restart`),
    logs: (id: string) => http.get<{ lines: string[] }>(`${path(id)}/logs`),
    setSecret: (id: string, name: string, value: string) =>
      http.put<ExtensionView>(`${path(id)}/secrets/${encodeURIComponent(name)}`, { value }),
    deleteSecret: (id: string, name: string) =>
      http.delete<ExtensionView>(`${path(id)}/secrets/${encodeURIComponent(name)}`),
    registry: (refresh = false) => http.get<RegistryOverview>(`/extensions/registry${refresh ? '?refresh=true' : ''}`),
    install: (id: string, approval: InstallApproval) => http.post<ExtensionView>('/extensions/install', { id, ...approval }),
    update: (id: string, approval: InstallApproval) => http.post<ExtensionView>(`${path(id)}/update`, approval),
    /** 204: no body. */
    uninstall: async (id: string): Promise<void> => {
      await http.send('DELETE', path(id))
    },
  }
}

export function createSettingsService(http: Http) {
  return {
    get: () => http.get<SettingsView>('/settings'),
    update: (values: { [K in keyof SettingValues]?: SettingValues[K] | null }) =>
      http.patch<SettingsView>('/settings', { values }),
    completeFirstRun: () => http.post<SettingsView>('/settings/first-run'),
    setKey: (provider: Provider, value: string) => http.put<KeyResult>(`/settings/keys/${provider}`, { value }),
    deleteKey: (provider: Provider) => http.delete<KeyResult>(`/settings/keys/${provider}`),
  }
}
