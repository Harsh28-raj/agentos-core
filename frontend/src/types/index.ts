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
