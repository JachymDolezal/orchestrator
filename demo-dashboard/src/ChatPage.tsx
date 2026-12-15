import { useRef, useEffect, useState } from 'react'
import {
  ApprovalCard,
  ToolCallBadge,
  MarkdownMessage,
  type ChatItem,
} from '@bitswan/orchestrator-ui'
import { SendIcon, SquareIcon, TriangleAlertIcon } from 'lucide-react'

import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { ScrollArea } from '@/components/ui/scroll-area'
import { cn } from '@/lib/utils'

interface ChatPageProps {
  items: ChatItem[]
  busy: boolean
  iterationLimitReached: boolean
  isLoadingHistory: boolean
  send: (text: string) => void
  confirm: (requestId: string, approved: boolean, args?: Record<string, unknown>) => void
  cancel: () => void
}

export default function ChatPage({ items, busy, iterationLimitReached, isLoadingHistory, send, confirm, cancel }: ChatPageProps) {
  const [input, setInput] = useState('')
  const viewportRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    viewportRef.current?.scrollTo({ top: viewportRef.current.scrollHeight })
  }, [items])

  function handleSend() {
    if (!input.trim()) return
    send(input.trim())
    setInput('')
  }

  return (
    <div className="mx-auto flex w-full max-w-3xl flex-1 flex-col overflow-hidden">
      <ScrollArea className="flex-1" viewportRef={viewportRef}>
        <div className="flex flex-col gap-3 p-4">
          {isLoadingHistory && (
            <p className="text-muted-foreground text-sm">Loading history…</p>
          )}
          {items.map((item, i) => {
            if (item.kind === 'text') {
              const isUser = item.role === 'user'
              return (
                <div key={i} className={cn('max-w-[80%]', isUser ? 'self-end' : 'self-start')}>
                  <div
                    className={cn(
                      'rounded-xl px-3.5 py-2 text-sm',
                      isUser
                        ? 'bg-primary text-primary-foreground whitespace-pre-wrap'
                        : 'bg-muted text-foreground markdown-body',
                    )}
                  >
                    {isUser ? item.content : <MarkdownMessage content={item.content} />}
                  </div>
                </div>
              )
            }
            if (item.kind === 'tool_call') {
              return <div key={i} className="self-start"><ToolCallBadge item={item} /></div>
            }
            if (item.kind === 'approval') {
              return <div key={i}><ApprovalCard item={item} onConfirm={confirm} /></div>
            }
            return null
          })}
        </div>
      </ScrollArea>

      {iterationLimitReached && (
        <Alert variant="warning" className="rounded-none border-x-0 border-b-0">
          <TriangleAlertIcon />
          <AlertDescription>
            This session hit its iteration limit. Start a new chat to continue.
          </AlertDescription>
        </Alert>
      )}

      <div className="flex items-center gap-2 border-t p-3">
        <Input
          value={input}
          onChange={e => setInput(e.target.value)}
          onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); handleSend() } }}
          disabled={busy || iterationLimitReached}
          placeholder="Ask the assistant…"
        />
        {busy ? (
          <Button variant="outline" onClick={cancel}>
            <SquareIcon />
            Cancel
          </Button>
        ) : (
          <Button onClick={handleSend} disabled={iterationLimitReached || !input.trim()}>
            <SendIcon />
            Send
          </Button>
        )}
      </div>
    </div>
  )
}
