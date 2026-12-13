export type ApprovalAction = 'CONFIRM' | 'REJECT' | 'EDIT'

/** Payload of the tool's interrupt(): what is waiting for approval. */
export interface InterruptData {
  tool?: string
  action?: string
  message?: string
  [key: string]: unknown
}

/** One action waiting for approval. `id` identifies it when approving or editing. */
export interface PendingAction {
  id: string
  data: InterruptData
}

export interface ChatReply {
  reply: string
  hitl_interrupt?: boolean
  interrupt_data?: InterruptData
  /** Every pending action. Approve / Reject applies to all of them, so all must be shown. */
  interrupts?: PendingAction[]
  pending_count?: number
  error?: boolean
}

/** A file uploaded before a chat message; images carry the name the server stored them under. */
export interface ChatAttachment {
  name: string
  stored_file: string | null
}

export interface HistoryResponse {
  history: { role: 'user' | 'assistant'; content: string }[]
  pending: ChatReply | null
  busy?: boolean
}

export type StreamEvent =
  | { type: 'thinking' | 'error'; content: string }
  | { type: 'route'; content: string; agent: string }
  | { type: 'tool_start'; tool: string; content: string; input: unknown }
  | { type: 'tool_end'; tool: string; content: string; output: string; status?: 'completed' | 'failed' }
  | { type: 'token'; content: string }
  | {
      type: 'hitl_pause'
      content: string
      tool?: string
      pending_args: InterruptData
      interrupts?: PendingAction[]
      pending_count?: number
    }
  | { type: 'done'; reply: string; tokens: { input: number; output: number; total: number } }

/** One conversation in the history sidebar. */
export interface ThreadSummary {
  thread_id: string
  title: string
  created_at: string | null
  updated_at: string | null
}

export interface LogEntry {
  id: number
  run_id: string
  tool_name: string | null
  tool_input: unknown
  tool_output: { output?: string } | null
  status: string
  action_taken: string | null
  original_args: Record<string, unknown> | null
  modified_args: Record<string, unknown> | null
  human_feedback: string | null
  created_at: string | null
}

export interface Usage {
  messages_today: number
  daily_message_quota: number
  tokens_today: number
  chat_per_minute: number
  resets_in_seconds: number
}

export interface Metrics {
  days: { date: string; turns: number; tokens: number; avg_latency_ms: number | null }[]
  totals: {
    turns?: number
    tokens?: number
    avg_latency_ms?: number | null
    p95_latency_ms?: number | null
    approvals_requested?: number
    errors?: number
    fallback_turns?: number
    tool_calls?: number
  }
  top_tools: { tool: string; count: number }[]
  langsmith: boolean
}

export type UsagePeriod = 'day' | 'week' | 'month'
export type UsageGroup = 'source' | 'model' | 'project' | 'day'

export interface UsageBucket {
  requests: number
  input_tokens: number
  output_tokens: number
  cache_read_tokens: number
  cache_write_tokens: number
  cost_usd: number
  unpriced_requests: number
  cache_savings_usd: number
}

/** GET /usage/summary (AI usage tracker). Costs are API-equivalent list prices. */
export interface UsageSummary {
  period: UsagePeriod
  by: UsageGroup
  timezone: string
  start: string
  end: string
  now: string
  totals: UsageBucket | null
  breakdown: (UsageBucket & { key: string })[]
  forecast_cost_usd: number | null
  budget: {
    limit_usd: number
    spent_usd: number
    percent: number
    status: 'ok' | 'warning' | 'over'
    forecast_status: 'ok' | 'warning' | 'over' | null
  } | null
  claude_code: boolean
  cost_basis?: string
}

/** GET /usage/waste: where the caller could save (waste detector, vision §3.5 Level 2). Upper-bound estimates. */
export interface WasteInsight {
  detector: 'bloated_context' | 'low_cache' | 'unused_cache_writes' | 'big_model_small_job'
  title: string
  evidence: string
  wasted_tokens: number
  wasted_usd: number
  fix: string
  scope: string
}

