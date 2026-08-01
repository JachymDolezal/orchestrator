import type { OrchestratorSessionSummary } from '@bitswan/orchestrator-ui'
import type { Agent } from './api'

interface SidebarProps {
  sessions: OrchestratorSessionSummary[]
  loadingSessions: boolean
  activeSessionId: string | null
  onSelectSession: (id: string) => void
  onDeleteSession: (id: string) => void
  agents: Agent[]
  currentAgentId: string
  onNewChat: (agentId: string) => void
  isAdmin: boolean
  view: 'chat' | 'admin'
  onSetView: (v: 'chat' | 'admin') => void
}

function timeAgo(iso: string): string {
  const diffMs = Date.now() - new Date(iso).getTime()
  const mins = Math.floor(diffMs / 60000)
  if (mins < 1) return 'just now'
  if (mins < 60) return `${mins}m ago`
  const hours = Math.floor(mins / 60)
  if (hours < 24) return `${hours}h ago`
  return `${Math.floor(hours / 24)}d ago`
}

export default function Sidebar({
  sessions, loadingSessions, activeSessionId, onSelectSession, onDeleteSession,
  agents, currentAgentId, onNewChat, isAdmin, view, onSetView,
}: SidebarProps) {
  return (
    <aside style={{
      width: 260, flex: 'none', borderRight: '1px solid #ddd',
      display: 'flex', flexDirection: 'column', height: '100vh',
    }}>
      <div style={{ padding: 12, display: 'flex', flexDirection: 'column', gap: 8 }}>
        <select
          value={currentAgentId}
          onChange={e => onNewChat(e.target.value)}
          style={{ padding: '6px 8px', borderRadius: 6 }}
        >
          {agents.map(a => (
            <option key={a.agent_id} value={a.agent_id}>{a.name}</option>
          ))}
        </select>
        <button onClick={() => onNewChat(currentAgentId)}>+ New chat</button>
        {isAdmin && (
          <div style={{ display: 'flex', gap: 4 }}>
            <button
              onClick={() => onSetView('chat')}
              style={{ flex: 1, fontWeight: view === 'chat' ? 700 : 400 }}
            >
              Chat
            </button>
            <button
              onClick={() => onSetView('admin')}
              style={{ flex: 1, fontWeight: view === 'admin' ? 700 : 400 }}
            >
              Admin
            </button>
          </div>
        )}
      </div>

      <div style={{ flex: 1, overflowY: 'auto', padding: '0 8px' }}>
        {loadingSessions && <p style={{ color: '#888', fontSize: 13, padding: 8 }}>Loading…</p>}
        {!loadingSessions && sessions.length === 0 && (
          <p style={{ color: '#888', fontSize: 13, padding: 8 }}>No sessions yet.</p>
        )}
        {sessions.map(s => (
          <div
            key={s.session_id}
            onClick={() => onSelectSession(s.session_id)}
            style={{
              padding: '8px 10px', borderRadius: 6, cursor: 'pointer', marginBottom: 2,
              background: s.session_id === activeSessionId ? '#e8f0fa' : 'transparent',
              display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 6,
            }}
          >
            <div style={{ minWidth: 0, flex: 1 }}>
              <div style={{ fontSize: 13, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                {s.preview || '(empty session)'}
              </div>
              <div style={{ fontSize: 11, color: '#888' }}>
                {isAdmin && s.user_id ? `${s.user_id} · ` : ''}{timeAgo(s.updated_at ?? s.created_at)}
              </div>
            </div>
            <button
              onClick={e => { e.stopPropagation(); onDeleteSession(s.session_id) }}
              style={{ border: 'none', background: 'none', color: '#c00', padding: '0 4px', fontSize: 13 }}
              title="Delete session"
            >
              ×
            </button>
          </div>
        ))}
      </div>
    </aside>
  )
}
