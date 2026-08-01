import { useEffect, useState, useCallback } from 'react'
import * as api from './api'
import type { Agent, ToolPolicy, PendingApproval } from './api'

interface AdminPanelProps {
  accessToken: string
  currentUsername: string
  onAgentsChanged: () => void
}

type Tab = 'agents' | 'policies' | 'approvals'

export default function AdminPanel({ accessToken, currentUsername, onAgentsChanged }: AdminPanelProps) {
  const [tab, setTab] = useState<Tab>('agents')

  return (
    <div style={{ flex: 1, overflowY: 'auto', padding: 20, maxWidth: 820, margin: '0 auto', width: '100%' }}>
      <div style={{ display: 'flex', gap: 8, marginBottom: 20, borderBottom: '1px solid #ddd' }}>
        {(['agents', 'policies', 'approvals'] as Tab[]).map(t => (
          <button
            key={t}
            onClick={() => setTab(t)}
            style={{
              border: 'none', borderBottom: tab === t ? '2px solid #2b6ca3' : '2px solid transparent',
              borderRadius: 0, background: 'none', padding: '8px 4px', fontWeight: tab === t ? 700 : 400,
            }}
          >
            {t === 'agents' ? 'Agents' : t === 'policies' ? 'Tool policies' : 'Pending approvals'}
          </button>
        ))}
      </div>

      {tab === 'agents' && <AgentsTab accessToken={accessToken} onChanged={onAgentsChanged} />}
      {tab === 'policies' && <PoliciesTab accessToken={accessToken} />}
      {tab === 'approvals' && <ApprovalsTab accessToken={accessToken} currentUsername={currentUsername} />}
    </div>
  )
}

// ── Agents ───────────────────────────────────────────────────────────────────

