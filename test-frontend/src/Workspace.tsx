import { useEffect, useState, useRef } from 'react'
import { useAuth } from 'react-oidc-context'
import { useOrchestratorChat, useOrchestratorSessions } from '@bitswan/orchestrator-ui'
import { rolesFromToken } from './jwt'
import * as api from './api'
import type { Agent } from './api'
import Sidebar from './Sidebar'
import ChatPage from './ChatPage'
import AdminPanel from './AdminPanel'

const ORCHESTRATOR_URL = import.meta.env.VITE_ORCHESTRATOR_URL
const DEFAULT_AGENT_ID = import.meta.env.VITE_ORCHESTRATOR_AGENT_ID

export default function Workspace() {
  const auth = useAuth()
  const accessToken = auth.user?.access_token ?? ''
  const username = (auth.user?.profile.preferred_username as string) ?? (auth.user?.profile.sub ?? '')
  const roles = accessToken ? rolesFromToken(accessToken) : []
  const isAdmin = roles.includes('admin')

  const [view, setView] = useState<'chat' | 'admin'>('chat')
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

  function handleDeleteSession(id: string) {
    sessionsList.deleteSession(id)
    if (id === chat.sessionId) chat.clear()
  }

  async function handleLogout() {
    chat.clear()
    await auth.removeUser()
    await auth.signoutRedirect()
  }

  return (
    <div style={{ display: 'flex', height: '100vh' }}>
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

      <div style={{ flex: 1, display: 'flex', flexDirection: 'column', minWidth: 0 }}>
        <header style={{
          display: 'flex', alignItems: 'center', justifyContent: 'space-between',
          padding: '10px 16px', borderBottom: '1px solid #ddd',
        }}>
          <div>
            <strong>{username}</strong>
            <span style={{ color: '#888', marginLeft: 8, fontSize: 13 }}>
              {roles.length ? roles.join(', ') : 'no roles'}
            </span>
          </div>
          <button onClick={handleLogout}>Log out</button>
        </header>

        {view === 'admin' && isAdmin
          ? <AdminPanel accessToken={accessToken} currentUsername={username} onAgentsChanged={refreshAgents} />
          : (
            <ChatPage
              items={chat.items}
              busy={chat.busy}
              contextLimitReached={chat.contextLimitReached}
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
