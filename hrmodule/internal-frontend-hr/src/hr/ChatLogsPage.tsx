import { useState, useEffect } from 'react'
import { backend, getAccessToken } from '../api'

interface Session {
  session_id: string
  title: string
  started_at: string
  last_at: string
  qa_count: number
  total_tokens: number
  total_errors: number
  tools_used: string[]
}

interface LogEntry {
  id: string
  created_at: string
  model: string
  duration_ms: number
  input_tokens: number
  output_tokens: number
  tools_used: string[]
  errors: string[]
  message_count: number
  preview: string
}

interface ToolDetail {
  name: string
  input: Record<string, unknown>
  output_preview: string
  error?: string
}

interface LogDetail {
  id: string
  created_at: string
  model: string
  duration_ms: number
  input_tokens: number
  output_tokens: number
  tools_used: string[]
  errors: string[]
  tool_details: ToolDetail[]
  messages: { role: string; content: string }[]
}

type View = 'sessions' | 'session-detail' | 'qa-detail'

export default function ChatLogsPage() {
  const [sessions, setSessions] = useState<Session[]>([])
  const [sessionLogs, setSessionLogs] = useState<LogEntry[]>([])
  const [detail, setDetail] = useState<LogDetail | null>(null)
  const [selectedSession, setSelectedSession] = useState<Session | null>(null)
  const [view, setView] = useState<View>('sessions')
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    backend.get<Session[]>('/hr/ai/chat-sessions')
      .then(setSessions)
      .catch(() => {})
      .finally(() => setLoading(false))
  }, [])

  const openSession = async (session: Session) => {
    setSelectedSession(session)
    const allLogs = await backend.get<LogEntry[]>('/hr/ai/chat-logs')
    setSessionLogs(allLogs.filter(l => {
      // Match by time range — logs don't have session_id in list endpoint yet
      // So we filter by session_id via detail fetch
      return true
    }))
    // Re-fetch with session filter
    const logs = await backend.get<LogEntry[]>(`/hr/ai/chat-logs?session_id=${session.session_id}`)
    setSessionLogs(logs)
    setView('session-detail')
  }

  const openDetail = async (id: string) => {
    const d = await backend.get<LogDetail>(`/hr/ai/chat-logs/${id}`)
    setDetail(d)
    setView('qa-detail')
  }

  if (loading) return <div className="hr-page"><p className="hr-hint">Loading...</p></div>

  // QA Detail view
  if (view === 'qa-detail' && detail) {
    return (
      <div className="hr-page" style={{ maxWidth: '800px' }}>
        <div className="hr-page-header">
          <h2>Q&A Detail</h2>
          <button className="hr-btn-back" onClick={() => setView('session-detail')}>&larr; Back to session</button>
        </div>

        <div style={{ fontSize: '13px', color: 'var(--text-muted)', display: 'flex', flexWrap: 'wrap', gap: '8px', marginBottom: '16px' }}>
          <span>{new Date(detail.created_at).toLocaleString('cs-CZ')}</span>
          <span>&middot; {detail.model}</span>
          <span>&middot; {detail.duration_ms}ms</span>
          <span>&middot; {(detail.input_tokens + detail.output_tokens).toLocaleString()} tokens ({detail.input_tokens} in / {detail.output_tokens} out)</span>
        </div>

        {detail.errors && detail.errors.length > 0 && (
          <div style={{ marginBottom: '16px', padding: '10px 14px', background: 'rgba(200,50,50,0.07)', border: '1px solid var(--danger)', fontSize: '13px' }}>
            <strong style={{ color: 'var(--danger)' }}>Errors:</strong>
            {detail.errors.map((e, i) => <div key={i} style={{ color: 'var(--danger)', marginTop: '4px' }}>{e}</div>)}
          </div>
        )}

        {detail.tool_details && detail.tool_details.length > 0 && (
          <div style={{ marginBottom: '16px' }}>
            <strong style={{ fontSize: '12px', color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.5px' }}>Tool Calls</strong>
            {detail.tool_details.map((td, i) => (
              <div key={i} style={{ marginTop: '8px', padding: '8px 12px', background: 'var(--surface2)', border: '1px solid var(--border)', fontSize: '12px' }}>
                <div style={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
                  <strong>{td.name}</strong>
                  {td.error && <span style={{ background: 'var(--danger)', color: '#fff', borderRadius: '3px', padding: '0 4px', fontSize: '10px' }}>ERROR</span>}
                </div>
                <div style={{ marginTop: '4px', color: 'var(--text-muted)' }}>Input: {JSON.stringify(td.input)}</div>
                <div style={{ marginTop: '4px', color: td.error ? 'var(--danger)' : 'var(--text-muted)', whiteSpace: 'pre-wrap', wordBreak: 'break-all' }}>
                  {td.error ? `Error: ${td.error}` : `Output: ${td.output_preview}`}
                </div>
              </div>
            ))}
          </div>
        )}

        <strong style={{ fontSize: '12px', color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.5px' }}>Conversation</strong>
        <div style={{ marginTop: '8px', display: 'flex', flexDirection: 'column', gap: '10px' }}>
          {detail.messages.filter(m => typeof m.content === 'string').map((m, i) => (
            <div key={i} style={{
              alignSelf: m.role === 'user' ? 'flex-end' : 'flex-start',
              maxWidth: '85%', padding: '8px 12px',
              background: m.role === 'user' ? 'var(--h-orange)' : 'var(--surface2)',
              color: m.role === 'user' ? '#fff' : 'var(--text)',
              borderRadius: '8px', fontSize: '13px', whiteSpace: 'pre-wrap',
            }}>{m.content}</div>
          ))}
        </div>
      </div>
    )
  }

  // Session detail — list of Q&A pairs
  if (view === 'session-detail' && selectedSession) {
    return (
      <div className="hr-page">
        <div className="hr-page-header">
          <h2>{selectedSession.title}</h2>
          <button className="hr-btn-back" onClick={() => setView('sessions')}>&larr; Back to sessions</button>
        </div>
        <p style={{ fontSize: '13px', color: 'var(--text-muted)', marginBottom: '16px' }}>
          {new Date(selectedSession.started_at).toLocaleString('cs-CZ')} &middot; {selectedSession.qa_count} Q&As &middot; {selectedSession.total_tokens.toLocaleString()} tokens
          {selectedSession.total_errors > 0 && <> &middot; <span style={{ color: 'var(--danger)' }}>{selectedSession.total_errors} errors</span></>}
        </p>

        <div className="hr-table-wrap">
          <table className="hr-table">
            <thead>
              <tr>
                <th>Time</th>
                <th>Question</th>
                <th style={{ textAlign: 'center' }}>Tools</th>
                <th>Errors</th>
                <th style={{ textAlign: 'right' }}>Tokens</th>
                <th style={{ textAlign: 'right' }}>Duration</th>
              </tr>
            </thead>
            <tbody>
              {sessionLogs.map(log => {
                const hasTools = log.tools_used.length > 0
                return (
                  <tr key={log.id} className="hr-table-row-clickable" onClick={() => openDetail(log.id)}>
                    <td style={{ whiteSpace: 'nowrap', fontSize: '12px' }}>{new Date(log.created_at).toLocaleTimeString('cs-CZ')}</td>
                    <td>{log.preview || '—'}</td>
                    <td style={{ textAlign: 'center' }}>
                      {hasTools ? (
                        <span style={{ display: 'inline-flex', alignItems: 'center', gap: '4px' }}>
                          <span style={{ background: 'var(--success)', color: '#fff', borderRadius: '3px', padding: '1px 6px', fontSize: '10px', fontWeight: 600 }}>
                            {log.tools_used.length}
                          </span>
                          <span style={{ fontSize: '10px', color: 'var(--text-muted)' }}>{log.tools_used.join(', ')}</span>
                        </span>
                      ) : (
                        <span style={{ background: 'var(--danger)', color: '#fff', borderRadius: '3px', padding: '1px 6px', fontSize: '10px', fontWeight: 600 }}>no tools</span>
                      )}
                    </td>
                    <td>
                      {log.errors && log.errors.length > 0 ? (
                        <span style={{ display: 'inline-flex', alignItems: 'center', gap: '4px' }}>
                          <span style={{ background: 'var(--danger)', color: '#fff', borderRadius: '3px', padding: '1px 6px', fontSize: '10px', fontWeight: 600 }}>{log.errors.length}</span>
                          <span style={{ fontSize: '10px', color: 'var(--danger)' }}>{log.errors[0]}</span>
                        </span>
                      ) : <span style={{ fontSize: '10px', color: 'var(--text-muted)' }}>—</span>}
                    </td>
                    <td style={{ textAlign: 'right', fontSize: '12px' }}>{(log.input_tokens + log.output_tokens).toLocaleString()}</td>
                    <td style={{ textAlign: 'right', fontSize: '12px' }}>{(log.duration_ms / 1000).toFixed(1)}s</td>
                  </tr>
                )
              })}
              {sessionLogs.length === 0 && <tr><td colSpan={6} className="hr-empty">No logs in this session</td></tr>}
            </tbody>
          </table>
        </div>
      </div>
    )
  }

  // Sessions list
  return (
    <div className="hr-page">
      <div className="hr-page-header">
        <h2>Chat Logs</h2>
        <button className="hr-btn" style={{ fontSize: '12px' }} onClick={async () => {
          const token = await getAccessToken()
          const headers: Record<string, string> = {}
          if (token) headers['Authorization'] = `Bearer ${token}`
          const resp = await fetch(`${backend.baseUrl}/hr/ai/chat-logs-export`, { headers })
          const blob = await resp.blob()
          const url = URL.createObjectURL(blob)
          const a = document.createElement('a')
          a.href = url
          a.download = 'chat-logs-export.txt'
          a.click()
          URL.revokeObjectURL(url)
        }}>Export TXT</button>
      </div>

      <div className="hr-table-wrap">
        <table className="hr-table">
          <thead>
            <tr>
              <th>Date</th>
              <th>Session</th>
              <th style={{ textAlign: 'right' }}>Q&As</th>
              <th style={{ textAlign: 'center' }}>Tools</th>
              <th style={{ textAlign: 'center' }}>Errors</th>
              <th style={{ textAlign: 'right' }}>Tokens</th>
            </tr>
          </thead>
          <tbody>
            {sessions.map(s => (
              <tr key={s.session_id} className="hr-table-row-clickable" onClick={() => openSession(s)}>
                <td style={{ whiteSpace: 'nowrap', fontSize: '12px' }}>{new Date(s.started_at).toLocaleString('cs-CZ')}</td>
                <td className="hr-td-name">{s.title}</td>
                <td style={{ textAlign: 'right' }}>{s.qa_count}</td>
                <td style={{ textAlign: 'center', fontSize: '10px', color: 'var(--text-muted)' }}>{s.tools_used.length > 0 ? s.tools_used.join(', ') : '—'}</td>
                <td style={{ textAlign: 'center' }}>
                  {s.total_errors > 0 ? (
                    <span style={{ background: 'var(--danger)', color: '#fff', borderRadius: '3px', padding: '1px 6px', fontSize: '10px', fontWeight: 600 }}>{s.total_errors}</span>
                  ) : <span style={{ fontSize: '10px', color: 'var(--text-muted)' }}>—</span>}
                </td>
                <td style={{ textAlign: 'right', fontSize: '12px' }}>{s.total_tokens.toLocaleString()}</td>
              </tr>
            ))}
            {sessions.length === 0 && <tr><td colSpan={6} className="hr-empty">No chat sessions yet.</td></tr>}
          </tbody>
        </table>
      </div>
    </div>
  )
}
