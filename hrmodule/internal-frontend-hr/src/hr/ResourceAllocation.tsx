import { useState, useEffect, useMemo, useCallback, useRef } from 'react'
import { fetchResourceAllocation } from './hrApi'
import type { ResourceAllocationData } from './hrApi'
import { usePersistedState, usePersistedSet } from './usePersistedState'
import { useClickOutside } from './useClickOutside'

const COLORS = [
  '#F5821F', '#2196F3', '#4CAF50', '#FF5722', '#9C27B0',
  '#00BCD4', '#FF9800', '#E91E63', '#607D8B', '#8BC34A',
  '#3F51B5', '#CDDC39', '#795548', '#009688', '#FF6F00',
  '#5C6BC0', '#EF5350', '#26A69A', '#AB47BC', '#FFA726',
  '#78909C', '#66BB6A', '#EC407A', '#29B6F6', '#D4E157',
  '#8D6E63',
]

// YYYY-W## → YY-Wxx
const shortWeek = (w: string) => {
  const [y, ww] = w.split('-W')
  return `${y.slice(2)}-W${ww.padStart(2, '0')}`
}

export default function ResourceAllocation() {
  const [data, setData] = useState<ResourceAllocationData | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [hoverWeek, setHoverWeek] = useState<number | null>(null)
  const svgRef = useRef<SVGSVGElement>(null)
  const [sortCol, setSortCol] = usePersistedState<string | null>('ra-sortCol', null)
  const [sortDir, setSortDir] = usePersistedState<'asc' | 'desc'>('ra-sortDir', 'desc')
  const [filterFrom, setFilterFrom] = usePersistedState('ra-filterFrom', '')
  const [filterTo, setFilterTo] = usePersistedState('ra-filterTo', '')
  const [hiddenProjects, setHiddenProjects] = usePersistedSet('ra-hiddenProjects')
  const [projectFilterOpen, setProjectFilterOpen] = useState(false)
  const [hiddenEmployees, setHiddenEmployees] = usePersistedSet('ra-hiddenEmployees')
  const [employeeFilterOpen, setEmployeeFilterOpen] = useState(false)
  const projectRef = useClickOutside<HTMLDivElement>(useCallback(() => setProjectFilterOpen(false), []), projectFilterOpen)
  const employeeRef = useClickOutside<HTMLDivElement>(useCallback(() => setEmployeeFilterOpen(false), []), employeeFilterOpen)

  // People list is set once on initial load, not overwritten by filtered fetches
  const [allPeople, setAllPeople] = useState<{ employee_id: string; name: string }[]>([])

  useEffect(() => {
    fetchResourceAllocation()
      .then(d => {
        setData(d)
        if (d.people) setAllPeople(d.people)
      })
      .catch(e => setError(e.message))
      .finally(() => setLoading(false))
  }, [])

  // Re-fetch when employee filter changes
  const initialLoad = useRef(true)
  useEffect(() => {
    if (initialLoad.current) { initialLoad.current = false; return }
    setLoading(true)
    const visibleIds = allPeople.filter(p => !hiddenEmployees.has(p.employee_id)).map(p => p.employee_id)
    const ids = hiddenEmployees.size > 0 ? visibleIds : undefined
    fetchResourceAllocation(ids)
      .then(setData)
      .catch(e => setError(e.message))
      .finally(() => setLoading(false))
  }, [hiddenEmployees, allPeople])

  const weekOptions = useMemo(() => data ? data.weeks.map(shortWeek) : [], [data])
  const allProjects = useMemo(() => data ? [...data.series.map(s => s.project)].sort() : [], [data])

  const filtered = useMemo(() => {
    if (!data) return null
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
    const visibleSeries = data.series
      .filter(s => !hiddenProjects.has(s.project))
      .map(s => ({ ...s, values: s.values.slice(fromIdx, toIdx + 1) }))
    return {
      weeks: data.weeks.slice(fromIdx, toIdx + 1),
      series: visibleSeries,
    }
  }, [data, filterFrom, filterTo, weekOptions, hiddenProjects])

  // Pivot table: projects × weeks
  const pivot = useMemo(() => {
    if (!filtered || filtered.weeks.length === 0 || filtered.series.length === 0) return null

    const weeks = filtered.weeks.map(shortWeek)

    const rows = filtered.series.map(s => {
      const weekHours: Record<string, number> = {}
      for (let i = 0; i < filtered.weeks.length; i++) {
        const wk = weeks[i]
        weekHours[wk] = (weekHours[wk] || 0) + s.values[i]
      }
      const total = weeks.reduce((sum, wk) => sum + (weekHours[wk] || 0), 0)
      return { project: s.project, weekHours, total }
    }).filter(r => r.total > 0)

    const colTotals: Record<string, number> = {}
    for (const wk of weeks) {
      colTotals[wk] = rows.reduce((sum, r) => sum + (r.weekHours[wk] || 0), 0)
    }
    const grandTotal = rows.reduce((sum, r) => sum + r.total, 0)

    return { weeks, rows, colTotals, grandTotal }
  }, [filtered])

  const chart = useMemo(() => {
    if (!filtered || filtered.weeks.length === 0 || filtered.series.length === 0) return null

    const n = filtered.weeks.length
    const layers = filtered.series.length

    const totals = filtered.weeks.map((_, i) =>
      filtered.series.reduce((sum, s) => sum + s.values[i], 0)
    )
    const maxTotal = Math.max(...totals, 1)

    // Stream layout: symmetric around center
    const layerPaths: { project: string; color: string; points: { x: number; y0: number; y1: number }[] }[] = []

    for (let li = 0; li < layers; li++) {
      const pts: { x: number; y0: number; y1: number }[] = []
      for (let wi = 0; wi < n; wi++) {
        const baseline = -totals[wi] / 2
        let cumBelow = 0
        for (let k = 0; k < li; k++) {
          cumBelow += filtered.series[k].values[wi]
        }
        const y0 = baseline + cumBelow
        const y1 = y0 + filtered.series[li].values[wi]
        pts.push({ x: wi, y0, y1 })
      }
      layerPaths.push({
        project: filtered.series[li].project,
        color: COLORS[li % COLORS.length],
        points: pts,
      })
    }

    const W = 1600
    const H = 476
    const padL = 50
    const padR = 20
    const padT = 20
    const padB = 50
    const plotW = W - padL - padR
    const plotH = H - padT - padB

    const yExtent = maxTotal / 2
    const toSvgX = (wi: number) => padL + (wi / Math.max(n - 1, 1)) * plotW
    const toSvgY = (v: number) => padT + plotH / 2 - (v / yExtent) * (plotH / 2)

    // Smooth path using quadratic bezier
    const smoothLine = (pts: { sx: number; sy: number }[]) => {
      if (pts.length < 2) return `L${pts[0].sx},${pts[0].sy}`
      let d = `L${pts[0].sx},${pts[0].sy}`
      for (let i = 0; i < pts.length - 1; i++) {
        const cx = (pts[i].sx + pts[i + 1].sx) / 2
        d += ` Q${pts[i].sx},${pts[i].sy} ${cx},${(pts[i].sy + pts[i + 1].sy) / 2}`
      }
      d += ` Q${pts[pts.length - 1].sx},${pts[pts.length - 1].sy} ${pts[pts.length - 1].sx},${pts[pts.length - 1].sy}`
      return d
    }

    const svgLayers = layerPaths.map(layer => {
      const topPts = layer.points.map(p => ({ sx: toSvgX(p.x), sy: toSvgY(p.y1) }))
      const botPts = [...layer.points].reverse().map(p => ({ sx: toSvgX(p.x), sy: toSvgY(p.y0) }))
      const d = `M${topPts[0].sx},${topPts[0].sy} ${smoothLine(topPts)} ${smoothLine(botPts)} Z`
      return { ...layer, d }
    })

    // Y-axis ticks
    const yStep = Math.ceil(yExtent / 4 / 10) * 10 || 10
    const yTicks: number[] = []
    for (let v = -Math.ceil(yExtent / yStep) * yStep; v <= yExtent; v += yStep) {
      yTicks.push(v)
    }

    // X-axis labels — show every Nth week to avoid overlap
    const labelEvery = Math.max(1, Math.ceil(n / 20))

    return { svgLayers, W, H, padL, padR, padT, padB, toSvgX, toSvgY, yTicks, n, weeks: filtered.weeks, labelEvery }
  }, [filtered])

  const onMouseMove = useCallback((e: React.MouseEvent<SVGSVGElement>) => {
    if (!chart || !svgRef.current) return
    const rect = svgRef.current.getBoundingClientRect()
    const svgX = ((e.clientX - rect.left) / rect.width) * chart.W
    if (svgX < chart.padL || svgX > chart.W - chart.padR) { setHoverWeek(null); return }
    const ratio = (svgX - chart.padL) / (chart.W - chart.padL - chart.padR)
    const wi = Math.round(ratio * (chart.n - 1))
    setHoverWeek(Math.max(0, Math.min(wi, chart.n - 1)))
  }, [chart])

  const sortedPivotRows = useMemo(() => {
    if (!pivot) return []
    const rows = [...pivot.rows]
    if (!sortCol) return rows
    if (sortCol === '_project') {
      rows.sort((a, b) => sortDir === 'asc' ? a.project.localeCompare(b.project) : b.project.localeCompare(a.project))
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
    if (sortCol === col) {
      setSortDir(d => d === 'asc' ? 'desc' : 'asc')
    } else {
      setSortCol(col)
      setSortDir('desc')
    }
  }

  if (loading && !data) return <div className="hr-page"><p className="hr-hint">Loading...</p></div>
  if (error && !data) return <div className="hr-page"><p className="hr-errors"><span>{error}</span></p></div>
  if (!data && !allPeople.length) return <div className="hr-page"><p className="hr-empty">No project data. Run Projects sync first.</p></div>

  return (
    <div className="hr-page">
      <div className="hr-page-header" style={{ justifyContent: 'flex-start', gap: '24px' }}>
        <h2>Project Allocation</h2>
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
                      setHiddenProjects(prev => {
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
          <div ref={employeeRef} style={{ position: 'relative' }}>
            <button className="hr-btn hr-btn-secondary" onClick={() => setEmployeeFilterOpen(o => !o)} style={{ fontSize: '13px' }}>
              Employees ({allPeople.length - hiddenEmployees.size}/{allPeople.length})
            </button>
            {employeeFilterOpen && (
              <div className="hr-dropdown-panel">
                <div style={{ display: 'flex', gap: '8px', marginBottom: '8px' }}>
                  <button className="hr-btn hr-btn-secondary" style={{ fontSize: '11px', padding: '2px 8px' }} onClick={() => setHiddenEmployees(new Set())}>All</button>
                  <button className="hr-btn hr-btn-secondary" style={{ fontSize: '11px', padding: '2px 8px' }} onClick={() => setHiddenEmployees(new Set(allPeople.map(p => p.employee_id)))}>None</button>
                </div>
                {allPeople.map(p => (
                  <label key={p.employee_id} style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '12px', cursor: 'pointer', padding: '2px 0' }}>
                    <input type="checkbox" checked={!hiddenEmployees.has(p.employee_id)} onChange={() => {
                      setHiddenEmployees(prev => { const next = new Set(prev); next.has(p.employee_id) ? next.delete(p.employee_id) : next.add(p.employee_id); return next })
                    }} />
                    {p.name}
                  </label>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>

      {chart && <><div className="hr-stream-wrap">
        <svg
          ref={svgRef}
          viewBox={`0 0 ${chart.W} ${chart.H}`}
          className="hr-stream-chart"
          onMouseMove={onMouseMove}
          onMouseLeave={() => setHoverWeek(null)}
        >
          {/* Y grid */}
          {chart.yTicks.map(v => (
            <g key={v}>
              <line
                x1={chart.padL} x2={chart.W - chart.padR}
                y1={chart.toSvgY(v)} y2={chart.toSvgY(v)}
                stroke="var(--border)" strokeWidth="0.5" strokeDasharray={v === 0 ? '' : '3,3'}
              />
              <text x={chart.padL - 6} y={chart.toSvgY(v) + 4} textAnchor="end" fontSize="10" fill="var(--text-muted)">
                {Math.abs(v)}
              </text>
            </g>
          ))}

          {/* X grid (vertical lines per week) */}
          {chart.weeks.map((_, i) => (
            <line
              key={i}
              x1={chart.toSvgX(i)} x2={chart.toSvgX(i)}
              y1={chart.padT} y2={chart.H - chart.padB}
              stroke="var(--border)" strokeWidth="0.3" strokeDasharray="4,4"
            />
          ))}

          {/* Layers */}
          {chart.svgLayers.map((layer, i) => (
            <path
              key={i}
              d={layer.d}
              fill={layer.color}
              fillOpacity="0.85"
              stroke="#fff"
              strokeWidth="0.5"
            />
          ))}

          {/* X labels */}
          {chart.weeks.map((w, i) => {
            if (i % chart.labelEvery !== 0) return null
            return (
              <text
                key={w}
                x={chart.toSvgX(i)}
                y={chart.H - chart.padB + 16}
                textAnchor="end"
                fontSize="9"
                fill="var(--text-muted)"
                transform={`rotate(-45, ${chart.toSvgX(i)}, ${chart.H - chart.padB + 16})`}
              >
                {shortWeek(w)}
              </text>
            )
          })}

          {/* Axes */}
          <line x1={chart.padL} x2={chart.padL} y1={chart.padT} y2={chart.H - chart.padB} stroke="var(--border)" strokeWidth="1" />

          {/* Hover tooltip */}
          {hoverWeek !== null && (() => {
            const hx = chart.toSvgX(hoverWeek)
            const nonZero = chart.svgLayers
              .map((layer, i) => ({ layer, val: filtered!.series[i].values[hoverWeek] }))
              .filter(e => e.val > 0)
            const tipX = hx + (hx > chart.W / 2 ? -170 : 10)
            return (
              <g>
                <line x1={hx} x2={hx} y1={chart.padT} y2={chart.H - chart.padB} stroke="var(--text)" strokeWidth="1" strokeDasharray="4,3" opacity="0.6" />
                <rect x={tipX} y={chart.padT + 4} width="160" height={20 + nonZero.length * 16} rx="4" fill="var(--surface2)" stroke="var(--border)" strokeWidth="1" opacity="0.95" />
                <text x={tipX + 8} y={chart.padT + 18} fontSize="11" fontWeight="bold" fill="var(--text)">{shortWeek(chart.weeks[hoverWeek])}</text>
                {nonZero.map((e, i) => (
                  <g key={i}>
                    <rect x={tipX + 8} y={chart.padT + 26 + i * 16} width="8" height="8" fill={e.layer.color} rx="1" />
                    <text x={tipX + 20} y={chart.padT + 34 + i * 16} fontSize="10" fill="var(--text)">{e.layer.project}</text>
                    <text x={tipX + 152} y={chart.padT + 34 + i * 16} fontSize="10" fill="var(--text)" textAnchor="end">{e.val.toFixed(1)}h</text>
                  </g>
                ))}
              </g>
            )
          })()}
        </svg>
      </div>

      {/* Legend */}
      <div className="hr-pie-legend" style={{ marginTop: '16px' }}>
        {chart.svgLayers.map((layer, i) => (
          <div key={i} className="hr-pie-legend-item">
            <span className="hr-pie-swatch" style={{ background: layer.color }} />
            <span>{layer.project}</span>
          </div>
        ))}
      </div>
      </>}

      {/* Pivot table: projects × weeks */}
      {pivot && (
        <div className="hr-table-wrap" style={{ marginTop: '24px' }}>
          <table className="hr-table">
            <thead>
              <tr>
                <th className="hr-sortable-th hr-sticky-col" onClick={() => toggleSort('_project')}>
                  Project {sortCol === '_project' ? (sortDir === 'asc' ? '▲' : '▼') : '⇅'}
                </th>
                {pivot.weeks.map(wk => (
                  <th key={wk} className="hr-sortable-th" onClick={() => toggleSort(wk)}>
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
                <tr key={row.project}>
                  <td className="hr-sticky-col">{row.project}</td>
                  {pivot.weeks.map(wk => (
                    <td key={wk} style={{ textAlign: 'right' }}>
                      {row.weekHours[wk] ? row.weekHours[wk].toFixed(1) : '0'}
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
                  <td key={wk} style={{ textAlign: 'right' }}>{pivot.colTotals[wk].toFixed(1)}</td>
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
