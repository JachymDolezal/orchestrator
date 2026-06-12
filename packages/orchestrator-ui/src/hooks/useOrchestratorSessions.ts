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

  const deleteSession = useCallback(async (sessionId: string) => {
    await fetch(`${orchestratorUrl}/sessions/${sessionId}`, { method: 'DELETE', headers: h() })
    setSessions(prev => prev.filter(s => s.session_id !== sessionId))
  }, [orchestratorUrl, apiKey])

  useEffect(() => { refresh() }, [refresh])

  return { sessions, loading, refresh, deleteSession }
}