export interface WasteSummary {
  period: UsagePeriod
  note?: string
  insights: WasteInsight[]
  more: number
  wasted_usd: number
  spent_usd: number
  share: number
}

export type HealthStatus = 'ok' | 'info' | 'warning' | 'critical' | 'unknown'

/** One finding of GET /health/report (SPEC-P2.5): what was measured and what to do. */
export interface HealthFinding {
  rule: 'disk_full' | 'ram_high' | 'cpu_hog' | 'startup_apps' | 'battery_worn'
  severity: 'info' | 'warning' | 'critical'
  title: string
  evidence: string
  fix: string
}

/** GET /health/report: laptop health from the core's collectors (desktop mode only). */
export interface HealthReport {
  status: HealthStatus
  checked_at: string | null
  metrics: {
    sampled_at: string
    cpu_percent: number
    ram_percent: number
    ram_used_bytes: number
    ram_total_bytes: number
    disks: { mount: string; percent: number; used_bytes: number; total_bytes: number }[]
    battery_percent: number | null
    battery_plugged: boolean | null
    battery_health_percent: number | null
  } | null
  top_processes: { name: string; pid: number; cpu_percent: number; rss_bytes: number | null }[]
  startup_apps: string[] | null
  findings: HealthFinding[]
  reason?: string
}

/** GET /app-usage/summary (SPEC-P6.4): screen time from the foreground-window collector. Titles are never stored. */
export interface AppUsageSummary {
  available: boolean
  reason: string | null
  period: 'day' | 'week'
  screen_time_s: number
  apps: { app: string; seconds: number; share: number; sessions: number }[]
  days: { date: string; seconds: number }[]
}

/** POST /fast/parse (SPEC-P6.3): answers that need no model. App ids are opaque (never paths). */
export interface FastAnswer {
  math: { expression: string; display: string } | null
  apps: { id: string; name: string }[]
}

/** One filename hit of GET /search/files (SPEC-P4.5). `highlights` are [start, end) spans of `path`. */
export interface FileResult {
  path: string
  name: string
  folder: string
  ext: string
  is_dir: boolean
  size: number
  modified: number
  highlights: [number, number][]
}

/** One document of GET /search/content: the best passage of a chosen-folder document. */
export interface ContentResult {
  path: string
  name: string
  folder: string
  snippet: string
  score: number
  matched_by: ('keyword' | 'meaning')[]
}

export interface SearchResults<T> {
  available: boolean
  reason: string | null
  results: T[]
  keyword_only?: boolean
}

/** GET /search/files filters (SPEC-P4.4). `after` / `before` are epoch seconds; `before` is exclusive. */
export interface FileSearchOptions {
  limit?: number
  exts?: string[]
  after?: number
  before?: number
}

/** GET /search/understand: what a plain-language query was understood as. Dates are local ISO dates, `before`
 * exclusive; `labels` are the chips to show. */
export interface SearchIntent {
  query: string
  types: string[]
  exts: string[]
  after: string | null
  before: string | null
  labels: string[]
  source: 'rules' | 'model' | 'plain'
  model_available: boolean
}

/** GET /search/status: what is indexed. `null` parts are off. */
export interface SearchStatus {
  available: boolean
  reason: string | null
  files: { files: number; folders: number; scanning: boolean; roots: { path: string; last_scan_at: number | null }[] } | null
  content: {
    documents: number
    chunks: number
    vectors: number
    folders: string[]
    last_indexed_at: number | null
    embeddings_available: boolean | null
  } | null
}

export type ExtensionState = 'stopped' | 'starting' | 'running' | 'crashed' | 'failed'

/** A permission in plain language (SPEC-P3.1); `full_trust` comes first when it applies. */
export interface PermissionView {
  id: string
  label: string
  description: string
  risk: 'low' | 'medium' | 'high'
}