function AgentsTab({ accessToken, onChanged }: { accessToken: string; onChanged: () => void }) {
  const [agents, setAgents] = useState<Agent[]>([])
  const [error, setError] = useState('')
  const [editing, setEditing] = useState<Partial<Agent> | null>(null)

  const refresh = useCallback(() => {
    api.listAgents(accessToken).then(setAgents).catch(e => setError(e.message))
  }, [accessToken])

  useEffect(() => { refresh() }, [refresh])

  async function save() {
    if (!editing) return
    try {
      const rolesArr = (editing as unknown as { allowed_roles_raw?: string }).allowed_roles_raw
        ?.split(',').map(r => r.trim()).filter(Boolean) ?? editing.allowed_roles ?? []
      const payload = {
        name: editing.name ?? '', system_prompt: editing.system_prompt ?? '',
        mcp_servers: editing.mcp_servers ?? [], model: editing.model ?? null,
        allowed_roles: rolesArr,
      }
      if (editing.agent_id) await api.updateAgent(accessToken, editing.agent_id, payload)
      else await api.createAgent(accessToken, payload)
      setEditing(null)
      refresh()
      onChanged()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  return (
    <div>
      {error && <p style={{ color: '#c00' }}>{error}</p>}
      <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
        <thead>
          <tr style={{ textAlign: 'left', borderBottom: '1px solid #ddd' }}>
            <th style={{ padding: 6 }}>Name</th>
            <th style={{ padding: 6 }}>MCP servers</th>
            <th style={{ padding: 6 }}>Allowed roles</th>
            <th style={{ padding: 6 }} />
          </tr>
        </thead>
        <tbody>
          {agents.map(a => (
            <tr key={a.agent_id} style={{ borderBottom: '1px solid #eee' }}>
              <td style={{ padding: 6 }}>{a.name}</td>
              <td style={{ padding: 6, color: '#888' }}>{a.mcp_servers.join(', ')}</td>
              <td style={{ padding: 6, color: '#888' }}>{a.allowed_roles.length ? a.allowed_roles.join(', ') : 'any authenticated user'}</td>
              <td style={{ padding: 6, display: 'flex', gap: 6 }}>
                <button onClick={() => setEditing({ ...a, ['allowed_roles_raw' as never]: a.allowed_roles.join(', ') })}>Edit</button>
                <button onClick={() => api.deleteAgent(accessToken, a.agent_id).then(() => { refresh(); onChanged() })}>Delete</button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      {!editing && <button style={{ marginTop: 14 }} onClick={() => setEditing({})}>+ New agent</button>}

      {editing && (
        <div style={{ marginTop: 16, border: '1px solid #ddd', borderRadius: 8, padding: 14, display: 'flex', flexDirection: 'column', gap: 8 }}>
          <label>Name<br />
            <input value={editing.name ?? ''} onChange={e => setEditing({ ...editing, name: e.target.value })} style={{ width: '100%' }} />
          </label>
          <label>System prompt<br />
            <textarea value={editing.system_prompt ?? ''} onChange={e => setEditing({ ...editing, system_prompt: e.target.value })} rows={4} style={{ width: '100%' }} />
          </label>
          <label>MCP servers (comma-separated URLs)<br />
            <input
              value={(editing.mcp_servers ?? []).join(', ')}
              onChange={e => setEditing({ ...editing, mcp_servers: e.target.value.split(',').map(s => s.trim()).filter(Boolean) })}
              style={{ width: '100%' }}
            />
          </label>
          <label>Allowed roles (comma-separated, empty = any authenticated user)<br />
            <input
              defaultValue={(editing as unknown as { allowed_roles_raw?: string }).allowed_roles_raw ?? ''}
              onChange={e => setEditing({ ...editing, ['allowed_roles_raw' as never]: e.target.value } as Partial<Agent>)}
              style={{ width: '100%' }}
            />
          </label>
          <div style={{ display: 'flex', gap: 8 }}>
            <button onClick={save}>Save</button>
            <button onClick={() => setEditing(null)}>Cancel</button>
          </div>
        </div>
      )}
    </div>
  )
}

// ── Tool policies ──────────────────────────────────────────────────────────────

function PoliciesTab({ accessToken }: { accessToken: string }) {
  const [policies, setPolicies] = useState<ToolPolicy[]>([])
  const [error, setError] = useState('')
  const [newTool, setNewTool] = useState('')
  const [newRoles, setNewRoles] = useState('')
  const [newApprover, setNewApprover] = useState('')

  const refresh = useCallback(() => {
    api.listToolPolicies(accessToken).then(setPolicies).catch(e => setError(e.message))
  }, [accessToken])

  useEffect(() => { refresh() }, [refresh])

  async function submit() {
    try {
      await api.setToolPolicy(accessToken, newTool.trim(), newRoles.split(',').map(r => r.trim()).filter(Boolean), newApprover.trim())
      setNewTool(''); setNewRoles(''); setNewApprover('')
      refresh()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  return (
    <div>
      <p style={{ color: '#888', fontSize: 13 }}>
        No row for a tool = default-deny for any <code>restricted: true</code> tool. Unrestricted tools don't need an entry.
      </p>
      {error && <p style={{ color: '#c00' }}>{error}</p>}
      <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
        <thead>
          <tr style={{ textAlign: 'left', borderBottom: '1px solid #ddd' }}>
            <th style={{ padding: 6 }}>Tool</th>
            <th style={{ padding: 6 }}>Allowed roles</th>
            <th style={{ padding: 6 }}>Approver role</th>
            <th style={{ padding: 6 }}>Updated by</th>
            <th style={{ padding: 6 }} />
          </tr>
        </thead>
        <tbody>
          {policies.map(p => (
            <tr key={p.tool_name} style={{ borderBottom: '1px solid #eee' }}>
              <td style={{ padding: 6 }}><code>{p.tool_name}</code></td>
              <td style={{ padding: 6 }}>{p.allowed_roles.join(', ') || '—'}</td>
              <td style={{ padding: 6 }}>{p.approver_role || '—'}</td>
              <td style={{ padding: 6, color: '#888' }}>{p.updated_by ?? '—'}</td>
              <td style={{ padding: 6 }}>
                <button onClick={() => api.deleteToolPolicy(accessToken, p.tool_name).then(refresh)}>Delete</button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      <div style={{ marginTop: 16, border: '1px solid #ddd', borderRadius: 8, padding: 14, display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'end' }}>
        <label>Tool name<br /><input value={newTool} onChange={e => setNewTool(e.target.value)} /></label>
        <label>Allowed roles (comma-sep)<br /><input value={newRoles} onChange={e => setNewRoles(e.target.value)} /></label>
        <label>Approver role (high-risk only)<br /><input value={newApprover} onChange={e => setNewApprover(e.target.value)} /></label>
        <button onClick={submit}>Set policy</button>
      </div>
    </div>
  )
}

// ── Pending approvals ──────────────────────────────────────────────────────────

function ApprovalsTab({ accessToken, currentUsername }: { accessToken: string; currentUsername: string }) {
  const [role, setRole] = useState('admin')
  const [approvals, setApprovals] = useState<PendingApproval[]>([])
  const [error, setError] = useState('')

  const refresh = useCallback(() => {
    api.listPendingApprovals(accessToken, role).then(setApprovals).catch(e => setError(e.message))
  }, [accessToken, role])

  useEffect(() => { refresh() }, [refresh])

  async function decide(id: string, approved: boolean) {
    try {
      await api.respondApproval(accessToken, id, approved, currentUsername)
      refresh()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  return (
    <div>
      <p style={{ color: '#888', fontSize: 13 }}>
        There's no escalation service in this test setup — this is where a high-risk
        request (e.g. <code>process_payment</code>) actually gets resolved.
      </p>
      <label>Approver role<br />
        <input value={role} onChange={e => setRole(e.target.value)} />
      </label>
      {error && <p style={{ color: '#c00' }}>{error}</p>}
      {approvals.length === 0 && <p style={{ color: '#888' }}>No pending approvals for this role.</p>}
      {approvals.map(a => (
        <div key={a.approval_id} style={{ border: '1px solid #e07b39', borderRadius: 8, padding: 12, marginTop: 10 }}>
          <div style={{ fontWeight: 600 }}>{a.tool} <span style={{ fontWeight: 400, color: '#888' }}>({a.risk})</span></div>
          <pre style={{ fontSize: 12, background: '#f5f5f5', padding: 8, borderRadius: 6 }}>{JSON.stringify(a.args, null, 2)}</pre>
          <div style={{ display: 'flex', gap: 8 }}>
            <button onClick={() => decide(a.approval_id, true)}>Approve</button>
            <button onClick={() => decide(a.approval_id, false)}>Reject</button>
          </div>
        </div>
      ))}
    </div>
  )
}
