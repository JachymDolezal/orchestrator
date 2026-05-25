import React, { useState, useRef, useEffect, useCallback } from 'react'
import { useNavigate } from 'react-router-dom'

// ── Config ────────────────────────────────────────────────────────────────────

const ORCHESTRATOR_URL = import.meta.env.VITE_ORCHESTRATOR_URL ?? 'http://localhost:9000'
const API_KEY = import.meta.env.VITE_ORCHESTRATOR_API_KEY ?? ''
const AGENT_ID = import.meta.env.VITE_ORCHESTRATOR_AGENT_ID ?? ''

const headers = () => ({ Authorization: `Bearer ${API_KEY}`, 'Content-Type': 'application/json' })

// ── Types ─────────────────────────────────────────────────────────────────────

type TextMessage = { kind: 'text'; role: 'user' | 'assistant'; content: string; streaming?: boolean }

type ApprovalMessage = {
  kind: 'approval'
  request_id: string
  tool: string
  args: Record<string, unknown>
  risk: string
  approver_role: string
  state: 'pending' | 'approved' | 'rejected' | 'waiting_external'
  decided_by?: string
}

type ToolCallMessage = {
  kind: 'tool_call'
  call_id: string
  tool: string
  args: Record<string, unknown>
  result?: string
  done: boolean
}

type ChatItem = TextMessage | ApprovalMessage | ToolCallMessage

// ── Markdown renderer ─────────────────────────────────────────────────────────

function InlineFormatted({ text, navigate }: { text: string; navigate?: (p: string) => void }) {
  const parts: React.ReactNode[] = []
  let remaining = text
  let key = 0

  while (remaining) {
    const boldMatch = remaining.match(/\*\*(.+?)\*\*/)
    const codeMatch = remaining.match(/`(.+?)`/)
    const linkMatch = remaining.match(/\[([^\]]+)\]\(([^)\s]+)\)/)

    const first = [boldMatch, codeMatch, linkMatch]
      .filter(Boolean)
      .sort((a, b) => (a!.index ?? 0) - (b!.index ?? 0))[0]

    if (!first) { parts.push(remaining); break }
    const idx = first.index ?? 0
    if (idx > 0) parts.push(remaining.slice(0, idx))

    if (first === boldMatch) {
      parts.push(<strong key={key++}>{first[1]}</strong>)
    } else if (first === codeMatch) {
      parts.push(<code key={key++} style={{ background: 'var(--surface)', padding: '1px 4px', borderRadius: 3, fontSize: 12 }}>{first[1]}</code>)
    } else if (first === linkMatch) {
      const href = linkMatch![2]
      if (href.startsWith('/') && navigate) {
        parts.push(<a key={key++} href={href} onClick={e => { e.preventDefault(); navigate(href) }} style={{ color: 'var(--primary)', textDecoration: 'underline', cursor: 'pointer' }}>{linkMatch![1]}</a>)
      } else {
        parts.push(<a key={key++} href={href} style={{ color: 'var(--primary)', textDecoration: 'underline' }}>{linkMatch![1]}</a>)
      }
    }
    remaining = remaining.slice(idx + first[0].length)
  }
  return <>{parts}</>
}

