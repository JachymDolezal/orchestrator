import { useEffect, useState, useRef } from 'react'
import { useAuth } from 'react-oidc-context'
import { useOrchestratorChat, useOrchestratorSessions } from '@bitswan/orchestrator-ui'
import { LogOutIcon, TriangleAlertIcon, XIcon } from 'lucide-react'

import { Alert, AlertDescription } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { rolesFromToken } from './jwt'
import { DEV_NO_AUTH, DEV_TOKEN, DEV_USERNAME } from './devAuth'
import * as api from './api'
import type { Agent } from './api'
import Sidebar from './Sidebar'
import ChatPage from './ChatPage'
import AdminPanel from './AdminPanel'

const ORCHESTRATOR_URL = import.meta.env.VITE_ORCHESTRATOR_URL
const DEFAULT_AGENT_ID = import.meta.env.VITE_ORCHESTRATOR_AGENT_ID

export default function Workspace() {
  const auth = useAuth()
  const accessToken = (DEV_NO_AUTH ? DEV_TOKEN : auth.user?.access_token) ?? ''
  const username = DEV_NO_AUTH
    ? DEV_USERNAME
    : (auth.user?.profile.preferred_username as string) ?? (auth.user?.profile.sub ?? '')
  const roles = accessToken ? rolesFromToken(accessToken) : []
  const isAdmin = roles.includes('admin')

  const [view, setView] = useState<'chat' | 'admin'>('chat')
  const [deleteError, setDeleteError] = useState<string | null>(null)
  const [agents, setAgents] = useState<Agent[]>([])
  const [currentAgentId, setCurrentAgentId] = useState(DEFAULT_AGENT_ID)

  const refreshAgents = () => {
    api.listAgents(accessToken).then(list => {
      // Only show agents this user is actually allowed to start a session
      // with — mirrors the server-side allowed_roles check in POST /sessions,
      // so the picker doesn't dead-end on a 403.
      const usable = list.filter(a => a.allowed_roles.length === 0 || isAdmin || a.allowed_roles.some(r => roles.includes(r)))
      setAgents(usable)
      if (!usable.find(a => a.agent_id === currentAgentId) && usable[0]) {
        setCurrentAgentId(usable[0].agent_id)
      }
    }).catch(() => { /* non-fatal for the chat itself */ })
  }
  useEffect(refreshAgents, [accessToken]) // eslint-disable-line react-hooks/exhaustive-deps

  const chat = useOrchestratorChat({
    orchestratorUrl: ORCHESTRATOR_URL,
    apiKey: accessToken,
    agentId: currentAgentId,
  })
  const sessionsList = useOrchestratorSessions({ orchestratorUrl: ORCHESTRATOR_URL, apiKey: accessToken })

  // Refresh the sidebar once a turn finishes, so new sessions/previews show up.
  const wasBusy = useRef(false)
  useEffect(() => {
    if (wasBusy.current && !chat.busy) sessionsList.refresh()
    wasBusy.current = chat.busy
  }, [chat.busy]) // eslint-disable-line react-hooks/exhaustive-deps

  function handleNewChat(agentId: string) {
    chat.clear()
    setCurrentAgentId(agentId)
    setView('chat')
  }

  function handleSelectSession(id: string) {
    chat.loadSession(id)
    setView('chat')
  }

  async function handleDeleteSession(id: string) {
    const error = await sessionsList.deleteSession(id)
    setDeleteError(error)
    if (!error && id === chat.sessionId) chat.clear()
  }

  async function handleLogout() {
    chat.clear()
    if (DEV_NO_AUTH) return  // no OIDC session exists to sign out of
    await auth.removeUser()
    await auth.signoutRedirect()
  }

  return (
    <div className="flex h-screen">
      <Sidebar
        sessions={sessionsList.sessions}
        loadingSessions={sessionsList.loading}
        activeSessionId={chat.sessionId}
        onSelectSession={handleSelectSession}
        onDeleteSession={handleDeleteSession}
        agents={agents}
        currentAgentId={currentAgentId}
        onNewChat={handleNewChat}
        isAdmin={isAdmin}
        view={view}
        onSetView={setView}
      />

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex items-center justify-between gap-4 border-b px-4 py-2">
          <div className="flex min-w-0 items-center gap-2">
            <span className="truncate text-sm font-semibold">{username}</span>
            {roles.length
              ? roles.map(r => <Badge key={r} variant="secondary">{r}</Badge>)
              : <Badge variant="outline">no roles</Badge>}
          </div>
          <Button variant="ghost" size="sm" onClick={handleLogout}>
            <LogOutIcon />
            Log out
          </Button>
        </header>

        {deleteError && (
          <Alert variant="destructive" className="rounded-none border-x-0 border-t-0">
            <TriangleAlertIcon />
            <AlertDescription className="flex items-center justify-between gap-2">
              {deleteError}
              <Button variant="ghost" size="icon" aria-label="Dismiss" onClick={() => setDeleteError(null)}>
                <XIcon />
              </Button>
            </AlertDescription>
          </Alert>
        )}

        {view === 'admin' && isAdmin
          ? <AdminPanel accessToken={accessToken} currentUsername={username} onAgentsChanged={refreshAgents} />
          : (
            <ChatPage
              items={chat.items}
              busy={chat.busy}
              iterationLimitReached={chat.iterationLimitReached}
              isLoadingHistory={chat.isLoadingHistory}
              send={chat.send}
              confirm={chat.confirm}
              cancel={chat.cancel}
            />
          )}
      </div>
    </div>
  )
}
