import React from 'react';

type TextMessage = {
    kind: 'text';
    role: 'user' | 'assistant';
    content: string;
    streaming?: boolean;
};
type ApprovalMessage = {
    kind: 'approval';
    request_id: string;
    tool: string;
    args: Record<string, unknown>;
    risk: string;
    approver_role: string;
    /** pending = waits for this user (medium risk); waiting_external = waits for
     * the approver group (high risk), which its requester may withdraw. */
    state: 'pending' | 'approved' | 'rejected' | 'waiting_external' | 'withdrawn' | 'expired';
    decided_by?: string;
    /** When a high-risk request stops waiting; null = it never expires. */
    expires_at?: string | null;
};
type ToolCallMessage = {
    kind: 'tool_call';
    call_id: string;
    tool: string;
    args: Record<string, unknown>;
    result?: string;
    done: boolean;
};
type ChatItem = TextMessage | ApprovalMessage | ToolCallMessage;
interface OrchestratorChatOptions {
    orchestratorUrl: string;
    apiKey: string;
    /** Agent ID to attach to newly created sessions. Omit it for sessions
     * without an agent. `''` means the agent is not known yet (still being
     * looked up): nothing is sent, and no session is created, until it is. */
    agentId?: string;
    /** sessionStorage key used to persist the active session across page reloads.
     * Default: 'orchestrator-session-id', plus ':<agentId>' when an agent is
     * given, so each agent keeps its own conversation. */
    sessionStorageKey?: string;
}
interface OrchestratorChatReturn {
    /** All chat items (text messages, tool call badges, approval cards) in order. */
    items: ChatItem[];
    /** True while the SSE stream is open and the agent is processing. */
    busy: boolean;
    /** True after a `session.iteration_limit` event — the session cannot accept new messages. */
    iterationLimitReached: boolean;
    /** True while `agentId` is `''`: the agent is not known yet, so `send` does nothing. */
    agentPending: boolean;
    /** Active session ID, or null if no session has been created yet. */
    sessionId: string | null;
    /** Send a user message and open an SSE stream for the response. */
    send: (text: string) => Promise<void>;
    /** Resolve a medium-risk approval card. */
    confirm: (requestId: string, approved: boolean, args?: Record<string, unknown>) => Promise<void>;
    /** Take back your own high-risk request while it waits for an approver; the tool does not run. */
    withdraw: (requestId: string) => Promise<void>;
    /** Abort the current stream and send a cancel request to the orchestrator. */
    cancel: () => Promise<void>;
    /** Hard-reset: abort stream, clear items, discard session. */
    clear: () => void;
    /** Summarize the current conversation into a new session and continue. */
    summarize: () => Promise<void>;
    /** Load a previous session: fetches its message history and makes it active. */
    loadSession: (sessionId: string) => Promise<void>;
    /** True while the initial history is being fetched on mount or after loadSession. */
    isLoadingHistory: boolean;
}
/** An agent a user may choose: the orchestrator's `GET /agents` entries fit
 * as they are, and so do a platform's own lists of them. */
interface AgentOption {
    agent_id: string;
    name: string;
    /** One line saying what the agent is for. */
    description?: string;
}
interface OrchestratorSessionSummary {
    session_id: string;
    state: string;
    created_at: string;
    updated_at?: string;
    message_count: number;
    /** First user message, truncated. Empty string if no messages yet. */
    preview: string;
    /** Owner of the session. Only meaningfully distinct from the caller when
     * the caller holds an admin-tier role — GET /sessions returns everyone's
     * sessions for admins, own-only otherwise. */
    user_id?: string | null;
}
interface UseOrchestratorSessionsOptions {
    orchestratorUrl: string;
    apiKey: string;
}
interface UseOrchestratorSessionsReturn {
    sessions: OrchestratorSessionSummary[];
    loading: boolean;
    refresh: () => Promise<void>;
    /** null when deleted, otherwise the reason to show the user. */
    deleteSession: (sessionId: string) => Promise<string | null>;
}
type TextDeltaPayload = {
    text: string;
};
type ToolCallStartedPayload = {
    call_id: string;
    tool: string;
    args: Record<string, unknown>;
};
type ToolCallResultPayload = {
    call_id: string;
    tool: string;
    result: unknown;
};
type ApprovalCreatedPayload = {
    request_id: string;
    tool: string;
    args: Record<string, unknown>;
    risk: string;
    approver_role: string;
    call_id: string;
};
type ApprovalResolvedPayload = {
    request_id: string;
    decision: 'approved' | 'rejected' | 'time_out' | 'withdrawn';
    decided_by: string;
};
type SessionCompletedPayload = {
    message: string;
};
type SessionIterationLimitPayload = {
    message: string;
};
type ErrorPayload = {
    message: string;
};

