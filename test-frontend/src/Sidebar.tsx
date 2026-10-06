import type { OrchestratorSessionSummary } from '@bitswan/orchestrator-ui'
import { MessageSquarePlusIcon, XIcon } from 'lucide-react'

import { Button } from '@/components/ui/button'
import { ScrollArea } from '@/components/ui/scroll-area'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Separator } from '@/components/ui/separator'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { cn } from '@/lib/utils'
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
    <aside className="bg-card flex h-screen w-64 flex-none flex-col border-r">
      <div className="flex flex-col gap-2 p-3">
        <Select value={currentAgentId} onValueChange={onNewChat}>
          <SelectTrigger size="sm" aria-label="Agent">
            <SelectValue placeholder="Select an agent" />
          </SelectTrigger>
          <SelectContent>
            {agents.map(a => (
              <SelectItem key={a.agent_id} value={a.agent_id}>{a.name}</SelectItem>
            ))}
          </SelectContent>
        </Select>

        <Button size="sm" onClick={() => onNewChat(currentAgentId)}>
          <MessageSquarePlusIcon />
          New chat
        </Button>

        {isAdmin && (
          <Tabs value={view} onValueChange={v => onSetView(v as 'chat' | 'admin')}>
            <TabsList className="w-full">
              <TabsTrigger value="chat">Chat</TabsTrigger>
              <TabsTrigger value="admin">Admin</TabsTrigger>
            </TabsList>
          </Tabs>
        )}
      </div>

      <Separator />

      <ScrollArea className="flex-1">
        <div className="flex flex-col gap-0.5 p-2">
          {loadingSessions && (
            <p className="text-muted-foreground p-2 text-xs">Loading…</p>
          )}
          {!loadingSessions && sessions.length === 0 && (
            <p className="text-muted-foreground p-2 text-xs">No sessions yet.</p>
          )}
          {sessions.map(s => (
            <div
              key={s.session_id}
              onClick={() => onSelectSession(s.session_id)}
              className={cn(
                'group flex cursor-pointer items-start justify-between gap-1 rounded-md px-2 py-1.5 transition-colors',
                s.session_id === activeSessionId ? 'bg-accent' : 'hover:bg-accent/50',
              )}
            >
              <div className="min-w-0 flex-1">
                <div className="truncate text-xs">{s.preview || '(empty session)'}</div>
                <div className="text-muted-foreground text-[11px]">
                  {isAdmin && s.user_id ? `${s.user_id} · ` : ''}
                  {timeAgo(s.updated_at ?? s.created_at)}
                </div>
              </div>
              <Button
                variant="ghost"
                size="icon-sm"
                title="Delete session"
                className="text-muted-foreground hover:text-destructive opacity-0 transition-opacity group-hover:opacity-100"
                onClick={e => { e.stopPropagation(); onDeleteSession(s.session_id) }}
              >
                <XIcon />
              </Button>
            </div>
          ))}
        </div>
      </ScrollArea>
    </aside>
  )
}