function renderMarkdown(text: string, navigate?: (p: string) => void): React.ReactNode {
  const lines = text.split('\n')
  const elements: React.ReactNode[] = []
  let i = 0

  while (i < lines.length) {
    const line = lines[i]
    if (line.includes('|') && i + 1 < lines.length && lines[i + 1].match(/^\|?[\s-|]+\|?$/)) {
      const headers = line.split('|').map(s => s.trim()).filter(Boolean)
      i += 2
      const rows: string[][] = []
      while (i < lines.length && lines[i].includes('|')) {
        rows.push(lines[i].split('|').map(s => s.trim()).filter(Boolean))
        i++
      }
      elements.push(
        <table key={`t${i}`} style={{ borderCollapse: 'collapse', margin: '8px 0', fontSize: 13, width: '100%' }}>
          <thead><tr>{headers.map((h, j) => <th key={j} style={{ border: '1px solid var(--border)', padding: '4px 8px', textAlign: 'left', background: 'var(--surface)', fontWeight: 600 }}><InlineFormatted text={h} navigate={navigate} /></th>)}</tr></thead>
          <tbody>{rows.map((row, ri) => <tr key={ri}>{row.map((cell, ci) => <td key={ci} style={{ border: '1px solid var(--border)', padding: '4px 8px' }}><InlineFormatted text={cell} navigate={navigate} /></td>)}</tr>)}</tbody>
        </table>
      )
      continue
    }
    if (!line.trim()) { elements.push(<div key={`s${i}`} style={{ height: 8 }} />); i++; continue }
    const hm = line.match(/^(#{1,3})\s+(.+)$/)
    if (hm) {
      const size = hm[1].length === 1 ? 16 : hm[1].length === 2 ? 14 : 13
      elements.push(<div key={`h${i}`} style={{ fontWeight: 600, fontSize: size, margin: '6px 0' }}><InlineFormatted text={hm[2]} navigate={navigate} /></div>)
      i++; continue
    }
    if (line.match(/^\s*[-*]\s/)) {
      elements.push(<div key={`l${i}`} style={{ paddingLeft: 16 }}>• <InlineFormatted text={line.replace(/^\s*[-*]\s/, '')} navigate={navigate} /></div>)
      i++; continue
    }
    const nm = line.match(/^\s*(\d+)\.\s(.+)$/)
    if (nm) {
      elements.push(<div key={`n${i}`} style={{ paddingLeft: 16 }}>{nm[1]}. <InlineFormatted text={nm[2]} navigate={navigate} /></div>)
      i++; continue
    }
    elements.push(<div key={`p${i}`}><InlineFormatted text={line} navigate={navigate} /></div>)
    i++
  }
  return <>{elements}</>
}

// ── Approval card helpers ─────────────────────────────────────────────────────

const TOOL_LABELS: Record<string, string> = {
  create_employee: 'Create employee',
  update_employee: 'Update employee',
  create_contract: 'Create contract',
  update_contract: 'Update contract',
  delete_contract: 'Delete contract',
  undo_change: 'Undo change',
  generate_contract_document: 'Generate document',
}

const FIELD_LABELS: Record<string, string> = {
  first_name: 'First name', last_name: 'Last name', name: 'Employee',
  employee_name: 'Employee', email_work: 'Work email', email_personal: 'Personal email',
  phone_work: 'Work phone', phone_personal: 'Personal phone', department: 'Department',
  position: 'Position', hire_date: 'Hire date', contract_type: 'Contract type',
  employer: 'Employer', hourly_rate: 'Hourly rate', monthly_rate: 'Monthly rate',
  rate_currency: 'Currency', valid_from: 'Valid from', valid_to: 'Valid to',
  weekly_hours: 'Weekly hours (h)', notice_period_days: 'Notice period (days)',
  field: 'Field', value: 'New value', doc_type: 'Document type',
  reason: 'Reason', audit_id: 'Change ID', status: 'Status',
}

function fieldLabel(key: string) {
  return FIELD_LABELS[key] ?? key.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase())
}

function fieldValue(key: string, val: unknown): string {
  if (val === null || val === undefined || val === '') return '—'
  if (typeof val === 'boolean') return val ? 'Yes' : 'No'
  if ((key === 'hourly_rate' || key === 'monthly_rate') && typeof val === 'number')
    return `${val.toLocaleString()} CZK`
  if (key === 'weekly_hours' && typeof val === 'number') return `${val} h/week`
  return String(val)
}

// ── Approval card ─────────────────────────────────────────────────────────────

function ApprovalCard({
  item,
  onConfirm,
}: {
  item: ApprovalMessage
  onConfirm: (requestId: string, approved: boolean) => void
}) {
  const riskColor = item.risk === 'high' ? 'var(--error, #e53e3e)' : 'var(--h-orange, #e07b39)'
  const riskLabel = item.risk === 'high' ? 'High risk' : 'Needs approval'
  const toolLabel = TOOL_LABELS[item.tool] ?? item.tool.replace(/_/g, ' ')

  const args = Object.entries(item.args).filter(([, v]) => v !== null && v !== undefined && v !== '')

  return (
    <div style={{
      border: `1px solid ${riskColor}`,
      borderRadius: 8,
      padding: '12px 14px',
      background: 'var(--surface2)',
      maxWidth: '80%',
      fontSize: 13,
    }}>
      {/* Header */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 10 }}>
        <span style={{ background: riskColor, color: '#fff', borderRadius: 4, padding: '2px 8px', fontSize: 11, fontWeight: 600 }}>{riskLabel}</span>
        <span style={{ fontWeight: 600 }}>{toolLabel}</span>
      </div>

      {/* Args as field/value rows */}
      {args.length > 0 && (
        <div style={{ marginBottom: 12, display: 'flex', flexDirection: 'column', gap: 4 }}>
          {args.map(([key, val]) => (
            <div key={key} style={{ display: 'flex', gap: 8, alignItems: 'baseline' }}>
              <span style={{ color: 'var(--text-muted)', minWidth: 130, fontSize: 12 }}>{fieldLabel(key)}</span>
              <span style={{ fontWeight: 500 }}>{fieldValue(key, val)}</span>
            </div>
          ))}
        </div>
      )}

      {/* Actions / status */}
      {item.state === 'pending' && (
        <div style={{ display: 'flex', gap: 8 }}>
          <button className="hr-btn hr-btn-primary" style={{ fontSize: 12, padding: '4px 14px' }} onClick={() => onConfirm(item.request_id, true)}>Approve</button>
          <button className="hr-btn" style={{ fontSize: 12, padding: '4px 14px' }} onClick={() => onConfirm(item.request_id, false)}>Reject</button>
        </div>
      )}
      {item.state === 'approved' && (
        <div style={{ color: 'var(--success, #38a169)', fontWeight: 600, fontSize: 12 }}>
          ✓ Approved{item.decided_by ? ` by ${item.decided_by}` : ''}
        </div>
      )}
      {item.state === 'rejected' && (
        <div style={{ color: 'var(--error, #e53e3e)', fontWeight: 600, fontSize: 12 }}>
          ✗ Rejected{item.decided_by ? ` by ${item.decided_by}` : ''}
        </div>
      )}
      {item.state === 'waiting_external' && (
        <div style={{ color: 'var(--text-muted)', fontSize: 12 }}>
          Waiting for {item.approver_role || 'external'} approval…
        </div>
      )}
    </div>
  )
}