declare function useOrchestratorChat({ orchestratorUrl, apiKey, agentId, sessionStorageKey, }: OrchestratorChatOptions): OrchestratorChatReturn;

declare function useOrchestratorSessions({ orchestratorUrl, apiKey, }: UseOrchestratorSessionsOptions): UseOrchestratorSessionsReturn;

interface AgentPickerProps {
    /** The agents to offer, e.g. the orchestrator's `GET /agents` (which holds only
     * the agents the user may use) or a platform's own list of a page's agents. */
    agents: AgentOption[];
    /** The chosen agent's `agent_id`; `''` when none is chosen yet. */
    value: string;
    onChange: (agentId: string) => void;
    /** Label before the list. Default: 'Agent'. */
    label?: string;
    disabled?: boolean;
}
/**
 * Lets the user choose which agent to talk to. It only shows the agents it is
 * given and fetches nothing, so the app decides which agents a page offers.
 *
 * A conversation belongs to one agent, so give the chat `key={agentId}`: it
 * remounts on a switch and restores that agent's own conversation.
 *
 *   <AgentPicker agents={agents} value={agentId} onChange={setAgentId} />
 *   <Chat key={agentId} agentId={agentId} />
 */
declare function AgentPicker({ agents, value, onChange, label, disabled }: AgentPickerProps): React.JSX.Element;

interface ApprovalCardProps {
    item: ApprovalMessage;
    onConfirm: (requestId: string, approved: boolean, args?: Record<string, unknown>) => void;
    /** Pass the hook's `withdraw` to show a Withdraw button on a request waiting for its approver. */
    onWithdraw?: (requestId: string) => void;
    /** Override display labels for specific tool names, e.g. `{ update_employee: 'Update employee' }`. */
    toolLabels?: Record<string, string>;
    /** Override display labels for specific argument keys, e.g. `{ monthly_rate: 'Monthly rate' }`. */
    fieldLabels?: Record<string, string>;
    /** Custom value formatter. Return a string for the given key/value pair. */
    formatValue?: (key: string, value: unknown) => string;
}
declare function ApprovalCard({ item, onConfirm, onWithdraw, toolLabels, fieldLabels, formatValue }: ApprovalCardProps): React.JSX.Element;

interface ToolCallBadgeProps {
    item: ToolCallMessage;
    /** Max characters to show from the result. Default: 60. */
    resultPreviewLength?: number;
}
declare function ToolCallBadge({ item, resultPreviewLength }: ToolCallBadgeProps): React.JSX.Element;

declare function renderMarkdown(text: string, onNavigate?: (path: string) => void): React.ReactNode;
interface MarkdownMessageProps {
    content: string;
    /** Called when the user clicks an internal link. Receives a normalized path like `/hr/employee/…`. */
    onNavigate?: (path: string) => void;
}
declare function MarkdownMessage({ content, onNavigate }: MarkdownMessageProps): React.JSX.Element;

/**
 * Strip any hallucinated domain an LLM may have prepended (e.g. https://workforcehub.com/hr/…)
 * and fix bare relative paths that are missing a leading slash (e.g. hr/employee/… → /hr/employee/…).
 *
 * Pass the raw href from a markdown link and get back a clean internal path.
 */
declare function normalizeInternalPath(rawHref: string): string;

export { type AgentOption, AgentPicker, type AgentPickerProps, ApprovalCard, type ApprovalCardProps, type ApprovalCreatedPayload, type ApprovalMessage, type ApprovalResolvedPayload, type ChatItem, type ErrorPayload, MarkdownMessage, type MarkdownMessageProps, type OrchestratorChatOptions, type OrchestratorChatReturn, type OrchestratorSessionSummary, type SessionCompletedPayload, type SessionIterationLimitPayload, type TextDeltaPayload, type TextMessage, ToolCallBadge, type ToolCallBadgeProps, type ToolCallMessage, type ToolCallResultPayload, type ToolCallStartedPayload, type UseOrchestratorSessionsOptions, type UseOrchestratorSessionsReturn, normalizeInternalPath, renderMarkdown, useOrchestratorChat, useOrchestratorSessions };
