import React from 'react'
import type { ToolCallMessage } from '../types'

const SPIN_CSS = `@keyframes orchestrator-spin { from { transform: rotate(0deg) } to { transform: rotate(360deg) } }`

export interface ToolCallBadgeProps {
  item: ToolCallMessage
  /** Max characters to show from the result. Default: 60. */
  resultPreviewLength?: number
}

export function ToolCallBadge({ item, resultPreviewLength = 60 }: ToolCallBadgeProps) {
  return (
    <>
      <style>{SPIN_CSS}</style>
      <div style={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: 6,
        padding: '4px 10px',
        borderRadius: 6,
        background: 'var(--surface, #f5f5f5)',
        border: '1px solid var(--border, #ddd)',
        fontSize: 12,
        color: 'var(--text-muted, #666)',
        maxWidth: '80%',
      }}>
        {!item.done ? (
          <span style={{ animation: 'orchestrator-spin 1s linear infinite', display: 'inline-block' }}>⟳</span>
        ) : (
          <span>✓</span>
        )}
        <code style={{ fontSize: 11 }}>{item.tool}</code>
        {item.done && item.result && (
          <span style={{
            color: 'var(--text-muted, #888)',
            overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
            maxWidth: 200,
          }}>
            → {item.result.slice(0, resultPreviewLength)}
            {item.result.length > resultPreviewLength ? '…' : ''}
          </span>
        )}
      </div>
    </>
  )
}