// ── Tool call indicator ───────────────────────────────────────────────────────

function ToolCallBadge({ item }: { item: ToolCallMessage }) {
  return (
    <div style={{
      display: 'inline-flex',
      alignItems: 'center',
      gap: 6,
      padding: '4px 10px',
      borderRadius: 6,
      background: 'var(--surface)',
      border: '1px solid var(--border)',
      fontSize: 12,
      color: 'var(--text-muted)',
      maxWidth: '80%',
    }}>
      {!item.done ? (
        <span style={{ animation: 'spin 1s linear infinite', display: 'inline-block' }}>⟳</span>
      ) : (
        <span>✓</span>
      )}
      <code style={{ fontSize: 11 }}>{item.tool}</code>
      {item.done && item.result && (
        <span style={{ color: 'var(--text-muted)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', maxWidth: 200 }}>
          → {item.result.slice(0, 60)}{item.result.length > 60 ? '…' : ''}
        </span>
      )}
    </div>
  )
}

// ── Main component ────────────────────────────────────────────────────────────

export default function AiChatPage() {
  const navigate = useNavigate()
  const [sessionId, setSessionId] = useState<string | null>(() => sessionStorage.getItem('orchestrator-session-id'))
  const [items, setItems] = useState<ChatItem[]>([])
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const [contextLimitReached, setContextLimitReached] = useState(false)
  const messagesEndRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLTextAreaElement>(null)
  const esRef = useRef<EventSource | null>(null)

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [items])

  const ensureSession = useCallback(async (): Promise<string> => {
    if (sessionId) return sessionId

    const body: Record<string, string> = {}
    if (AGENT_ID) body.agent_id = AGENT_ID

    const resp = await fetch(`${ORCHESTRATOR_URL}/sessions`, {
      method: 'POST',
      headers: headers(),
      body: JSON.stringify(body),
    })
    if (!resp.ok) throw new Error(`Failed to create session: ${resp.status}`)
    const data = await resp.json()
    const sid = data.session_id as string
    sessionStorage.setItem('orchestrator-session-id', sid)
    setSessionId(sid)
    return sid
  }, [sessionId])

  // Mirrors chat.py: POST message first, then open stream and read until session.completed.
  // A fresh stream is opened for each message — the server closes it via session.completed.
  const handleSend = useCallback(async (text?: string) => {
    const msg = (text ?? input).trim()
    if (!msg || busy) return

    setItems(prev => [...prev, { kind: 'text', role: 'user', content: msg }])
    setInput('')
    setBusy(true)

    const abortCtrl = new AbortController()
    esRef.current = abortCtrl as unknown as EventSource

    try {
      const sid = await ensureSession()

      // 1. POST message — engine task is created but hasn't run yet (asyncio cooperative)
      const postResp = await fetch(`${ORCHESTRATOR_URL}/chat/${sid}/message`, {
        method: 'POST',
        headers: headers(),
        body: JSON.stringify({ message: msg }),
      })
      if (!postResp.ok) throw new Error(`Send failed: ${postResp.status}`)

      // 2. Open stream — engine hasn't emitted events yet so nothing is missed
      const streamResp = await fetch(`${ORCHESTRATOR_URL}/chat/${sid}/stream`, {
        headers: { Authorization: `Bearer ${API_KEY}` },
        signal: abortCtrl.signal,
      })
      if (!streamResp.ok || !streamResp.body) throw new Error(`Stream failed: ${streamResp.status}`)

      const reader = streamResp.body.getReader()
      const dec = new TextDecoder()
      let buf = '', eventType = '', eventData = ''

      outer: while (true) {
        const { done, value } = await reader.read()
        if (done) break
        buf += dec.decode(value, { stream: true })
        const lines = buf.split('\n')
        buf = lines.pop() ?? ''

        for (const line of lines) {
          if (line.startsWith('event: '))     eventType = line.slice(7).trim()
          else if (line.startsWith('data: ')) eventData = line.slice(6).trim()
          else if (line === '' && eventType) {
            const type = eventType; const raw = eventData
            eventType = ''; eventData = ''

            const data = raw ? (JSON.parse(raw) as Record<string, unknown>) : {}

            if (type === 'text_delta') {
              const text = (data.text as string) ?? ''
              setItems(prev => {
                const last = prev[prev.length - 1]
                if (last?.kind === 'text' && last.role === 'assistant' && last.streaming)
                  return [...prev.slice(0, -1), { ...last, content: last.content + text }]
                return [...prev, { kind: 'text', role: 'assistant', content: text, streaming: true }]
              })
            } else if (type === 'tool_call.started') {
              setItems(prev => [...prev, { kind: 'tool_call', call_id: data.call_id as string, tool: data.tool as string, args: (data.args as Record<string, unknown>) ?? {}, done: false }])
            } else if (type === 'tool_call.result') {
              setItems(prev => prev.map(item =>
                item.kind === 'tool_call' && item.call_id === data.call_id
                  ? { ...item, result: typeof data.result === 'string' ? data.result : JSON.stringify(data.result), done: true }
                  : item
              ))
            } else if (type === 'approval_request.created') {
              setItems(prev => [...prev, {
                kind: 'approval',
                request_id: data.request_id as string,
                tool: data.tool as string,
                args: (data.args as Record<string, unknown>) ?? {},
                risk: (data.risk as string) ?? 'medium',
                approver_role: (data.approver_role as string) ?? '',
                state: data.risk === 'high' ? 'waiting_external' : 'pending',
              } as ApprovalMessage])
            } else if (type === 'approval_request.resolved') {
              setItems(prev => prev.map(item =>
                item.kind === 'approval' && item.request_id === data.request_id
                  ? { ...item, state: data.decision === 'approved' ? 'approved' : 'rejected', decided_by: data.decided_by as string }
                  : item
              ))
            } else if (type === 'session.context_limit') {
              setContextLimitReached(true)
            } else if (type === 'session.completed' || type === 'session.cancelled') {
              setItems(prev => prev.map(item =>
                item.kind === 'text' && item.role === 'assistant' && (item as TextMessage).streaming
                  ? { ...item, streaming: false } : item
              ))
              break outer  // stream done — next message opens a fresh one
            } else if (type === 'session.awaiting_input') {
              break outer  // agent asked a question; user types reply
            } else if (type === 'error') {
              setItems(prev => [...prev, { kind: 'text', role: 'assistant', content: `Error: ${(data.message as string) ?? 'unknown'}`, streaming: false }])
              break outer
            }
          }
        }
      }
    } catch (err: unknown) {
      if ((err as Error)?.name !== 'AbortError') {
        setItems(prev => [...prev, { kind: 'text', role: 'assistant', content: `Error: ${(err as Error).message}`, streaming: false }])
      }
    } finally {
      setBusy(false)
      esRef.current = null
      inputRef.current?.focus()
    }
  }, [input, busy, ensureSession])

  const handleConfirm = useCallback(async (requestId: string, approved: boolean) => {
    if (!sessionId) return
    setItems(prev => prev.map(item =>
      item.kind === 'approval' && item.request_id === requestId
        ? { ...item, state: approved ? 'approved' : 'rejected' }
        : item
    ))
    await fetch(`${ORCHESTRATOR_URL}/chat/${sessionId}/confirm`, {
      method: 'POST',
      headers: headers(),
      body: JSON.stringify({ approved, request_id: requestId }),
    })
  }, [sessionId])

  const handleCancel = useCallback(async () => {
    if (!sessionId || !busy) return
    ;(esRef.current as unknown as AbortController)?.abort()
    await fetch(`${ORCHESTRATOR_URL}/chat/${sessionId}/cancel`, { method: 'POST', headers: headers() })
  }, [sessionId, busy])

  const handleClear = () => {
    ;(esRef.current as unknown as AbortController)?.abort()
    esRef.current = null
    sessionStorage.removeItem('orchestrator-session-id')
    setSessionId(null)
    setItems([])
    setBusy(false)
    setContextLimitReached(false)
  }

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); handleSend() }
  }

  return (
    <div className="hr-page" style={{ display: 'flex', flexDirection: 'column', height: 'calc(100vh - 48px)', maxWidth: '50vw', minWidth: 400 }}>
      <style>{`@keyframes spin { from { transform: rotate(0deg) } to { transform: rotate(360deg) } }`}</style>

      <div className="hr-page-header" style={{ flexShrink: 0 }}>
        <h2>AI Assistant</h2>
        <div style={{ display: 'flex', gap: 8 }}>
          {busy && (
            <button className="hr-btn" style={{ fontSize: 12 }} onClick={handleCancel}>Stop</button>
          )}
          {items.length > 0 && (
            <button className="hr-btn" style={{ fontSize: 12 }} onClick={handleClear}>Clear</button>
          )}
        </div>
      </div>

      {/* Message list */}
      <div style={{ flex: 1, overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: 12, paddingBottom: 16 }}>
        {items.length === 0 && (
          <div style={{ textAlign: 'center', color: 'var(--text-muted)', marginTop: 60 }}>
            <p style={{ fontSize: 16, fontWeight: 500 }}>Ask me anything about your team</p>
            <div style={{ marginTop: 16, display: 'flex', flexDirection: 'column', gap: 8, alignItems: 'center' }}>
              {[
                'Kolik hodin odpracoval Tomáš Ebert v dubnu?',
                'Kdo pracuje na projektu Cetin CEM?',
                'Jaký je přehled týmu?',
                'Kolik máme aktivních kontraktů?',
              ].map((q, i) => (
                <button key={i} className="hr-btn" style={{ fontSize: 13, maxWidth: 400 }} onClick={() => { setInput(q); inputRef.current?.focus() }}>
                  {q}
                </button>
              ))}
            </div>
          </div>
        )}

        {items.map((item, i) => {
          if (item.kind === 'text') {
            return (
              <div key={i} style={{ display: 'flex', justifyContent: item.role === 'user' ? 'flex-end' : 'flex-start' }}>
                <div style={{
                  maxWidth: '80%',
                  padding: '10px 14px',
                  background: item.role === 'user' ? 'var(--h-orange)' : 'var(--surface2)',
                  color: item.role === 'user' ? '#fff' : 'var(--text)',
                  borderRadius: item.role === 'user' ? '12px 12px 2px 12px' : '12px 12px 12px 2px',
                  fontSize: 14,
                  lineHeight: 1.5,
                  whiteSpace: item.role === 'user' ? 'pre-wrap' : undefined,
                }}>
                  {item.role === 'user' ? item.content : renderMarkdown(item.content, navigate)}
                  {item.streaming && <span style={{ opacity: 0.4, animation: 'pulse 1s infinite' }}> ▋</span>}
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
                <ApprovalCard item={item} onConfirm={handleConfirm} />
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

      {/* Context limit banner */}
      {contextLimitReached && (
        <div style={{
          flexShrink: 0,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 12,
          padding: '10px 14px',
          background: 'var(--surface2)',
          borderTop: '1px solid var(--border)',
          fontSize: 13,
          color: 'var(--text-muted)',
        }}>
          <span>This conversation has reached its limit. Start a new chat to continue.</span>
          <button className="hr-btn hr-btn-primary" style={{ fontSize: 12, whiteSpace: 'nowrap' }} onClick={handleClear}>
            New conversation
          </button>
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
          disabled={busy || contextLimitReached}
        />
        <button
          className="hr-btn hr-btn-primary"
          onClick={() => handleSend()}
          disabled={busy || !input.trim() || contextLimitReached}
          style={{ alignSelf: 'flex-end' }}
        >
          Send
        </button>
      </div>
    </div>
  )
}