/** One extension on the Extensions page (SPEC-P2.6): manifest facts, live state and call counts. */
export interface ExtensionView {
  id: string
  name: string
  version: string
  publisher: string
  description: string
  builtin: boolean
  enabled: boolean
  state: ExtensionState
  tools: string[]
  last_error: string | null
  recent_crashes: number
  missing_secrets: string[]
  /** True for `shell` or an executable server: the app cannot contain it (SPEC-P3.1). */
  full_trust: boolean
  /** Where the manifest asks to show the extension: a panel, or a slice of the radial menu (SPEC-P6.1). */
  ui_slot: 'panel' | 'radial' | null
  permissions: PermissionView[]
  /** Declared secrets; `set` says whether the keychain has a value. Values are never sent. */
  secrets: { name: string; description: string; set: boolean }[]
  usage: {
    calls: number
    tool_errors: number
    failures: number
    denied: number
    approved: number
    busy_s: number
    last_call_at: number | null
  }
}

/** GET /extensions: installed extensions and folders that could not be loaded (desktop mode only). */
export interface ExtensionsOverview {
  available: boolean
  reason: string | null
  extensions: ExtensionView[]
  problems: { id: string; folder: string; reason: string }[]
}

/** One release the registry offers (SPEC-P3.3), described for the install prompt. */
export interface RegistryEntry {
  id: string
  name: string
  version: string
  publisher: string
  description: string
  size: number
  permissions: PermissionView[]
  full_trust: boolean
  installed_version: string | null
  builtin: boolean
  update_available: boolean
}

/** GET /extensions/registry: `available` is false (with a reason) when the registry can't be read. */
export interface RegistryOverview {
  available: boolean
  reason: string | null
  entries: RegistryEntry[]
}

/** Exactly what the install prompt showed and the user accepted; the core refuses a release asking for more. */
export interface InstallApproval {
  version: string
  permissions: string[]
  full_trust: boolean
}

export interface ToolInfo {
  name: string
  status: 'ONLINE' | 'OFFLINE'
  detail: string
}

export interface SystemStatus {
  llm: { status: 'ONLINE' | 'OFFLINE'; model: string }
  checkpointer: string
  tools: ToolInfo[]
  active_tools: number
}
export interface User {
  id: string
  email: string
}

export interface LoginResponse {
  access_token: string
  token_type: string
  user: User
}

/** Desktop settings (SPEC-P1.6). `values` = set in config.toml, `effective` = in use now. */
export type KeyStatus = 'set' | 'not_set' | 'unavailable'
export type Provider = 'groq' | 'tavily' | 'openai' | 'anthropic' | 'google'

export interface SettingValues {
  groq_model: string
  default_timezone: string
  usage_budget_weekly_usd: number
  usage_budget_monthly_usd: number
  scheduler_enabled: boolean
  search_folders: string[]
  /** The "Desktop app" OAuth client for Google sign-in (SPEC-P5.1b); null until set. */
  google_client_id: string | null
}

export interface SettingsView {
  values: Partial<SettingValues>
  effective: SettingValues
  keys: Record<Provider, KeyStatus>
  first_run_complete: boolean
  data_dir: string
  config_file: string
  restart_required: boolean
}

export interface KeyResult {
  provider: Provider
  status: KeyStatus
  restart_required: boolean
}

/** One event of the day (SPEC-P5.4a); times are ISO strings in the user's timezone. */
export interface AgendaEvent {
  title: string
  start: string
  end: string
  all_day: boolean
  location: string | null
}

export interface FreeSlot {
  start: string
  end: string
  minutes: number
}

/** `GET /calendar/agenda`: today / tomorrow from the primary Google Calendar. */
export type CalendarAgenda =
  | { connected: true; day: 'today' | 'tomorrow'; date: string; timezone: string; events: AgendaEvent[]; free: FreeSlot[] }
  | { connected: false; day: 'today' | 'tomorrow'; events: []; free: [] }

export type MailClass = 'important' | 'fyi' | 'promo' | 'spam'

/** One message of the digest (SPEC-P5.2a); subject and snippet have login codes redacted. */
export interface MailItem {
  id: string
  sender: string
  subject: string
  snippet: string
  received: string
  class: Exclude<MailClass, 'spam'>
  /** Where the class came from: a Gmail label, the label rule for uncategorised mail, or the model (SPEC-P5.2b). */
  source: 'labels' | 'fallback' | 'model'
}

