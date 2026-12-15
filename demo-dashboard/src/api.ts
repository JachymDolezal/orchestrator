// Thin wrappers around the admin-only orchestrator endpoints — not part of
// @bitswan/orchestrator-ui since these are admin/agent-management surfaces,
// not the chat runtime the shared package targets.

const BASE = import.meta.env.VITE_ORCHESTRATOR_URL

export type Agent = {
  agent_id: string
  name: string
  system_prompt: string
  mcp_servers: string[]
  model: string | null
  metadata: Record<string, unknown>
  allowed_roles: string[]
  created_at: string
  updated_at: string
}

export type ToolPolicy = {
  tool_name: string
  allowed_roles: string[]
  approver_role: string
  updated_at: string | null
  updated_by: string | null
}

export type PendingApproval = {
  approval_id: string
  session_id: string
  tool: string
  args: Record<string, unknown>
  risk: string
  approver_role: string
  created_at: string
  expires_at: string | null
}

function headers(token: string): HeadersInit {
  return { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' }
}

async function unwrap<T>(resp: Response): Promise<T> {
  if (!resp.ok) {
    const body = await resp.json().catch(() => null)
    throw new Error((body as { detail?: string } | null)?.detail ?? `${resp.status} ${resp.statusText}`)
  }
  if (resp.status === 204) return undefined as T
  return resp.json() as Promise<T>
}

// ── Agents ───────────────────────────────────────────────────────────────────

export const listAgents = (token: string) =>
  fetch(`${BASE}/agents`, { headers: headers(token) }).then(r => unwrap<Agent[]>(r))

export const createAgent = (token: string, body: Partial<Agent>) =>
  fetch(`${BASE}/agents`, { method: 'POST', headers: headers(token), body: JSON.stringify(body) }).then(r => unwrap<Agent>(r))

export const updateAgent = (token: string, agentId: string, body: Partial<Agent>) =>
  fetch(`${BASE}/agents/${agentId}`, { method: 'PUT', headers: headers(token), body: JSON.stringify(body) }).then(r => unwrap<Agent>(r))

export const deleteAgent = (token: string, agentId: string) =>
  fetch(`${BASE}/agents/${agentId}`, { method: 'DELETE', headers: headers(token) }).then(r => unwrap<void>(r))

export const reloadToolsCache = (token: string) =>
  fetch(`${BASE}/agents/tools/reload`, { method: 'POST', headers: headers(token), body: JSON.stringify({}) }).then(r => unwrap(r))

// ── Tool role policy ───────────────────────────────────────────────────────────

export const listToolPolicies = (token: string) =>
  fetch(`${BASE}/tool-policies`, { headers: headers(token) }).then(r => unwrap<ToolPolicy[]>(r))

export const setToolPolicy = (token: string, toolName: string, allowedRoles: string[], approverRole: string) =>
  fetch(`${BASE}/tool-policies/${toolName}`, {
    method: 'PUT', headers: headers(token),
    body: JSON.stringify({ allowed_roles: allowedRoles, approver_role: approverRole }),
  }).then(r => unwrap<ToolPolicy>(r))

export const deleteToolPolicy = (token: string, toolName: string) =>
  fetch(`${BASE}/tool-policies/${toolName}`, { method: 'DELETE', headers: headers(token) }).then(r => unwrap<void>(r))

// ── Approvals ────────────────────────────────────────────────────────────────

export const listPendingApprovals = (token: string, role: string) =>
  fetch(`${BASE}/approvals/pending?role=${encodeURIComponent(role)}`, { headers: headers(token) }).then(r => unwrap<PendingApproval[]>(r))

export const respondApproval = (token: string, approvalId: string, approved: boolean, decidedBy: string) =>
  fetch(`${BASE}/approvals/${approvalId}/respond`, {
    method: 'POST', headers: headers(token),
    body: JSON.stringify({ approved, decided_by: decidedBy }),
  }).then(r => unwrap(r))
