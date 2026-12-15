import { useState, useRef, useCallback, useEffect } from 'react'
import type {
  ChatItem,
  TextMessage,
  ApprovalMessage,
  ToolCallMessage,
  OrchestratorChatOptions,
  OrchestratorChatReturn,
} from '../types'

export function useOrchestratorChat({
  orchestratorUrl,
  apiKey,
  agentId,
  sessionStorageKey,
}: OrchestratorChatOptions): OrchestratorChatReturn {
  // Each agent keeps its own conversation: a page that switches agents (and
  // remounts the chat with key={agentId}) restores that agent's session,
  // never another agent's.
  const storageKey = sessionStorageKey ?? (agentId ? `orchestrator-session-id:${agentId}` : 'orchestrator-session-id')
  // '' = the page is still looking its agent up.
  const agentPending = agentId === ''

  const [sessionId, setSessionId] = useState<string | null>(() => {
    try { return sessionStorage.getItem(storageKey) } catch { return null }
  })
  const [items, setItems] = useState<ChatItem[]>([])
  const [busy, setBusy] = useState(false)
  const [iterationLimitReached, setIterationLimitReached] = useState(false)
  const [isLoadingHistory, setIsLoadingHistory] = useState(false)
  const abortRef = useRef<AbortController | null>(null)
  // Tracks the last SSE event id seen, used to replay missed events on reconnect
  const lastEventIdRef = useRef<string>('')
  // Prevent double-loading on React Strict Mode double-mount
  const historyLoadedRef = useRef(false)

  const h = () => ({ Authorization: `Bearer ${apiKey}`, 'Content-Type': 'application/json' })

  // ── Session ──────────────────────────────────────────────────────────────────

  const ensureSession = useCallback(async (): Promise<string> => {
    if (sessionId) return sessionId

    const body: Record<string, string> = {}
    if (agentId) body.agent_id = agentId

    const resp = await fetch(`${orchestratorUrl}/sessions`, {
      method: 'POST',
      headers: h(),
      body: JSON.stringify(body),
    })
    if (!resp.ok) throw new Error(`Failed to create session: ${resp.status}`)
    const data = await resp.json()
    const sid = data.session_id as string
    try { sessionStorage.setItem(storageKey, sid) } catch { /* SSR / private mode */ }
    setSessionId(sid)
    return sid
  }, [sessionId, orchestratorUrl, apiKey, agentId, storageKey])

  // ── SSE stream reader ────────────────────────────────────────────────────────

  const runSSEStream = useCallback(async (sid: string, signal: AbortSignal, fromEventId?: string) => {
    const headers: Record<string, string> = { Authorization: `Bearer ${apiKey}` }
    if (fromEventId) headers['Last-Event-ID'] = fromEventId

    const streamResp = await fetch(`${orchestratorUrl}/chat/${sid}/stream`, {
      headers,
      signal,
    })
    if (!streamResp.ok || !streamResp.body) {
      throw new Error(`Stream failed: ${streamResp.status}`)
    }

    const reader = streamResp.body.getReader()
    const dec = new TextDecoder()
    let buf = '', eventType = '', eventData = '', eventId = ''

    try {
      outer: while (true) {
        const { done, value } = await reader.read()
        if (done) break
        buf += dec.decode(value, { stream: true })
        const lines = buf.split('\n')
        buf = lines.pop() ?? ''

        for (const line of lines) {
          if (line.startsWith('id: '))         eventId = line.slice(4).trim()
          else if (line.startsWith('event: ')) eventType = line.slice(7).trim()
          else if (line.startsWith('data: '))  eventData = line.slice(6).trim()
          else if (line === '' && eventType) {
            if (eventId) { lastEventIdRef.current = eventId; eventId = '' }
            const type = eventType
            const raw  = eventData
            eventType = ''; eventData = ''
            const data = raw ? (JSON.parse(raw) as Record<string, unknown>) : {}

            switch (type) {
              case 'text_delta': {
                const text = (data.text as string) ?? ''
                setItems(prev => {
                  const last = prev[prev.length - 1]
                  if (last?.kind === 'text' && last.role === 'assistant' && (last as TextMessage).streaming)
                    return [...prev.slice(0, -1), { ...last, content: last.content + text }]
                  return [...prev, { kind: 'text', role: 'assistant', content: text, streaming: true }]
                })
                break
              }

              case 'tool_call.started':
                setItems(prev => [...prev, {
                  kind: 'tool_call',
                  call_id: data.call_id as string,
                  tool: data.tool as string,
                  args: (data.args as Record<string, unknown>) ?? {},
                  done: false,
                } as ToolCallMessage])
                break

              case 'tool_call.result':
                setItems(prev => prev.map(item =>
                  item.kind === 'tool_call' && item.call_id === data.call_id
                    ? { ...item, result: typeof data.result === 'string' ? data.result : JSON.stringify(data.result), done: true }
                    : item
                ))
                break

              case 'approval_request.created':
                setItems(prev => prev.some(i => i.kind === 'approval' && i.request_id === data.request_id) ? prev : [...prev, {
                  kind: 'approval',
                  request_id: data.request_id as string,
                  tool: data.tool as string,
                  args: (data.args as Record<string, unknown>) ?? {},
                  risk: (data.risk as string) ?? 'medium',
                  approver_role: (data.approver_role as string) ?? '',
                  state: data.risk === 'high' ? 'waiting_external' : 'pending',
                } as ApprovalMessage])
                break

              case 'approval_request.resolved':
                setItems(prev => prev.map(item =>
                  item.kind === 'approval' && item.request_id === data.request_id
                    ? { ...item, state: resolvedState(data.decision as string), decided_by: data.decided_by as string }
                    : item
                ))
                break

              case 'session.iteration_limit':
                setIterationLimitReached(true)
                break

              case 'session.completed':
              case 'session.cancelled':
                setItems(prev => prev.map(item =>
                  item.kind === 'text' && item.role === 'assistant' && (item as TextMessage).streaming
                    ? { ...item, streaming: false }
                    : item
                ))
                break outer

              case 'session.awaiting_input':
                break outer

              case 'error':
                setItems(prev => [...prev, {
                  kind: 'text',
                  role: 'assistant',
                  content: `Error: ${(data.message as string) ?? 'unknown'}`,
                  streaming: false,
                }])
                break outer
            }
          }
        }
      }
    } finally {
      // Release the response body however we leave the loop — a terminal
      // event (`break outer`), an abort, or a parse error. Walking away
      // without this leaves the socket open: the browser holds it in its
      // per-origin pool (capped at 6, after which every further request
      // queues forever) and the server's SSE generator never sees the
      // disconnect, so it never unsubscribes its queue.
      try { await reader.cancel() } catch { /* already closed or aborted */ }
    }
  }, [orchestratorUrl, apiKey])

  // Open the SSE stream unless one is already open: after a decision sent
  // while no stream was listening, or for a reloaded session that waits on
  // one. Last-Event-ID replays only what was missed.
  const openStream = useCallback((sid: string) => {
    if (abortRef.current) return
    const abortCtrl = new AbortController()
    abortRef.current = abortCtrl
    setBusy(true)
    runSSEStream(sid, abortCtrl.signal, lastEventIdRef.current || undefined)
      .catch(err => {
        if ((err as Error)?.name !== 'AbortError') {
          setItems(prev => [...prev, {
            kind: 'text',
            role: 'assistant',
            content: `Error: ${(err as Error).message}`,
            streaming: false,
          }])
        }
      })
      .finally(() => {
        if (abortRef.current === abortCtrl) {
          setBusy(false)
          abortRef.current = null
        }
      })
  }, [runSSEStream])

  // ── Load session history ──────────────────────────────────────────────────────

  const loadSession = useCallback(async (sid: string) => {
    abortRef.current?.abort()
    abortRef.current = null
    lastEventIdRef.current = ''
    setBusy(false)
    setIterationLimitReached(false)
    setItems([])
    try { sessionStorage.setItem(storageKey, sid) } catch { /* SSR */ }
    setSessionId(sid)
    setIsLoadingHistory(true)
    try {
      const resp = await fetch(`${orchestratorUrl}/sessions/${sid}`, { headers: h() })
      if (!resp.ok) {
        // Session no longer exists — clear storage so next send creates a fresh one
        try { sessionStorage.removeItem(storageKey) } catch { /* SSR */ }
        setSessionId(null)
        return
      }
      const data = await resp.json() as {
        messages: Array<{ role: string; content: string | null }>
        pending_approval?: {
          request_id: string; tool: string; args: Record<string, unknown>; risk: string
          approver_role: string; expires_at?: string | null
        } | null
      }
      const loaded: ChatItem[] = (data.messages ?? [])
        .filter(m => (m.role === 'user' || m.role === 'assistant') && m.content)
        .map(m => ({ kind: 'text', role: m.role as 'user' | 'assistant', content: m.content! }))
      // A call still waiting for a decision: show its card again, and listen
      // for the decision, which may come long after the page was opened.
      const pending = data.pending_approval
      if (pending) {
        loaded.push({
          kind: 'approval',
          request_id: pending.request_id,
          tool: pending.tool,
          args: pending.args ?? {},
          risk: pending.risk,
          approver_role: pending.approver_role ?? '',
          state: pending.risk === 'high' ? 'waiting_external' : 'pending',
          expires_at: pending.expires_at ?? null,
        })
      }
      setItems(loaded)
      if (pending) openStream(sid)
    } finally {
      setIsLoadingHistory(false)
    }
  }, [orchestratorUrl, apiKey, storageKey, openStream])

  // Auto-load history for the session that was persisted across page navigations.
  useEffect(() => {
    if (historyLoadedRef.current || !sessionId) return
    historyLoadedRef.current = true
    loadSession(sessionId)
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  // ── Actions ──────────────────────────────────────────────────────────────────

  const send = useCallback(async (text: string) => {
    if (!text.trim() || busy || agentPending) return

    setItems(prev => [...prev, { kind: 'text', role: 'user', content: text }])
    setBusy(true)

    const abortCtrl = new AbortController()
    abortRef.current = abortCtrl

    try {
      const sid = await ensureSession()

      const postResp = await fetch(`${orchestratorUrl}/chat/${sid}/message`, {
        method: 'POST',
        headers: h(),
        body: JSON.stringify({ message: text }),
      })
      if (!postResp.ok) throw new Error(`Send failed: ${postResp.status}`)

      await runSSEStream(sid, abortCtrl.signal)
    } catch (err: unknown) {
      if ((err as Error)?.name !== 'AbortError') {
        setItems(prev => [...prev, {
          kind: 'text',
          role: 'assistant',
          content: `Error: ${(err as Error).message}`,
          streaming: false,
        }])
      }
    } finally {
      setBusy(false)
      abortRef.current = null
    }
  }, [busy, agentPending, ensureSession, orchestratorUrl, apiKey, runSSEStream])

  const confirm = useCallback(async (requestId: string, approved: boolean, args?: Record<string, unknown>) => {
    if (!sessionId) return

    // Optimistic update — reverted on failure
    setItems(prev => prev.map(item =>
      item.kind === 'approval' && item.request_id === requestId
        ? { ...item, state: approved ? 'approved' : 'rejected' }
        : item
    ))

    const resp = await fetch(`${orchestratorUrl}/chat/${sessionId}/confirm`, {
      method: 'POST',
      headers: h(),
      body: JSON.stringify({ approved, args: args ?? null }),
    })

    if (!resp.ok) {
      // Revert and surface the error
      setItems(prev => prev.map(item =>
        item.kind === 'approval' && item.request_id === requestId
          ? { ...item, state: 'pending' }
          : item
      ))
      const body = await resp.json().catch(() => null)
      setItems(prev => [...prev, {
        kind: 'text',
        role: 'assistant',
        content: `Approval failed (${resp.status}): ${(body as { detail?: string } | null)?.detail ?? 'unknown error'}`,
        streaming: false,
      }])
      return
    }

    // Reconnect SSE if the stream closed while we were waiting for the confirm POST.
    openStream(sessionId)
  }, [sessionId, orchestratorUrl, apiKey, openStream])

  const withdraw = useCallback(async (requestId: string) => {
    if (!sessionId) return
    const resp = await fetch(`${orchestratorUrl}/approvals/${requestId}/withdraw`, {
      method: 'POST',
      headers: h(),
    })
    if (!resp.ok) {
      // Most often a decision got there first; its event updates the card.
      const body = await resp.json().catch(() => null)
      setItems(prev => [...prev, {
        kind: 'text',
        role: 'assistant',
        content: `Could not withdraw the request (${resp.status}): ${(body as { detail?: string } | null)?.detail ?? 'unknown error'}`,
        streaming: false,
      }])
      return
    }
    setItems(prev => prev.map(item =>
      item.kind === 'approval' && item.request_id === requestId ? { ...item, state: 'withdrawn' } : item
    ))
    // The agent goes on and answers; listen if nothing is listening yet.
    openStream(sessionId)
  }, [sessionId, orchestratorUrl, apiKey, openStream])

  const cancel = useCallback(async () => {
    if (!sessionId || !busy) return
    abortRef.current?.abort()
    await fetch(`${orchestratorUrl}/chat/${sessionId}/cancel`, {
      method: 'POST',
      headers: h(),
    })
  }, [sessionId, busy, orchestratorUrl, apiKey])

  const clear = useCallback(() => {
    abortRef.current?.abort()
    abortRef.current = null
    lastEventIdRef.current = ''
    try { sessionStorage.removeItem(storageKey) } catch { /* SSR */ }
    setSessionId(null)
    setItems([])
    setBusy(false)
    setIterationLimitReached(false)
  }, [storageKey])

  const summarize = useCallback(async () => {
    const parts: string[] = []
    for (const item of items) {
      if (item.kind === 'text' && item.content.trim()) {
        parts.push(`${item.role === 'user' ? 'User' : 'Assistant'}: ${item.content.trim()}`)
      }
    }
    let history = parts.join('\n\n')
    if (history.length > 5000) history = '[Earlier messages omitted]\n\n' + history.slice(-5000)

    const ctxMsg =
      `You are resuming a conversation that hit its iteration limit. ` +
      `Below is the conversation history from the previous session:\n\n${history}\n\n` +
      `Briefly acknowledge that you have this context and are ready to continue.`

    abortRef.current?.abort()
    abortRef.current = null
    lastEventIdRef.current = ''
    try { sessionStorage.removeItem(storageKey) } catch { /* SSR */ }
    setIterationLimitReached(false)
    setItems([])
    setBusy(true)

    const abortCtrl = new AbortController()
    abortRef.current = abortCtrl

    try {
      const body: Record<string, string> = {}
      if (agentId) body.agent_id = agentId
      const sessResp = await fetch(`${orchestratorUrl}/sessions`, {
        method: 'POST',
        headers: h(),
        body: JSON.stringify(body),
      })
      if (!sessResp.ok) throw new Error(`Session creation failed: ${sessResp.status}`)
      const { session_id: sid } = await sessResp.json() as { session_id: string }
      try { sessionStorage.setItem(storageKey, sid) } catch { /* SSR */ }
      setSessionId(sid)

      const postResp = await fetch(`${orchestratorUrl}/chat/${sid}/message`, {
        method: 'POST',
        headers: h(),
        body: JSON.stringify({ message: ctxMsg }),
      })
      if (!postResp.ok) throw new Error(`Send failed: ${postResp.status}`)

      await runSSEStream(sid, abortCtrl.signal)
    } catch (err: unknown) {
      if ((err as Error)?.name !== 'AbortError') {
        setItems(prev => [...prev, {
          kind: 'text',
          role: 'assistant',
          content: `Error: ${(err as Error).message}`,
          streaming: false,
        }])
      }
    } finally {
      setBusy(false)
      abortRef.current = null
    }
  }, [items, agentId, orchestratorUrl, apiKey, storageKey, runSSEStream])

  return { items, busy, iterationLimitReached, agentPending, isLoadingHistory, sessionId, send, confirm, withdraw, cancel, clear, summarize, loadSession }
}

function resolvedState(decision: string): ApprovalMessage['state'] {
  switch (decision) {
    case 'approved': return 'approved'
    case 'withdrawn': return 'withdrawn'
    case 'time_out': return 'expired'
    default: return 'rejected'
  }
}