/** `GET /mail/digest`: the last `hours` of mail by class. */
export interface MailDigest {
  connected: boolean
  hours: number
  total: number
  counts: Partial<Record<MailClass, number>>
  messages: MailItem[]
}

/** `GET /mail/triage`: the digest with Important / FYI decided by the model, and a written summary.
 *  `triaged: false` = no model answered (label classes, no summary). */
export interface MailTriage extends MailDigest {
  triaged: boolean
  summary: string | null
}

export type WatchStatus = 'active' | 'followup_due' | 'followed_up' | 'replied' | 'stopped'
export type ReplyCategory = 'interview' | 'assignment' | 'rejection' | 'other'

/** What happened to a watch last (SPEC-P5.3). Mail text in it is redacted and untrusted. */
export type WatchEvent =
  | { type: 'reply'; message_id: string; thread_id: string; sender: string; subject: string; received: string; category: ReplyCategory; matched_by: 'thread' | 'domain' | 'company' }
  | { type: 'followup_due'; at: string }
  | { type: 'followup_drafted'; draft_id: string; at: string }

/** A watch: what to wait for in the user's mail (`GET /watches`). */
export interface Watch {
  id: number
  kind: 'job' | 'reply'
  label: string
  status: WatchStatus
  rules: { thread_id?: string; domain?: string; company?: string; contact?: string; since?: string }
  created_at: string
  last_checked: string | null
  last_event: WatchEvent | null
  followup_due_at: string | null
}

export interface NewWatch {
  kind: 'job' | 'reply'
  label: string
  thread_id?: string
  domain?: string
  company?: string
  contact?: string
  since?: string
}

/** A sent thread that seems to await an answer (`GET /watches/suggestions`). */
export interface WatchSuggestion {
  thread_id: string
  kind: 'job' | 'reply'
  label: string
  contact: string
  subject: string
  sent_at: string
}

/** An in-app notification (`GET /notifications`); `link` is a desktop panel id. */
export interface AppNotification {
  id: number
  kind: string
  title: string
  body: string
  priority: 'high' | 'normal'
  link: string | null
  created_at: string
  read: boolean
}

export type BriefStatus = 'ok' | 'pending' | 'not_connected' | 'unavailable'
type Section<T> = ({ status: 'ok' } & T) | { status: Exclude<BriefStatus, 'ok'> }

/** `GET /brief` (SPEC-P6.5): the day at a glance; a `pending` section is still loading (ask again shortly). */
export interface MorningBrief {
  date: string
  generated_at: string
  complete: boolean
  sections: {
    calendar: Section<{ events: { title: string; start: string; end: string; all_day: boolean }[]; next_free: { start: string; end: string; minutes: number } | null }>
    mail: Section<{ total: number; counts: Partial<Record<MailClass, number>>; important: { sender: string; subject: string }[] }>
    usage: Section<{ today_usd: number; today_requests: number; week_usd: number; budget_status: 'ok' | 'warning' | 'over' | null }>
    health: Section<{ level: string; warnings: { severity: 'warning' | 'critical'; title: string }[] }>
    watches: Section<{ followup_due: { id: number; label: string }[]; replies: { id: number; label: string; category: ReplyCategory; sender: string }[] }>
  }
}

/** One frame of `GET /brief/summary`. */
export type BriefSummaryEvent = { type: 'text'; text: string } | { type: 'done' } | { type: 'error'; message: string }

/** A login code for the OTP card (desktop UI only, never sent to the model). */
export interface MailCode {
  message_id: string
  sender: string
  code: string
  received: string
  expires_at: string
}

/** Google connection state (`/integrations/google/status`). */
export interface GoogleStatus {
  configured: boolean
  connected: boolean
}

/** Desktop Google sign-in started (SPEC-P5.1b): the consent URL and whether the backend opened the browser. */
export interface GoogleDesktopStart {
  url: string
  opened: boolean
}
