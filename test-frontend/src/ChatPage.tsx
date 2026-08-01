import { useRef, useEffect, useState } from 'react'
import {
  ApprovalCard,
  ToolCallBadge,
  MarkdownMessage,
  type ChatItem,
} from '@bitswan/orchestrator-ui'

interface ChatPageProps {
  items: ChatItem[]
  busy: boolean
  contextLimitReached: boolean
  isLoadingHistory: boolean
  send: (text: string) => void
  confirm: (requestId: string, approved: boolean, args?: Record<string, unknown>) => void
  cancel: () => void
}

export default function ChatPage({ items, busy, contextLimitReached, isLoadingHistory, send, confirm, cancel }: ChatPageProps) {
  const [input, setInput] = useState('')
  const listRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    listRef.current?.scrollTo({ top: listRef.current.scrollHeight })
  }, [items])

  function handleSend() {
    if (!input.trim()) return
    send(input.trim())
    setInput('')
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100vh', flex: 1, maxWidth: 760, margin: '0 auto', width: '100%' }}>
      <div ref={listRef} style={{ flex: 1, overflowY: 'auto', padding: 16, display: 'flex', flexDirection: 'column', gap: 10 }}>
        {isLoadingHistory && <p style={{ color: '#888' }}>Loading history…</p>}
        {items.map((item, i) => {
          if (item.kind === 'text') {
            return (
              <div key={i} style={{ alignSelf: item.role === 'user' ? 'flex-end' : 'flex-start', maxWidth: '80%' }}>
                <div style={{
                  background: item.role === 'user' ? '#2b6ca3' : '#f0f0f0',
                  color: item.role === 'user' ? '#fff' : '#111',
                  padding: '8px 14px', borderRadius: 12, whiteSpace: 'pre-wrap',
                }}>
                  {item.role === 'assistant' ? <MarkdownMessage content={item.content} /> : item.content}
                </div>
              </div>
            )
          }
          if (item.kind === 'tool_call') {
            return <div key={i}><ToolCallBadge item={item} /></div>
          }
          if (item.kind === 'approval') {
            return <div key={i}><ApprovalCard item={item} onConfirm={confirm} /></div>
          }
          return null
        })}
      </div>

      {contextLimitReached && (
        <div style={{ padding: '8px 16px', background: '#fff3cd', fontSize: 13 }}>
          This session hit its context limit. Start a new chat to continue.
        </div>
      )}

      <div style={{ display: 'flex', gap: 8, padding: 12, borderTop: '1px solid #ddd' }}>
        <input
          value={input}
          onChange={e => setInput(e.target.value)}
          onKeyDown={e => e.key === 'Enter' && !e.shiftKey && handleSend()}
          disabled={busy || contextLimitReached}
          placeholder="Ask the assistant…"
          style={{ flex: 1, padding: '8px 12px', borderRadius: 8, border: '1px solid #ccc' }}
        />
        {busy
          ? <button onClick={cancel}>Cancel</button>
          : <button onClick={handleSend} disabled={contextLimitReached}>Send</button>}
      </div>
    </div>
  )
}
