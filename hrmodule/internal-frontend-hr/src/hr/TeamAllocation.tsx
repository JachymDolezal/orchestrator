import { useState, useEffect, useMemo, useCallback } from 'react'
import { fetchTeamAllocation } from './hrApi'
import type { TeamAllocationData } from './hrApi'
import { usePersistedState, usePersistedSet } from './usePersistedState'
import { useClickOutside } from './useClickOutside'

type SortCol = string | null

const COLORS = [
  '#F5821F', '#2196F3', '#4CAF50', '#FF5722', '#9C27B0',
  '#00BCD4', '#FF9800', '#E91E63', '#607D8B', '#8BC34A',
  '#3F51B5', '#CDDC39', '#795548',
]

// YYYY-W## → YY-Wxx
const shortWeek = (w: string) => {
  const [y, ww] = w.split('-W')
  return `${y.slice(2)}-W${ww.padStart(2, '0')}`
}

export default function TeamAllocation() {
  const [data, setData] = useState<TeamAllocationData | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [filterFrom, setFilterFrom] = usePersistedState('ta-filterFrom', '')
  const [filterTo, setFilterTo] = usePersistedState('ta-filterTo', '')
  const [hiddenPeople, setHiddenPeople] = usePersistedSet('ta-hiddenPeople')
  const [peopleFilterOpen, setPeopleFilterOpen] = useState(false)
  const [hiddenProjects, setHiddenProjects] = usePersistedSet('ta-hiddenProjects')
  const [projectFilterOpen, setProjectFilterOpen] = useState(false)
  const peopleRef = useClickOutside<HTMLDivElement>(useCallback(() => setPeopleFilterOpen(false), []), peopleFilterOpen)
  const projectRef = useClickOutside<HTMLDivElement>(useCallback(() => setProjectFilterOpen(false), []), projectFilterOpen)
  const [hoverBubble, setHoverBubble] = useState<number | null>(null)
  const [sortCol, setSortCol] = usePersistedState<SortCol>('ta-sortCol', null)
  const [sortDir, setSortDir] = usePersistedState<'asc' | 'desc'>('ta-sortDir', 'desc')

  useEffect(() => {
    fetchTeamAllocation()
      .then(setData)
      .catch(e => setError(e.message))
      .finally(() => setLoading(false))
  }, [])

  const weekOptions = useMemo(() => data ? data.weeks.map(shortWeek) : [], [data])
  const allPeople = useMemo(() => data ? data.people : [], [data])
  const allProjects = useMemo(() => data ? [...data.projects].sort() : [], [data])

  const filtered = useMemo(() => {
    if (!data || data.weeks.length === 0) return null

    let fromIdx = 0
    let toIdx = data.weeks.length - 1
    if (filterFrom) {
      const idx = weekOptions.indexOf(filterFrom)
      if (idx >= 0) fromIdx = idx
    }
    if (filterTo) {
      const idx = weekOptions.indexOf(filterTo)
      if (idx >= 0) toIdx = idx
    }
    if (fromIdx > toIdx) [fromIdx, toIdx] = [toIdx, fromIdx]

    const weeks = data.weeks.slice(fromIdx, toIdx + 1)
    const weekSet = new Set(weeks)
    const people = data.people.filter(p => !hiddenPeople.has(p))
    const personSet = new Set(people)
    const bubbles = data.bubbles.filter(b => weekSet.has(b.week) && personSet.has(b.person) && !hiddenProjects.has(b.project))
    const visibleProjects = data.projects.filter(p => !hiddenProjects.has(p))

    return { weeks, people, projects: visibleProjects, bubbles }
  }, [data, filterFrom, filterTo, hiddenPeople, hiddenProjects, weekOptions])

  const chart = useMemo(() => {
    if (!filtered || filtered.weeks.length === 0 || filtered.people.length === 0) return null

    const weeks = filtered.weeks
    const people = filtered.people
    const nw = weeks.length
    const np = people.length

    // Project → color
    const projColor = new Map<string, string>()
    filtered.projects.forEach((p, i) => projColor.set(p, COLORS[i % COLORS.length]))

    // Find max hours for scaling
    const maxHours = Math.max(...filtered.bubbles.map(b => b.hours), 1)

    // SVG dimensions
    const padL = 160
    const padR = 20
    const padT = 20
    const padB = 60
    const cellW = Math.max(28, Math.min(50, (1600 - padL - padR) / nw))
    const cellH = Math.max(28, Math.min(40, 600 / np))
    const W = padL + nw * cellW + padR
    const H = padT + np * cellH + padB
    const maxR = Math.min(cellW, cellH) / 2 - 1

    // Week/person index maps
    const weekIdx = new Map(weeks.map((w, i) => [w, i]))
    const personIdx = new Map(people.map((p, i) => [p, i]))

    // Group bubbles per (person, week), keep each project separate
    const cellGroups = new Map<string, { project: string; hours: number }[]>()
    for (const b of filtered.bubbles) {
      const key = `${b.person}::${b.week}`
      if (!cellGroups.has(key)) cellGroups.set(key, [])
      const group = cellGroups.get(key)!
      const existing = group.find(g => g.project === b.project)
      if (existing) {
        existing.hours += b.hours
      } else {
        group.push({ project: b.project, hours: b.hours })
      }
    }

    const bubblesSvg: { cx: number; cy: number; r: number; color: string; hours: number; person: string; week: string; project: string }[] = []
    for (const [key, group] of cellGroups) {
      const [person, week] = key.split('::')
      const wi = weekIdx.get(week)!
      const pi = personIdx.get(person)!
      const centerX = padL + wi * cellW + cellW / 2
      const centerY = padT + pi * cellH + cellH / 2

      const sorted = [...group].sort((a, b) => b.hours - a.hours)
      const count = sorted.length

      for (let i = 0; i < count; i++) {
        const r = Math.max(Math.sqrt(sorted[i].hours / maxHours) * maxR, 2)
        let offsetX = 0
        if (count > 1) {
          const spread = Math.min(cellW * 0.6, count * r * 1.2)
          offsetX = -spread / 2 + (i / (count - 1)) * spread
        }
        bubblesSvg.push({
          cx: centerX + offsetX, cy: centerY, r,
          color: projColor.get(sorted[i].project) || '#999',
          hours: sorted[i].hours, person, week, project: sorted[i].project,
        })
      }
    }

    const labelEvery = Math.max(1, Math.ceil(nw / 30))

    return { W, H, padL, padR, padT, padB, cellW, cellH, weeks, people, bubbles: bubblesSvg, labelEvery, projColor, projects: filtered.projects }
  }, [filtered])

  const pivot = useMemo(() => {
    if (!filtered || filtered.weeks.length === 0) return null
    const weeks = filtered.weeks.map(shortWeek)
    const rows = filtered.people.map(person => {
      const weekHours: Record<string, number> = {}
      for (const b of filtered.bubbles) {
        if (b.person !== person) continue
        const wk = shortWeek(b.week)
        weekHours[wk] = (weekHours[wk] || 0) + b.hours
      }
      const total = weeks.reduce((sum, wk) => sum + (weekHours[wk] || 0), 0)
      return { person, weekHours, total }
    }).filter(r => r.total > 0)

    const colTotals: Record<string, number> = {}
    for (const wk of weeks) {
      colTotals[wk] = rows.reduce((sum, r) => sum + (r.weekHours[wk] || 0), 0)
    }
    const grandTotal = rows.reduce((sum, r) => sum + r.total, 0)
    return { weeks, rows, colTotals, grandTotal }
  }, [filtered])

  const sortedPivotRows = useMemo(() => {
    if (!pivot) return []
    const rows = [...pivot.rows]
    if (!sortCol) return rows
    if (sortCol === '_person') {
      rows.sort((a, b) => sortDir === 'asc' ? a.person.localeCompare(b.person) : b.person.localeCompare(a.person))
    } else if (sortCol === '_total') {
      rows.sort((a, b) => sortDir === 'asc' ? a.total - b.total : b.total - a.total)
    } else {
      rows.sort((a, b) => {
        const va = a.weekHours[sortCol] || 0
        const vb = b.weekHours[sortCol] || 0
        return sortDir === 'asc' ? va - vb : vb - va
      })
    }
    return rows
  }, [pivot, sortCol, sortDir])

  const toggleSort = (col: string) => {
    if (sortCol === col) setSortDir(d => d === 'asc' ? 'desc' : 'asc')
    else { setSortCol(col); setSortDir('desc') }
  }

  if (loading) return <div className="hr-page"><p className="hr-hint">Loading...</p></div>
  if (error) return <div className="hr-page"><p className="hr-errors"><span>{error}</span></p></div>
  if (!data || data.weeks.length === 0) return <div className="hr-page"><p className="hr-empty">No data. Run Projects sync first.</p></div>

  return (
    <div className="hr-page">
      <div className="hr-page-header" style={{ justifyContent: 'flex-start', gap: '24px' }}>
        <h2>Team Allocation</h2>
        <div style={{ display: 'flex', gap: '12px', alignItems: 'center' }}>
          <label style={{ fontSize: '13px', color: 'var(--text-muted)' }}>From</label>
          <select className="hr-input" value={filterFrom} onChange={e => setFilterFrom(e.target.value)} style={{ width: '120px' }}>
            <option value="">—</option>
            {weekOptions.map(w => <option key={w} value={w}>{w}</option>)}
          </select>
          <label style={{ fontSize: '13px', color: 'var(--text-muted)' }}>To</label>
          <select className="hr-input" value={filterTo} onChange={e => setFilterTo(e.target.value)} style={{ width: '120px' }}>
            <option value="">—</option>
            {weekOptions.map(w => <option key={w} value={w}>{w}</option>)}
          </select>
          <div ref={peopleRef} style={{ position: 'relative' }}>
            <button className="hr-btn hr-btn-secondary" onClick={() => setPeopleFilterOpen(o => !o)} style={{ fontSize: '13px' }}>
              Employees ({allPeople.length - hiddenPeople.size}/{allPeople.length})
            </button>
            {peopleFilterOpen && (
              <div className="hr-dropdown-panel">
                <div style={{ display: 'flex', gap: '8px', marginBottom: '8px' }}>
                  <button className="hr-btn hr-btn-secondary" style={{ fontSize: '11px', padding: '2px 8px' }} onClick={() => setHiddenPeople(new Set())}>All</button>
                  <button className="hr-btn hr-btn-secondary" style={{ fontSize: '11px', padding: '2px 8px' }} onClick={() => setHiddenPeople(new Set(allPeople))}>None</button>
                </div>
                {allPeople.map(p => (
                  <label key={p} style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '12px', cursor: 'pointer', padding: '2px 0' }}>
                    <input type="checkbox" checked={!hiddenPeople.has(p)} onChange={() => {
                      setHiddenPeople(prev => {
                        const next = new Set(prev)
                        next.has(p) ? next.delete(p) : next.add(p)
                        return next
                      })
                    }} />
                    {p}
                  </label>
                ))}
              </div>
            )}
          </div>
          <div ref={projectRef} style={{ position: 'relative' }}>
            <button className="hr-btn hr-btn-secondary" onClick={() => setProjectFilterOpen(o => !o)} style={{ fontSize: '13px' }}>
              Projects ({allProjects.length - hiddenProjects.size}/{allProjects.length})
            </button>
            {projectFilterOpen && (
              <div className="hr-dropdown-panel">
                <div style={{ display: 'flex', gap: '8px', marginBottom: '8px' }}>
                  <button className="hr-btn hr-btn-secondary" style={{ fontSize: '11px', padding: '2px 8px' }} onClick={() => setHiddenProjects(new Set())}>All</button>
                  <button className="hr-btn hr-btn-secondary" style={{ fontSize: '11px', padding: '2px 8px' }} onClick={() => setHiddenProjects(new Set(allProjects))}>None</button>
                </div>
                {allProjects.map(p => (
                  <label key={p} style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '12px', cursor: 'pointer', padding: '2px 0' }}>
                    <input type="checkbox" checked={!hiddenProjects.has(p)} onChange={() => {
                      setHiddenProjects(prev => { const next = new Set(prev); next.has(p) ? next.delete(p) : next.add(p); return next })
                    }} />
                    {p}
                  </label>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>

      {chart && <><div className="hr-stream-wrap">
        <svg viewBox={`0 0 ${chart.W} ${chart.H}`} className="hr-stream-chart">
          {/* Horizontal grid per person */}
          {chart.people.map((_, i) => (
            <line
              key={i}
              x1={chart.padL} x2={chart.W - chart.padR}
              y1={chart.padT + i * chart.cellH + chart.cellH / 2}
              y2={chart.padT + i * chart.cellH + chart.cellH / 2}
              stroke="var(--border)" strokeWidth="0.3"
            />
          ))}

          {/* Vertical grid per week */}
          {chart.weeks.map((_, i) => (
            <line
              key={i}
              x1={chart.padL + i * chart.cellW + chart.cellW / 2}
              x2={chart.padL + i * chart.cellW + chart.cellW / 2}
              y1={chart.padT} y2={chart.H - chart.padB}
              stroke="var(--border)" strokeWidth="0.3" strokeDasharray="4,4"
            />
          ))}

          {/* Bubbles */}
          {chart.bubbles.map((b, i) => (
            <circle
              key={i}
              cx={b.cx} cy={b.cy} r={b.r}
              fill={b.color} fillOpacity={hoverBubble === i ? 1 : 0.75}
              stroke={hoverBubble === i ? 'var(--text)' : b.color} strokeWidth={hoverBubble === i ? 1.5 : 0.5}
              style={{ cursor: 'pointer' }}
              onMouseEnter={() => setHoverBubble(i)}
              onMouseLeave={() => setHoverBubble(null)}
            />
          ))}

          {/* Hover tooltip */}
          {hoverBubble !== null && (() => {
            const b = chart.bubbles[hoverBubble]
            const tipW = 180
            const tipH = 48
            const tipX = b.cx + (b.cx > chart.W / 2 ? -tipW - 10 : 10)
            const tipY = Math.max(chart.padT, b.cy - tipH / 2)
            return (
              <g pointerEvents="none">
                <rect x={tipX} y={tipY} width={tipW} height={tipH} rx="4" fill="var(--surface2)" stroke="var(--border)" strokeWidth="1" opacity="0.95" />
                <text x={tipX + 8} y={tipY + 16} fontSize="11" fontWeight="bold" fill="var(--text)">{b.project}</text>
                <text x={tipX + tipW - 8} y={tipY + 16} fontSize="11" fontWeight="bold" fill="var(--text)" textAnchor="end">{b.hours.toFixed(1)} h</text>
                <text x={tipX + 8} y={tipY + 34} fontSize="10" fill="var(--text-muted)">{b.person} · {shortWeek(b.week)}</text>
              </g>
            )
          })()}

          {/* Y labels (people) */}
          {chart.people.map((p, i) => (
            <text
              key={p}
              x={chart.padL - 6}
              y={chart.padT + i * chart.cellH + chart.cellH / 2 + 4}
              textAnchor="end"
              fontSize="11"
              fill="var(--text)"
            >
              {p}
            </text>
          ))}

          {/* X labels (weeks) */}
          {chart.weeks.map((w, i) => {
            if (i % chart.labelEvery !== 0) return null
            return (
              <text
                key={w}
                x={chart.padL + i * chart.cellW + chart.cellW / 2}
                y={chart.H - chart.padB + 16}
                textAnchor="end"
                fontSize="9"
                fill="var(--text-muted)"
                transform={`rotate(-45, ${chart.padL + i * chart.cellW + chart.cellW / 2}, ${chart.H - chart.padB + 16})`}
              >
                {shortWeek(w)}
              </text>
            )
          })}
        </svg>
      </div>

      {/* Legend */}
      <div className="hr-pie-legend" style={{ marginTop: '16px' }}>
        {chart.projects.map((p, i) => (
          <div key={i} className="hr-pie-legend-item">
            <span className="hr-pie-swatch" style={{ background: COLORS[i % COLORS.length], borderRadius: '50%' }} />
            <span>{p}</span>
          </div>
        ))}
      </div>
      </>}

      {/* Pivot table: people × weeks */}
      {pivot && (
        <div className="hr-table-wrap" style={{ marginTop: '24px' }}>
          <table className="hr-table">
            <thead>
              <tr>
                <th className="hr-sortable-th hr-sticky-col" onClick={() => toggleSort('_person')}>
                  Employee {sortCol === '_person' ? (sortDir === 'asc' ? '▲' : '▼') : '⇅'}
                </th>
                {pivot.weeks.map(wk => (
                  <th key={wk} className="hr-sortable-th" onClick={() => toggleSort(wk)} style={{ textAlign: 'right' }}>
                    {wk} {sortCol === wk ? (sortDir === 'asc' ? '▲' : '▼') : '⇅'}
                  </th>
                ))}
                <th className="hr-sortable-th" onClick={() => toggleSort('_total')} style={{ textAlign: 'right' }}>
                  Total {sortCol === '_total' ? (sortDir === 'asc' ? '▲' : '▼') : '⇅'}
                </th>
              </tr>
            </thead>
            <tbody>
              {sortedPivotRows.map(row => (
                <tr key={row.person}>
                  <td className="hr-sticky-col">{row.person}</td>
                  {pivot.weeks.map(wk => (
                    <td key={wk} style={{ textAlign: 'right' }}>
                      {row.weekHours[wk] ? row.weekHours[wk].toFixed(1) : ''}
                    </td>
                  ))}
                  <td style={{ textAlign: 'right', fontWeight: 700 }}>{row.total.toFixed(1)}</td>
                </tr>
              ))}
            </tbody>
            <tfoot>
              <tr style={{ fontWeight: 700 }}>
                <td className="hr-sticky-col">Total</td>
                {pivot.weeks.map(wk => (
                  <td key={wk} style={{ textAlign: 'right' }}>{pivot.colTotals[wk] ? pivot.colTotals[wk].toFixed(1) : ''}</td>
                ))}
                <td style={{ textAlign: 'right' }}>{pivot.grandTotal.toFixed(1)}</td>
              </tr>
            </tfoot>
          </table>
        </div>
      )}
    </div>
  )
}
