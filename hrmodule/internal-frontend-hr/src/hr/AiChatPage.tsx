import React, { useState, useRef, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  useOrchestratorChat,
  useOrchestratorSessions,
  ApprovalCard,
  ToolCallBadge,
  MarkdownMessage,
  type ChatItem,
  type TextMessage,
  type OrchestratorSessionSummary,
} from '@bitswan/orchestrator-ui'

// ── Config ────────────────────────────────────────────────────────────────────

const ORCHESTRATOR_URL = import.meta.env.VITE_ORCHESTRATOR_URL ?? 'http://localhost:8002'
const API_KEY          = import.meta.env.VITE_ORCHESTRATOR_API_KEY ?? ''
const AGENT_ID         = import.meta.env.VITE_ORCHESTRATOR_AGENT_ID ?? ''

// ── HR-specific approval display helpers ──────────────────────────────────────

const TOOL_LABELS: Record<string, string> = {
  create_employee:          'Create employee',
  update_employee:          'Update employee',
  create_contract:          'Create contract',
  update_contract:          'Update contract',
  delete_contract:          'Delete contract',
  undo_change:              'Undo change',
  generate_contract_document: 'Generate document',
}

const FIELD_LABELS: Record<string, string> = {
  first_name: 'First name',   last_name: 'Last name',       name: 'Employee',
  employee_name: 'Employee',  email_work: 'Work email',     email_personal: 'Personal email',
  phone_work: 'Work phone',   phone_personal: 'Personal phone', department: 'Department',
  position: 'Position',       hire_date: 'Hire date',       contract_type: 'Contract type',
  employer: 'Employer',       hourly_rate: 'Hourly rate',   monthly_rate: 'Monthly rate',
  rate_currency: 'Currency',  valid_from: 'Valid from',     valid_to: 'Valid to',
  weekly_hours: 'Weekly hours (h)', notice_period_days: 'Notice period (days)',
  field: 'Field',             value: 'New value',           doc_type: 'Document type',
  reason: 'Reason',           audit_id: 'Change ID',        status: 'Status',
}

function formatHrValue(key: string, val: unknown): string {
  if (val === null || val === undefined || val === '') return '—'
  if (typeof val === 'boolean') return val ? 'Yes' : 'No'
  if ((key === 'hourly_rate' || key === 'monthly_rate') && typeof val === 'number')
    return `${val.toLocaleString()} CZK`
  if (key === 'weekly_hours' && typeof val === 'number') return `${val} h/week`
  return String(val)
}

// ── Session sidebar helpers ───────────────────────────────────────────────────

function formatSessionTime(iso: string): string {
  const d = new Date(iso)
  const now = new Date()
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate())
  const yesterday = new Date(today); yesterday.setDate(today.getDate() - 1)
  if (d >= today) return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
  if (d >= yesterday) return 'Yesterday'
  return d.toLocaleDateString([], { day: 'numeric', month: 'short' })
}

function groupSessions(sessions: OrchestratorSessionSummary[]) {
  const now = new Date()
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate())
  const yesterday = new Date(today); yesterday.setDate(today.getDate() - 1)
  const lastWeek = new Date(today); lastWeek.setDate(today.getDate() - 7)

  const groups: { label: string; items: OrchestratorSessionSummary[] }[] = [
    { label: 'Today', items: [] },
    { label: 'Yesterday', items: [] },
    { label: 'Last 7 days', items: [] },
    { label: 'Older', items: [] },
  ]

  for (const s of sessions) {
    const d = new Date(s.updated_at ?? s.created_at)
    if (d >= today)      groups[0].items.push(s)
    else if (d >= yesterday) groups[1].items.push(s)
    else if (d >= lastWeek)  groups[2].items.push(s)
    else                 groups[3].items.push(s)
  }

  return groups.filter(g => g.items.length > 0)
}

// ── Main component ────────────────────────────────────────────────────────────

