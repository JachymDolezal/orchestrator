import { useState, useEffect, useMemo, useCallback, useRef } from 'react'
import { fetchProjectCosts } from './hrApi'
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

const shortWeek = (w: string) => {
  const [y, ww] = w.split('-W')
  return `${y.slice(2)}-W${ww.padStart(2, '0')}`
}

const fmtCZK = (v: number) => v ? v.toLocaleString('cs-CZ', { maximumFractionDigits: 0 }) : '0'

// ISO week string "YYYY-WXX" → "YYYY-MM"
const weekToMonth = (w: string): string => {
  const [y, ww] = w.split('-W')
  const year = parseInt(y)
  const week = parseInt(ww)
  // Thursday of ISO week determines the month
  const jan4 = new Date(year, 0, 4)
  const startOfWeek1 = new Date(jan4.getTime() - jan4.getDay() * 86400000 + 86400000) // Monday of week 1
  const thursday = new Date(startOfWeek1.getTime() + (week - 1) * 7 * 86400000 + 3 * 86400000)
  return `${thursday.getFullYear()}-${String(thursday.getMonth() + 1).padStart(2, '0')}`
}

export default function ProjectCost() {
  const [data, setData] = useState<ResourceAllocationData | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [hoverWeek, setHoverWeek] = useState<number | null>(null)
  const svgRef = useRef<SVGSVGElement>(null)
  const [sortCol, setSortCol] = usePersistedState<string | null>('pc-sortCol', null)
  const [sortDir, setSortDir] = usePersistedState<'asc' | 'desc'>('pc-sortDir', 'desc')
  const [filterFrom, setFilterFrom] = usePersistedState('pc-filterFrom', '')
  const [filterTo, setFilterTo] = usePersistedState('pc-filterTo', '')
  const [hiddenProjects, setHiddenProjects] = usePersistedSet('pc-hiddenProjects')
  const [projectFilterOpen, setProjectFilterOpen] = useState(false)
  const [pivotMode, setPivotMode] = usePersistedState<'weeks' | 'months'>('pc-pivotMode', 'weeks')
  const [hiddenEmployees, setHiddenEmployees] = usePersistedSet('pc-hiddenEmployees')
  const [employeeFilterOpen, setEmployeeFilterOpen] = useState(false)
  const projectRef = useClickOutside<HTMLDivElement>(useCallback(() => setProjectFilterOpen(false), []), projectFilterOpen)
  const employeeRef = useClickOutside<HTMLDivElement>(useCallback(() => setEmployeeFilterOpen(false), []), employeeFilterOpen)

  const [allPeople, setAllPeople] = useState<{ employee_id: string; name: string }[]>([])

  useEffect(() => {
    fetchProjectCosts()
      .then(d => {
        setData(d)
        if (d.people) setAllPeople(d.people)
      })
      .catch(e => setError(e.message))
      .finally(() => setLoading(false))
  }, [])

  const initialLoad = useRef(true)
  useEffect(() => {
    if (initialLoad.current) { initialLoad.current = false; return }
    setLoading(true)
    const visibleIds = allPeople.filter(p => !hiddenEmployees.has(p.employee_id)).map(p => p.employee_id)
    const ids = hiddenEmployees.size > 0 ? visibleIds : undefined
    fetchProjectCosts(ids)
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
    if (filterFrom) { const idx = weekOptions.indexOf(filterFrom); if (idx >= 0) fromIdx = idx }
    if (filterTo) { const idx = weekOptions.indexOf(filterTo); if (idx >= 0) toIdx = idx }
    if (fromIdx > toIdx) [fromIdx, toIdx] = [toIdx, fromIdx]
    return {
      weeks: data.weeks.slice(fromIdx, toIdx + 1),
      series: data.series.filter(s => !hiddenProjects.has(s.project)).map(s => ({ ...s, values: s.values.slice(fromIdx, toIdx + 1) })),
    }
  }, [data, filterFrom, filterTo, weekOptions, hiddenProjects])

  const pivot = useMemo(() => {
    if (!filtered || filtered.weeks.length === 0 || filtered.series.length === 0) return null

    // Determine columns: weeks or months
    let columns: string[]
    let weekToCol: (w: string) => string

    if (pivotMode === 'months') {
      weekToCol = weekToMonth
      const colSet = new Set<string>()
      for (const w of filtered.weeks) colSet.add(weekToMonth(w))
      columns = [...colSet].sort()
    } else {
      weekToCol = shortWeek
      columns = filtered.weeks.map(shortWeek)
    }

    const rows = filtered.series.map(s => {
      const colCost: Record<string, number> = {}
      for (let i = 0; i < filtered.weeks.length; i++) {
        const col = weekToCol(filtered.weeks[i])
        colCost[col] = (colCost[col] || 0) + s.values[i]
      }
      const total = columns.reduce((sum, c) => sum + (colCost[c] || 0), 0)
      return { project: s.project, weekCost: colCost, total }
    }).filter(r => r.total > 0)

    const colTotals: Record<string, number> = {}
    for (const c of columns) colTotals[c] = rows.reduce((sum, r) => sum + (r.weekCost[c] || 0), 0)

    return { weeks: columns, rows, colTotals, grandTotal: rows.reduce((sum, r) => sum + r.total, 0) }
  }, [filtered, pivotMode])

  const chart = useMemo(() => {
    if (!filtered || filtered.weeks.length === 0 || filtered.series.length === 0) return null
    const n = filtered.weeks.length
    const layers = filtered.series.length
    const totals = filtered.weeks.map((_, i) => filtered.series.reduce((sum, s) => sum + s.values[i], 0))
    const maxTotal = Math.max(...totals, 1)
    const layerPaths: { project: string; color: string; points: { x: number; y0: number; y1: number }[] }[] = []
    for (let li = 0; li < layers; li++) {
      const pts: { x: number; y0: number; y1: number }[] = []
      for (let wi = 0; wi < n; wi++) {
        const baseline = -totals[wi] / 2
        let cumBelow = 0
        for (let k = 0; k < li; k++) cumBelow += filtered.series[k].values[wi]
        pts.push({ x: wi, y0: baseline + cumBelow, y1: baseline + cumBelow + filtered.series[li].values[wi] })
      }
      layerPaths.push({ project: filtered.series[li].project, color: COLORS[li % COLORS.length], points: pts })
    }
    const W = 1600, H = 476, padL = 70, padR = 20, padT = 20, padB = 50
    const plotW = W - padL - padR, plotH = H - padT - padB
    const yExtent = maxTotal / 2
    const toSvgX = (wi: number) => padL + (wi / Math.max(n - 1, 1)) * plotW
    const toSvgY = (v: number) => padT + plotH / 2 - (v / yExtent) * (plotH / 2)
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
      return { ...layer, d: `M${topPts[0].sx},${topPts[0].sy} ${smoothLine(topPts)} ${smoothLine(botPts)} Z` }
    })
    const yStep = Math.ceil(yExtent / 4 / 1000) * 1000 || 1000
    const yTicks: number[] = []
    for (let v = -Math.ceil(yExtent / yStep) * yStep; v <= yExtent; v += yStep) yTicks.push(v)
    const labelEvery = Math.max(1, Math.ceil(n / 20))
    return { svgLayers, W, H, padL, padR, padT, padB, toSvgX, toSvgY, yTicks, n, weeks: filtered.weeks, labelEvery }
  }, [filtered])

  const onMouseMove = useCallback((e: React.MouseEvent<SVGSVGElement>) => {
    if (!chart || !svgRef.current) return
    const rect = svgRef.current.getBoundingClientRect()
    const svgX = ((e.clientX - rect.left) / rect.width) * chart.W
    if (svgX < chart.padL || svgX > chart.W - chart.padR) { setHoverWeek(null); return }
    const ratio = (svgX - chart.padL) / (chart.W - chart.padL - chart.padR)
    setHoverWeek(Math.max(0, Math.min(Math.round(ratio * (chart.n - 1)), chart.n - 1)))
  }, [chart])

  const sortedPivotRows = useMemo(() => {
    if (!pivot) return []
    const rows = [...pivot.rows]
    if (!sortCol) return rows
    if (sortCol === '_project') rows.sort((a, b) => sortDir === 'asc' ? a.project.localeCompare(b.project) : b.project.localeCompare(a.project))
    else if (sortCol === '_total') rows.sort((a, b) => sortDir === 'asc' ? a.total - b.total : b.total - a.total)
    else rows.sort((a, b) => { const va = a.weekCost[sortCol] || 0, vb = b.weekCost[sortCol] || 0; return sortDir === 'asc' ? va - vb : vb - va })
    return rows
  }, [pivot, sortCol, sortDir])

  const toggleSort = (col: string) => {
    if (sortCol === col) setSortDir(d => d === 'asc' ? 'desc' : 'asc')
    else { setSortCol(col); setSortDir('desc') }
  }

  if (loading && !data) return <div className="hr-page"><p className="hr-hint">Loading...</p></div>
  if (error && !data) return <div className="hr-page"><p className="hr-errors"><span>{error}</span></p></div>
  if (!data && !allPeople.length) return <div className="hr-page"><p className="hr-empty">No project cost data.</p></div>

  return (
    <div className="hr-page">
      <div className="hr-page-header" style={{ justifyContent: 'flex-start', gap: '24px' }}>
        <h2>Project Costs</h2>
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
                      setHiddenProjects(prev => { const next = new Set(prev); next.has(p) ? next.delete(p) : next.add(p); return next })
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
        <svg ref={svgRef} viewBox={`0 0 ${chart.W} ${chart.H}`} className="hr-stream-chart" onMouseMove={onMouseMove} onMouseLeave={() => setHoverWeek(null)}>
          {chart.yTicks.map(v => (
            <g key={v}>
              <line x1={chart.padL} x2={chart.W - chart.padR} y1={chart.toSvgY(v)} y2={chart.toSvgY(v)} stroke="var(--border)" strokeWidth="0.5" strokeDasharray={v === 0 ? '' : '3,3'} />
              <text x={chart.padL - 6} y={chart.toSvgY(v) + 4} textAnchor="end" fontSize="10" fill="var(--text-muted)">{fmtCZK(Math.abs(v))}</text>
            </g>
          ))}
          {chart.weeks.map((_, i) => (
            <line key={i} x1={chart.toSvgX(i)} x2={chart.toSvgX(i)} y1={chart.padT} y2={chart.H - chart.padB} stroke="var(--border)" strokeWidth="0.3" strokeDasharray="4,4" />
          ))}
          {chart.svgLayers.map((layer, i) => (
            <path key={i} d={layer.d} fill={layer.color} fillOpacity="0.85" stroke="#fff" strokeWidth="0.5" />
          ))}
          {chart.weeks.map((w, i) => {
            if (i % chart.labelEvery !== 0) return null
            return <text key={w} x={chart.toSvgX(i)} y={chart.H - chart.padB + 16} textAnchor="end" fontSize="9" fill="var(--text-muted)" transform={`rotate(-45, ${chart.toSvgX(i)}, ${chart.H - chart.padB + 16})`}>{shortWeek(w)}</text>
          })}
          <line x1={chart.padL} x2={chart.padL} y1={chart.padT} y2={chart.H - chart.padB} stroke="var(--border)" strokeWidth="1" />

          {hoverWeek !== null && (() => {
            const hx = chart.toSvgX(hoverWeek)
            const nonZero = chart.svgLayers.map((layer, i) => ({ layer, val: filtered!.series[i].values[hoverWeek] })).filter(e => e.val > 0)
            const tipX = hx + (hx > chart.W / 2 ? -190 : 10)
            return (
              <g>
                <line x1={hx} x2={hx} y1={chart.padT} y2={chart.H - chart.padB} stroke="var(--text)" strokeWidth="1" strokeDasharray="4,3" opacity="0.6" />
                <rect x={tipX} y={chart.padT + 4} width="180" height={20 + nonZero.length * 16} rx="4" fill="var(--surface2)" stroke="var(--border)" strokeWidth="1" opacity="0.95" />
                <text x={tipX + 8} y={chart.padT + 18} fontSize="11" fontWeight="bold" fill="var(--text)">{shortWeek(chart.weeks[hoverWeek])}</text>
                {nonZero.map((e, i) => (
                  <g key={i}>
                    <rect x={tipX + 8} y={chart.padT + 26 + i * 16} width="8" height="8" fill={e.layer.color} rx="1" />
                    <text x={tipX + 20} y={chart.padT + 34 + i * 16} fontSize="10" fill="var(--text)">{e.layer.project}</text>
                    <text x={tipX + 172} y={chart.padT + 34 + i * 16} fontSize="10" fill="var(--text)" textAnchor="end">{fmtCZK(e.val)} CZK</text>
                  </g>
                ))}
              </g>
            )
          })()}
        </svg>
      </div>

      <div className="hr-pie-legend" style={{ marginTop: '16px' }}>
        {chart.svgLayers.map((layer, i) => (
          <div key={i} className="hr-pie-legend-item">
            <span className="hr-pie-swatch" style={{ background: layer.color }} />
            <span>{layer.project}</span>
          </div>
        ))}
      </div></>}

      {pivot && (<>
        <div style={{ marginTop: '24px', marginBottom: '8px' }}>
          <div className="hr-theme-toggle" style={{ display: 'inline-flex' }}>
            <button
              className={`hr-theme-btn ${pivotMode === 'weeks' ? 'active' : ''}`}
              onClick={() => setPivotMode('weeks')}
            >Weeks</button>
            <button
              className={`hr-theme-btn ${pivotMode === 'months' ? 'active' : ''}`}
              onClick={() => setPivotMode('months')}
            >Months</button>
          </div>
        </div>
        <div className="hr-table-wrap">
          <table className="hr-table">
            <thead>
              <tr>
                <th className="hr-sortable-th hr-sticky-col" onClick={() => toggleSort('_project')}>
                  Project {sortCol === '_project' ? (sortDir === 'asc' ? '▲' : '▼') : '⇅'}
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
                <tr key={row.project}>
                  <td className="hr-sticky-col">{row.project}</td>
                  {pivot.weeks.map(wk => (
                    <td key={wk} style={{ textAlign: 'right' }}>{row.weekCost[wk] ? fmtCZK(row.weekCost[wk]) : ''}</td>
                  ))}
                  <td style={{ textAlign: 'right', fontWeight: 700 }}>{fmtCZK(row.total)}</td>
                </tr>
              ))}
            </tbody>
            <tfoot>
              <tr style={{ fontWeight: 700 }}>
                <td className="hr-sticky-col">Total</td>
                {pivot.weeks.map(wk => (
                  <td key={wk} style={{ textAlign: 'right' }}>{fmtCZK(pivot.colTotals[wk])}</td>
                ))}
                <td style={{ textAlign: 'right' }}>{fmtCZK(pivot.grandTotal)}</td>
              </tr>
            </tfoot>
          </table>
        </div>
      </>)}
    </div>
  )
}
