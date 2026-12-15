import React, { useState } from 'react'
import type { ApprovalMessage } from '../types'

export interface ApprovalCardProps {
  item: ApprovalMessage
  onConfirm: (requestId: string, approved: boolean, args?: Record<string, unknown>) => void
  /** Pass the hook's `withdraw` to show a Withdraw button on a request waiting for its approver. */
  onWithdraw?: (requestId: string) => void
  /** Override display labels for specific tool names, e.g. `{ update_employee: 'Update employee' }`. */
  toolLabels?: Record<string, string>
  /** Override display labels for specific argument keys, e.g. `{ monthly_rate: 'Monthly rate' }`. */
  fieldLabels?: Record<string, string>
  /** Custom value formatter. Return a string for the given key/value pair. */
  formatValue?: (key: string, value: unknown) => string
}

function resolveFieldLabel(key: string, fieldLabels?: Record<string, string>): string {
  return fieldLabels?.[key] ?? key.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase())
}

function resolveFieldValue(key: string, val: unknown, formatValue?: (k: string, v: unknown) => string): string {
  if (formatValue) return formatValue(key, val)
  if (val === null || val === undefined || val === '') return '—'
  if (typeof val === 'boolean') return val ? 'Yes' : 'No'
  return String(val)
}

export function ApprovalCard({ item, onConfirm, onWithdraw, toolLabels, fieldLabels, formatValue }: ApprovalCardProps) {
  const [editMode, setEditMode] = useState(false)
  const [editedArgs, setEditedArgs] = useState<Record<string, string>>({})

  const isHigh     = item.risk === 'high'
  const riskColor  = isHigh ? 'var(--error, #e53e3e)' : '#e07b39'
  const riskLabel  = isHigh ? 'High risk' : 'Needs approval'
  const toolLabel  = toolLabels?.[item.tool] ?? item.tool.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase())

  const visibleArgs = Object.entries(item.args).filter(([, v]) => v !== null && v !== undefined && v !== '')

  function startEdit() {
    const initial: Record<string, string> = {}
    for (const [k, v] of visibleArgs) initial[k] = String(v)
    setEditedArgs(initial)
    setEditMode(true)
  }

  function approveWithEdits() {
    const converted: Record<string, unknown> = { ...item.args }
    for (const [k, v] of Object.entries(editedArgs)) {
      const orig = item.args[k]
      if (typeof orig === 'number') {
        const n = Number(v)
        converted[k] = isNaN(n) ? v : n
      } else if (typeof orig === 'boolean') {
        converted[k] = v === 'true'
      } else {
        converted[k] = v
      }
    }
    onConfirm(item.request_id, true, converted)
  }

  return (
    <div style={{
      border: `1px solid ${riskColor}`,
      borderRadius: 8,
      padding: '12px 14px',
      background: 'var(--surface2, #f8f8f8)',
      // Paired with the background: an app that sets neither still gets dark text on light.
      color: 'var(--text, #1a1a1a)',
      maxWidth: '80%',
      fontSize: 13,
    }}>
      {/* Header */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 10 }}>
        <span style={{
          background: riskColor, color: '#fff',
          borderRadius: 4, padding: '2px 8px', fontSize: 11, fontWeight: 600,
        }}>
          {riskLabel}
        </span>
        <span style={{ fontWeight: 600 }}>{toolLabel}</span>
      </div>

      {/* Argument rows */}
      {visibleArgs.length > 0 && (
        <div style={{ marginBottom: 12, display: 'flex', flexDirection: 'column', gap: 6 }}>
          {visibleArgs.map(([key, val]) => (
            <div key={key} style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
              <span style={{ color: 'var(--text-muted, #888)', minWidth: 130, fontSize: 12, flexShrink: 0 }}>
                {resolveFieldLabel(key, fieldLabels)}
              </span>
              {editMode ? (
                <input
                  type={typeof val === 'number' ? 'number' : 'text'}
                  value={editedArgs[key] ?? String(val)}
                  onChange={e => setEditedArgs(prev => ({ ...prev, [key]: e.target.value }))}
                  style={{
                    padding: '2px 6px', fontSize: 13, width: 200,
                    border: '1px solid var(--border, #ddd)', borderRadius: 4,
                    background: 'var(--surface, #fff)', color: 'inherit',
                  }}
                />
              ) : (
                <span style={{ fontWeight: 500 }}>{resolveFieldValue(key, val, formatValue)}</span>
              )}
            </div>
          ))}
        </div>
      )}

      {/* Actions */}
      {item.state === 'pending' && !editMode && (
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <Btn color="#4caf50" onClick={() => onConfirm(item.request_id, true)}>Approve</Btn>
          <Btn color="#e53e3e" onClick={() => onConfirm(item.request_id, false)}>Reject</Btn>
          {visibleArgs.length > 0 && (
            <Btn color="#888" onClick={startEdit}>Edit</Btn>
          )}
        </div>
      )}
      {item.state === 'pending' && editMode && (
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <Btn color="#4caf50" onClick={approveWithEdits}>Approve with changes</Btn>
          <Btn color="#888" onClick={() => setEditMode(false)}>Cancel</Btn>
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
        <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
          <span style={{ color: 'var(--text-muted, #888)', fontSize: 12 }}>
            Waiting for {item.approver_role || 'external'} approval…
            {item.expires_at ? ` Expires ${formatWhen(item.expires_at)}.` : ''}
            {' '}The approver will see this conversation.
          </span>
          {onWithdraw && (
            <Btn color="#888" onClick={() => onWithdraw(item.request_id)}>Withdraw</Btn>
          )}
        </div>
      )}
      {item.state === 'withdrawn' && (
        <div style={{ color: 'var(--text-muted, #888)', fontWeight: 600, fontSize: 12 }}>
          Withdrawn — the action did not run
        </div>
      )}
      {item.state === 'expired' && (
        <div style={{ color: 'var(--text-muted, #888)', fontWeight: 600, fontSize: 12 }}>
          Expired before anyone decided — the action did not run
        </div>
      )}
    </div>
  )
}

function formatWhen(iso: string): string {
  const d = new Date(iso)
  return isNaN(d.getTime()) ? iso : d.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
}

function Btn({ color, onClick, children }: { color: string; onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      onClick={onClick}
      style={{
        padding: '4px 14px', fontSize: 12, background: color,
        color: '#fff', border: 'none', borderRadius: 6, cursor: 'pointer',
      }}
    >
      {children}
    </button>
  )
}