export default function AiChatPage() {
  const navigate        = useNavigate()
  const [input, setInput] = useState('')
  const messagesEndRef  = useRef<HTMLDivElement>(null)
  const inputRef        = useRef<HTMLTextAreaElement>(null)
  const [hoveredSession, setHoveredSession] = useState<string | null>(null)

  const {
    items, busy, contextLimitReached, isLoadingHistory, sessionId,
    send, confirm, cancel, clear, summarize, loadSession,
  } = useOrchestratorChat({
    orchestratorUrl: ORCHESTRATOR_URL,
    apiKey: API_KEY,
    agentId: AGENT_ID,
  })

  const { sessions, refresh: refreshSessions, deleteSession } =
    useOrchestratorSessions({ orchestratorUrl: ORCHESTRATOR_URL, apiKey: API_KEY })

  // Refresh sessions list when a new session gets created (sessionId changes)
  useEffect(() => { refreshSessions() }, [sessionId])

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [items])

  // Refocus input when stream ends
  useEffect(() => {
    if (!busy && !isLoadingHistory) inputRef.current?.focus()
  }, [busy, isLoadingHistory])

  async function handleSend() {
    const msg = input.trim()
    if (!msg || busy) return
    setInput('')
    await send(msg)
    refreshSessions() // update preview in sidebar
  }

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); handleSend() }
  }

  function handleNewChat() {
    clear()
    refreshSessions()
    setInput('')
  }

  async function handleDeleteSession(e: React.MouseEvent, sid: string) {
    e.stopPropagation()
    if (sid === sessionId) handleNewChat()
    await deleteSession(sid)
  }

  async function handleSelectSession(sid: string) {
    if (sid === sessionId) return
    await loadSession(sid)
  }

  const groups = groupSessions(sessions)

  return (
    <div style={{ display: 'flex', height: 'calc(100vh - 48px)', maxWidth: '70vw', minWidth: 600 }}>
      <style>{`@keyframes spin { from { transform: rotate(0deg) } to { transform: rotate(360deg) } }`}</style>

      {/* ── Sessions sidebar ──────────────────────────────────────────────── */}
      <div style={{
        width: 220, flexShrink: 0,
        display: 'flex', flexDirection: 'column',
        borderRight: '1px solid var(--border)',
        background: 'var(--surface2)',
        overflow: 'hidden',
      }}>
        {/* New chat button */}
        <div style={{ padding: '12px 10px 8px', flexShrink: 0 }}>
          <button
            className="hr-btn hr-btn-primary"
            style={{ width: '100%', fontSize: 13, justifyContent: 'center' }}
            onClick={handleNewChat}
          >
            + New chat
          </button>
        </div>

        {/* Sessions list */}
        <div style={{ flex: 1, overflowY: 'auto', padding: '0 6px 12px' }}>
          {sessions.length === 0 && (
            <div style={{ color: 'var(--text-muted)', fontSize: 12, textAlign: 'center', marginTop: 24, padding: '0 8px' }}>
              No conversations yet
            </div>
          )}

          {groups.map(group => (
            <div key={group.label}>
              <div style={{
                fontSize: 11, fontWeight: 600, color: 'var(--text-muted)',
                padding: '10px 6px 4px', textTransform: 'uppercase', letterSpacing: '0.04em',
              }}>
                {group.label}
              </div>
              {group.items.map(s => {
                const isActive = s.session_id === sessionId
                const isHovered = hoveredSession === s.session_id
                const title = s.preview || '(empty)'
                return (
                  <div
                    key={s.session_id}
                    onClick={() => handleSelectSession(s.session_id)}
                    onMouseEnter={() => setHoveredSession(s.session_id)}
                    onMouseLeave={() => setHoveredSession(null)}
                    style={{
                      display: 'flex', alignItems: 'center', gap: 4,
                      padding: '7px 8px', borderRadius: 6, cursor: 'pointer',
                      background: isActive
                        ? 'var(--h-orange-light, rgba(224,123,57,0.12))'
                        : isHovered ? 'var(--surface, #f0f0f0)' : 'transparent',
                      marginBottom: 1,
                    }}
                  >
                    {/* Active indicator */}
                    <div style={{
                      width: 3, height: 22, borderRadius: 2, flexShrink: 0,
                      background: isActive ? 'var(--h-orange, #e07b39)' : 'transparent',
                    }} />

                    <div style={{ flex: 1, minWidth: 0 }}>
                      <div style={{
                        fontSize: 12, fontWeight: isActive ? 600 : 400,
                        color: isActive ? 'var(--text)' : 'var(--text)',
                        whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis',
                      }}>
                        {title}
                      </div>
                      <div style={{ fontSize: 10, color: 'var(--text-muted)', marginTop: 1 }}>
                        {formatSessionTime(s.updated_at ?? s.created_at)}
                        {s.state === 'active' && (
                          <span style={{ color: 'var(--h-orange, #e07b39)', marginLeft: 4 }}>●</span>
                        )}
                      </div>
                    </div>

                    {/* Delete button — only visible on hover */}
                    <button
                      onClick={e => handleDeleteSession(e, s.session_id)}
                      style={{
                        flexShrink: 0, opacity: isHovered ? 1 : 0,
                        background: 'none', border: 'none', cursor: 'pointer',
                        color: 'var(--text-muted)', fontSize: 13, padding: '2px 4px',
                        borderRadius: 4, transition: 'opacity 0.1s',
                      }}
                      title="Delete conversation"
                    >
                      ✕
                    </button>
                  </div>
                )
              })}
            </div>
          ))}
        </div>
      </div>

      {/* ── Chat panel ───────────────────────────────────────────────────────── */}
      <div className="hr-page" style={{
        flex: 1, minWidth: 0,
        display: 'flex', flexDirection: 'column',
        height: '100%', overflow: 'hidden',
      }}>
        <div className="hr-page-header" style={{ flexShrink: 0 }}>
          <h2>AI Assistant</h2>
          <div style={{ display: 'flex', gap: 8 }}>
            {busy && (
              <button className="hr-btn" style={{ fontSize: 12 }} onClick={cancel}>Stop</button>
            )}
          </div>
        </div>

        {/* Message list */}
        <div style={{ flex: 1, overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: 12, paddingBottom: 16 }}>

          {/* History loading skeleton */}
          {isLoadingHistory && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10, padding: '8px 0' }}>
              {[70, 55, 80, 60].map((w, i) => (
                <div key={i} style={{ display: 'flex', justifyContent: i % 2 === 0 ? 'flex-end' : 'flex-start' }}>
                  <div style={{
                    width: `${w}%`, height: 38, borderRadius: 10,
                    background: 'var(--surface, #f0f0f0)',
                    animation: 'pulse 1.4s ease-in-out infinite',
                  }} />
                </div>
              ))}
            </div>
          )}

          {!isLoadingHistory && items.length === 0 && (
            <div style={{ textAlign: 'center', color: 'var(--text-muted)', marginTop: 60 }}>
              <p style={{ fontSize: 16, fontWeight: 500 }}>Ask me anything about your team</p>
              <div style={{ marginTop: 16, display: 'flex', flexDirection: 'column', gap: 8, alignItems: 'center' }}>
                {[
                  'Kolik hodin odpracoval Tomáš Ebert v dubnu?',
                  'Kdo pracuje na projektu Cetin CEM?',
                  'Jaký je přehled týmu?',
                  'Kolik máme aktivních kontraktů?',
                ].map((q, i) => (
                  <button key={i} className="hr-btn" style={{ fontSize: 13, maxWidth: 400 }}
                    onClick={() => { setInput(q); inputRef.current?.focus() }}>
                    {q}
                  </button>
                ))}
              </div>
            </div>
          )}

          {!isLoadingHistory && items.map((item: ChatItem, i: number) => {
            if (item.kind === 'text') {
              return (
                <div key={i} style={{ display: 'flex', justifyContent: item.role === 'user' ? 'flex-end' : 'flex-start' }}>
                  <div style={{
                    maxWidth: '80%', padding: '10px 14px',
                    background: item.role === 'user' ? 'var(--h-orange)' : 'var(--surface2)',
                    color: item.role === 'user' ? '#fff' : 'var(--text)',
                    borderRadius: item.role === 'user' ? '12px 12px 2px 12px' : '12px 12px 12px 2px',
                    fontSize: 14, lineHeight: 1.5,
                    whiteSpace: item.role === 'user' ? 'pre-wrap' : undefined,
                  }}>
                    {item.role === 'user'
                      ? item.content
                      : <MarkdownMessage content={item.content} onNavigate={navigate} />
                    }
                    {item.streaming && <span style={{ opacity: 0.4 }}> ▋</span>}
                  </div>
                </div>
              )
            }

            if (item.kind === 'tool_call') {
              return (
                <div key={i} style={{ display: 'flex', justifyContent: 'flex-start' }}>
                  <ToolCallBadge item={item} />
                </div>
              )
            }

            if (item.kind === 'approval') {
              return (
                <div key={i} style={{ display: 'flex', justifyContent: 'flex-start' }}>
                  <ApprovalCard
                    item={item} onConfirm={confirm}
                    toolLabels={TOOL_LABELS} fieldLabels={FIELD_LABELS} formatValue={formatHrValue}
                  />
                </div>
              )
            }

            return null
          })}

          {busy && (() => {
            const last = items[items.length - 1]
            const isStreaming = last?.kind === 'text' && (last as TextMessage).role === 'assistant' && (last as TextMessage).streaming
            return !isStreaming
          })() && (
            <div style={{ alignSelf: 'flex-start', padding: '10px 14px', background: 'var(--surface2)', borderRadius: '12px 12px 12px 2px', fontSize: 14, color: 'var(--text-muted)' }}>
              Thinking…
            </div>
          )}

          <div ref={messagesEndRef} />
        </div>

        {/* Context limit prompt */}
        {contextLimitReached && (
          <div style={{ flexShrink: 0, padding: '12px 14px', background: 'var(--surface2)', borderTop: '1px solid var(--border)', fontSize: 13 }}>
            <div style={{ color: 'var(--text-muted)', marginBottom: 10 }}>
              Conversation limit reached. How would you like to continue?
            </div>
            <div style={{ display: 'flex', gap: 8 }}>
              <button className="hr-btn hr-btn-primary" style={{ fontSize: 12 }} onClick={summarize}>
                Summarize &amp; continue
              </button>
              <button className="hr-btn" style={{ fontSize: 12 }} onClick={handleNewChat}>
                New conversation
              </button>
            </div>
          </div>
        )}

        {/* Input */}
        <div style={{ flexShrink: 0, display: 'flex', gap: 8, padding: '12px 0', borderTop: '1px solid var(--border)' }}>
          <textarea
            ref={inputRef}
            className="hr-input"
            style={{ flex: 1, minWidth: 0, resize: 'none', minHeight: 42, maxHeight: 120 }}
            placeholder="Ask about employees, projects, costs, profitability..."
            value={input}
            onChange={e => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            rows={1}
            disabled={busy || contextLimitReached || isLoadingHistory}
          />
          <button
            className="hr-btn hr-btn-primary"
            onClick={handleSend}
            disabled={busy || !input.trim() || contextLimitReached || isLoadingHistory}
            style={{ alignSelf: 'flex-end' }}
          >
            Send
          </button>
        </div>
      </div>
    </div>
  )
}
