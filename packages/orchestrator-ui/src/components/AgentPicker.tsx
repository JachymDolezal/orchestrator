import React from 'react'
import type { AgentOption } from '../types'

export interface AgentPickerProps {
  /** The agents to offer, e.g. the orchestrator's `GET /agents` (which holds only
   * the agents the user may use) or a platform's own list of a page's agents. */
  agents: AgentOption[]
  /** The chosen agent's `agent_id`; `''` when none is chosen yet. */
  value: string
  onChange: (agentId: string) => void
  /** Label before the list. Default: 'Agent'. */
  label?: string
  disabled?: boolean
}

/**
 * Lets the user choose which agent to talk to. It only shows the agents it is
 * given and fetches nothing, so the app decides which agents a page offers.
 *
 * A conversation belongs to one agent, so give the chat `key={agentId}`: it
 * remounts on a switch and restores that agent's own conversation.
 *
 *   <AgentPicker agents={agents} value={agentId} onChange={setAgentId} />
 *   <Chat key={agentId} agentId={agentId} />
 */
export function AgentPicker({ agents, value, onChange, label = 'Agent', disabled }: AgentPickerProps) {
  const chosen = agents.find(a => a.agent_id === value)
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
      <label style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontSize: 13, color: 'var(--text-muted, #888)' }}>
        {label}
        <select
          value={value}
          disabled={disabled || agents.length === 0}
          onChange={e => onChange(e.target.value)}
          style={{
            padding: '4px 8px',
            borderRadius: 6,
            border: '1px solid var(--border, #ddd)',
            background: 'var(--surface, #fff)',
            color: 'var(--text, inherit)',
            fontSize: 13,
          }}
        >
          {!chosen && <option value="">{agents.length === 0 ? 'No agents available' : 'Choose an agent…'}</option>}
          {agents.map(a => (
            <option key={a.agent_id} value={a.agent_id} title={a.description}>
              {a.name}
            </option>
          ))}
        </select>
      </label>
      {chosen?.description && (
        <span style={{ fontSize: 12, color: 'var(--text-muted, #888)' }}>{chosen.description}</span>
      )}
    </div>
  )
}
