import { useState, useCallback, useEffect } from 'react'
import type {
  OrchestratorSessionSummary,
  UseOrchestratorSessionsOptions,
  UseOrchestratorSessionsReturn,
} from '../types'

export function useOrchestratorSessions({
  orchestratorUrl,
  apiKey,
}: UseOrchestratorSessionsOptions): UseOrchestratorSessionsReturn {
  const [sessions, setSessions] = useState<OrchestratorSessionSummary[]>([])
  const [loading, setLoading] = useState(false)

  const h = () => ({ Authorization: `Bearer ${apiKey}`, 'Content-Type': 'application/json' })

  const refresh = useCallback(async () => {
    setLoading(true)
    try {
      const resp = await fetch(`${orchestratorUrl}/sessions`, { headers: h() })
      if (resp.ok) setSessions(await resp.json())
    } finally {
      setLoading(false)
    }
  }, [orchestratorUrl, apiKey])

  // Resolves to null when deleted, otherwise to a message for the user: the
  // orchestrator refuses while the session runs or has a pending approval.
  const deleteSession = useCallback(async (sessionId: string): Promise<string | null> => {
    let resp: Response
    try {
      resp = await fetch(`${orchestratorUrl}/sessions/${sessionId}`, { method: 'DELETE', headers: h() })
    } catch (err) {
      return `Could not delete the session: ${(err as Error).message}`
    }
    if (!resp.ok) {
      const body = await resp.json().catch(() => null) as { detail?: string } | null
      return body?.detail ?? `Could not delete the session (${resp.status}).`
    }
    setSessions(prev => prev.filter(s => s.session_id !== sessionId))
    return null
  }, [orchestratorUrl, apiKey])

  useEffect(() => { refresh() }, [refresh])

  return { sessions, loading, refresh, deleteSession }
}
