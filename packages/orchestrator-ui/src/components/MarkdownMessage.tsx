import React from 'react'
import { normalizeInternalPath } from '../utils/url'

// ── Inline formatter ──────────────────────────────────────────────────────────

interface InlineProps {
  text: string
  onNavigate?: (path: string) => void
}

function InlineFormatted({ text, onNavigate }: InlineProps) {
  const parts: React.ReactNode[] = []
  let remaining = text
  let key = 0

  while (remaining) {
    const boldMatch = remaining.match(/\*\*(.+?)\*\*/)
    const codeMatch = remaining.match(/`(.+?)`/)
    const linkMatch = remaining.match(/\[([^\]]+)\]\(([^)\s]+)\)/)

    const first = [boldMatch, codeMatch, linkMatch]
      .filter(Boolean)
      .sort((a, b) => (a!.index ?? 0) - (b!.index ?? 0))[0]

    if (!first) { parts.push(remaining); break }

    const idx = first.index ?? 0
    if (idx > 0) parts.push(remaining.slice(0, idx))

    if (first === boldMatch) {
      parts.push(<strong key={key++}>{first[1]}</strong>)
    } else if (first === codeMatch) {
      parts.push(
        <code key={key++} style={{ background: 'var(--surface, #f5f5f5)', color: 'var(--text, #1a1a1a)', padding: '1px 4px', borderRadius: 3, fontSize: 12 }}>
          {first[1]}
        </code>
      )
    } else if (first === linkMatch) {
      const href = normalizeInternalPath(linkMatch![2])
      if (href.startsWith('/') && onNavigate) {
        parts.push(
          <a
            key={key++}
            href={href}
            onClick={e => { e.preventDefault(); onNavigate(href) }}
            style={{ color: 'var(--primary, #3b82f6)', textDecoration: 'underline', cursor: 'pointer' }}
          >
            {linkMatch![1]}
          </a>
        )
      } else {
        parts.push(
          <a key={key++} href={href} style={{ color: 'var(--primary, #3b82f6)', textDecoration: 'underline' }}>
            {linkMatch![1]}
          </a>
        )
      }
    }

    remaining = remaining.slice(idx + first[0].length)
  }

  return <>{parts}</>
}

// ── Block renderer ────────────────────────────────────────────────────────────

export function renderMarkdown(text: string, onNavigate?: (path: string) => void): React.ReactNode {
  const lines = text.split('\n')
  const elements: React.ReactNode[] = []
  let i = 0

  while (i < lines.length) {
    const line = lines[i]

    // Table — detect header row followed by separator row
    if (line.includes('|') && i + 1 < lines.length && /^\|?[\s\-:|]+\|?$/.test(lines[i + 1])) {
      const headers = line.split('|').map(s => s.trim()).filter(Boolean)
      i += 2
      const rows: string[][] = []
      while (i < lines.length && lines[i].includes('|')) {
        rows.push(lines[i].split('|').map(s => s.trim()).filter(Boolean))
        i++
      }
      elements.push(
        <table key={`t${i}`} style={{ borderCollapse: 'collapse', margin: '8px 0', fontSize: 13, width: '100%' }}>
          <thead>
            <tr>
              {headers.map((h, j) => (
                <th key={j} style={{ border: '1px solid var(--border, #ddd)', padding: '4px 8px', textAlign: 'left', background: 'var(--surface, #f5f5f5)', color: 'var(--text, #1a1a1a)', fontWeight: 600 }}>
                  <InlineFormatted text={h} onNavigate={onNavigate} />
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, ri) => (
              <tr key={ri}>
                {row.map((cell, ci) => (
                  <td key={ci} style={{ border: '1px solid var(--border, #ddd)', padding: '4px 8px' }}>
                    <InlineFormatted text={cell} onNavigate={onNavigate} />
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      )
      continue
    }

    // Blank line
    if (!line.trim()) {
      elements.push(<div key={`s${i}`} style={{ height: 8 }} />)
      i++
      continue
    }

    // Heading
    const hm = line.match(/^(#{1,3})\s+(.+)$/)
    if (hm) {
      const size = hm[1].length === 1 ? 16 : hm[1].length === 2 ? 14 : 13
      elements.push(
        <div key={`h${i}`} style={{ fontWeight: 600, fontSize: size, margin: '6px 0' }}>
          <InlineFormatted text={hm[2]} onNavigate={onNavigate} />
        </div>
      )
      i++
      continue
    }

    // Unordered list item
    if (/^\s*[-*]\s/.test(line)) {
      elements.push(
        <div key={`l${i}`} style={{ paddingLeft: 16 }}>
          • <InlineFormatted text={line.replace(/^\s*[-*]\s/, '')} onNavigate={onNavigate} />
        </div>
      )
      i++
      continue
    }

    // Ordered list item
    const nm = line.match(/^\s*(\d+)\.\s(.+)$/)
    if (nm) {
      elements.push(
        <div key={`n${i}`} style={{ paddingLeft: 16 }}>
          {nm[1]}. <InlineFormatted text={nm[2]} onNavigate={onNavigate} />
        </div>
      )
      i++
      continue
    }

    // Paragraph
    elements.push(
      <div key={`p${i}`}>
        <InlineFormatted text={line} onNavigate={onNavigate} />
      </div>
    )
    i++
  }

  return <>{elements}</>
}

// ── Component ─────────────────────────────────────────────────────────────────

export interface MarkdownMessageProps {
  content: string
  /** Called when the user clicks an internal link. Receives a normalized path like `/hr/employee/…`. */
  onNavigate?: (path: string) => void
}

export function MarkdownMessage({ content, onNavigate }: MarkdownMessageProps) {
  return <>{renderMarkdown(content, onNavigate)}</>
}
