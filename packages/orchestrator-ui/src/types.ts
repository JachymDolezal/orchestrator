// ── Chat item types ───────────────────────────────────────────────────────────

export type TextMessage = {
  kind: 'text'
  role: 'user' | 'assistant'
  content: string
  streaming?: boolean
}

export type ApprovalMessage = {
  kind: 'approval'
  request_id: string
  tool: string
  args: Record<string, unknown>
  risk: string
  approver_role: string
  /** pending = waits for this user (medium risk); waiting_external = waits for
   * the approver group (high risk), which its requester may withdraw. */
  state: 'pending' | 'approved' | 'rejected' | 'waiting_external' | 'withdrawn' | 'expired'
  decided_by?: string
  /** When a high-risk request stops waiting; null = it never expires. */
  expires_at?: string | null
}

export type ToolCallMessage = {
  kind: 'tool_call'
  call_id: string
  tool: string
  args: Record<string, unknown>
  result?: string
  done: boolean
}

export type ChatItem = TextMessage | ApprovalMessage | ToolCallMessage

// ── Hook API ──────────────────────────────────────────────────────────────────

export interface OrchestratorChatOptions {
  orchestratorUrl: string
  apiKey: string
  /** Agent ID to attach to newly created sessions. Omit it for sessions
   * without an agent. `''` means the agent is not known yet (still being
   * looked up): nothing is sent, and no session is created, until it is. */
  agentId?: string
  /** sessionStorage key used to persist the active session across page reloads.
   * Default: 'orchestrator-session-id', plus ':<agentId>' when an agent is
   * given, so each agent keeps its own conversation. */
  sessionStorageKey?: string
}

export interface OrchestratorChatReturn {
  /** All chat items (text messages, tool call badges, approval cards) in order. */
  items: ChatItem[]
  /** True while the SSE stream is open and the agent is processing. */
  busy: boolean
  /** True after a `session.iteration_limit` event — the session cannot accept new messages. */
  iterationLimitReached: boolean
  /** True while `agentId` is `''`: the agent is not known yet, so `send` does nothing. */
  agentPending: boolean
  /** Active session ID, or null if no session has been created yet. */
  sessionId: string | null
  /** Send a user message and open an SSE stream for the response. */
  send: (text: string) => Promise<void>
  /** Resolve a medium-risk approval card. */
  confirm: (requestId: string, approved: boolean, args?: Record<string, unknown>) => Promise<void>
  /** Take back your own high-risk request while it waits for an approver; the tool does not run. */
  withdraw: (requestId: string) => Promise<void>
  /** Abort the current stream and send a cancel request to the orchestrator. */
  cancel: () => Promise<void>
  /** Hard-reset: abort stream, clear items, discard session. */
  clear: () => void
  /** Summarize the current conversation into a new session and continue. */
  summarize: () => Promise<void>
  /** Load a previous session: fetches its message history and makes it active. */
  loadSession: (sessionId: string) => Promise<void>
  /** True while the initial history is being fetched on mount or after loadSession. */
  isLoadingHistory: boolean
}

// ── Agents ────────────────────────────────────────────────────────────────────

/** An agent a user may choose: the orchestrator's `GET /agents` entries fit
 * as they are, and so do a platform's own lists of them. */
export interface AgentOption {
  agent_id: string
  name: string
  /** One line saying what the agent is for. */
  description?: string
}

// ── Sessions list ─────────────────────────────────────────────────────────────

export interface OrchestratorSessionSummary {
  session_id: string
  state: string
  created_at: string
  updated_at?: string
  message_count: number
  /** First user message, truncated. Empty string if no messages yet. */
  preview: string
  /** Owner of the session. Only meaningfully distinct from the caller when
   * the caller holds an admin-tier role — GET /sessions returns everyone's
   * sessions for admins, own-only otherwise. */
  user_id?: string | null
}

export interface UseOrchestratorSessionsOptions {
  orchestratorUrl: string
  apiKey: string
}

export interface UseOrchestratorSessionsReturn {
  sessions: OrchestratorSessionSummary[]
  loading: boolean
  refresh: () => Promise<void>
  /** null when deleted, otherwise the reason to show the user. */
  deleteSession: (sessionId: string) => Promise<string | null>
}

// ── SSE event payload types (informational) ───────────────────────────────────

export type TextDeltaPayload       = { text: string }
export type ToolCallStartedPayload = { call_id: string; tool: string; args: Record<string, unknown> }
export type ToolCallResultPayload  = { call_id: string; tool: string; result: unknown }
export type ApprovalCreatedPayload = { request_id: string; tool: string; args: Record<string, unknown>; risk: string; approver_role: string; call_id: string }
export type ApprovalResolvedPayload = { request_id: string; decision: 'approved' | 'rejected' | 'time_out' | 'withdrawn'; decided_by: string }
export type SessionCompletedPayload = { message: string }
export type SessionIterationLimitPayload = { message: string }
export type ErrorPayload           = { message: string }
