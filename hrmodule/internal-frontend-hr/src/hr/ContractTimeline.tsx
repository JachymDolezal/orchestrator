import { useState, useEffect, useMemo, useCallback } from 'react'
import { useNavigate } from 'react-router-dom'
import { fetchContractTimeline, fetchCompanies } from './hrApi'
import type { ContractTimelineData, ContractTimelineItem } from './hrApi'
import { usePersistedState, usePersistedSet } from './usePersistedState'
import { useClickOutside } from './useClickOutside'

const TYPE_COLORS: Record<string, string> = {
  B2B: '#F5821F',
  DPP: '#2196F3',
  HPP: '#4CAF50',
}

export default function ContractTimeline() {
  const [data, setData] = useState<ContractTimelineData | null>(null)
  const [nameToCode, setNameToCode] = useState<Record<string, string>>({})
  useEffect(() => { fetchCompanies().then(cs => { const m: Record<string, string> = {}; cs.forEach(c => { if (c.short_code) m[c.name] = c.short_code }); setNameToCode(m) }).catch(() => {}) }, [])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [filterFrom, setFilterFrom] = usePersistedState('ct-filterFrom', '')
  const [filterTo, setFilterTo] = usePersistedState('ct-filterTo', '')
  const [hiddenPeople, setHiddenPeople] = usePersistedSet('ct-hiddenPeople')
  const [peopleFilterOpen, setPeopleFilterOpen] = useState(false)
  const [filterEmployer, setFilterEmployer] = usePersistedState('ct-employer', '')
  const [filterType, setFilterType] = usePersistedState('ct-type', '')
  const [hover, setHover] = useState<{ x: number; y: number; name: string; type: string; employer: string; from: string; to: string; rate: string } | null>(null)
  const nav = useNavigate()
  const peopleRef = useClickOutside<HTMLDivElement>(useCallback(() => setPeopleFilterOpen(false), []), peopleFilterOpen)

  useEffect(() => {
    fetchContractTimeline()
      .then(setData)
      .catch(e => setError(e.message))
      .finally(() => setLoading(false))
  }, [])

  const allPeople = useMemo(() => data ? [...data.people].sort() : [], [data])
  const allEmployers = useMemo(() => data ? [...new Set(data.contracts.map(c => c.employer))].sort() : [], [data])
  const allTypes = useMemo(() => data ? [...new Set(data.contracts.map(c => c.contract_type))].sort() : [], [data])

  const chart = useMemo(() => {
    if (!data || data.contracts.length === 0) return null

    const contracts = data.contracts.filter(c =>
      !hiddenPeople.has(c.employee_name) &&
      (!filterEmployer || c.employer === filterEmployer) &&
      (!filterType || c.contract_type === filterType)
    )

    // Determine time range
    const today = new Date()
    const todayStr = today.toISOString().slice(0, 10)
    let minDate = todayStr
    let maxDate = todayStr
    for (const c of contracts) {
      if (c.valid_from && c.valid_from < minDate) minDate = c.valid_from
      if (c.valid_to && c.valid_to > maxDate) maxDate = c.valid_to
    }
    // Extend max by 3 months for open contracts
    const maxD = new Date(maxDate)
    maxD.setMonth(maxD.getMonth() + 3)
    maxDate = maxD.toISOString().slice(0, 10)

    // Apply date filter
    if (filterFrom) minDate = filterFrom
    if (filterTo) maxDate = filterTo

    const minMs = new Date(minDate).getTime()
    const maxMs = new Date(maxDate).getTime()
    const rangeMs = maxMs - minMs || 1

    // Group by employee, then list contracts
    const grouped = new Map<string, ContractTimelineItem[]>()
    for (const c of contracts) {
      if (!grouped.has(c.employee_name)) grouped.set(c.employee_name, [])
      grouped.get(c.employee_name)!.push(c)
    }
    const employees = [...grouped.keys()].sort()

    // Build rows: each contract is a lane within an employee group
    type Lane = { contract: ContractTimelineItem; y: number }
    const lanes: { employee: string; lanes: Lane[] }[] = []
    let rowIdx = 0
    for (const emp of employees) {
      const empContracts = grouped.get(emp)!
      const empLanes: Lane[] = []
      for (const c of empContracts) {
        empLanes.push({ contract: c, y: rowIdx })
        rowIdx++
      }
      lanes.push({ employee: emp, lanes: empLanes })
      rowIdx += 0.3 // gap between employees
    }

    const totalRows = rowIdx
    const W = 1600
    const padL = 180
    const padR = 20
    const padT = 30
    const padB = 55
    const rowH = 28
    const H = padT + totalRows * rowH + padB

    const toX = (dateStr: string) => {
      const ms = new Date(dateStr).getTime()
      return padL + ((ms - minMs) / rangeMs) * (W - padL - padR)
    }

    // Month grid lines
    const monthLines: { x: number; label: string }[] = []
    const cur = new Date(minDate)
    cur.setDate(1)
    if (cur.getTime() < minMs) cur.setMonth(cur.getMonth() + 1)
    while (cur.getTime() <= maxMs) {
      const key = `${cur.getFullYear()}-${String(cur.getMonth() + 1).padStart(2, '0')}`
      monthLines.push({ x: toX(cur.toISOString().slice(0, 10)), label: key })
      cur.setMonth(cur.getMonth() + 1)
    }

    return { W, H, padL, padR, padT, padB, rowH, toX, lanes, employees, monthLines, todayStr, minDate, maxDate }
  }, [data, hiddenPeople, filterFrom, filterTo, filterEmployer, filterType])

  // Generate month options for filter
  const monthOptions = useMemo(() => {
    if (!data) return []
    const months = new Set<string>()
    for (const c of data.contracts) {
      if (c.valid_from) months.add(c.valid_from.slice(0, 7))
      if (c.valid_to) months.add(c.valid_to.slice(0, 7))
    }
    // Add current month
    const now = new Date()
    months.add(`${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`)
    return [...months].sort()
  }, [data])

  if (loading) return <div className="hr-page"><p className="hr-hint">Loading...</p></div>
  if (error) return <div className="hr-page"><p className="hr-errors"><span>{error}</span></p></div>
  if (!data || data.contracts.length === 0) return <div className="hr-page"><p className="hr-empty">No contracts found.</p></div>

  return (
    <div className="hr-page">
      <div className="hr-page-header" style={{ justifyContent: 'flex-start', gap: '24px' }}>
        <h2>Contracts</h2>
        <div style={{ display: 'flex', gap: '12px', alignItems: 'center' }}>
          <label style={{ fontSize: '13px', color: 'var(--text-muted)' }}>From</label>
          <select className="hr-input" value={filterFrom} onChange={e => setFilterFrom(e.target.value)} style={{ width: '120px' }}>
            <option value="">—</option>
            {monthOptions.map(m => <option key={m} value={`${m}-01`}>{m}</option>)}
          </select>
          <label style={{ fontSize: '13px', color: 'var(--text-muted)' }}>To</label>
          <select className="hr-input" value={filterTo} onChange={e => setFilterTo(e.target.value)} style={{ width: '120px' }}>
            <option value="">—</option>
            {monthOptions.map(m => <option key={m} value={`${m}-28`}>{m}</option>)}
          </select>
          <select className="hr-select" value={filterEmployer} onChange={e => setFilterEmployer(e.target.value)} style={{ fontSize: '13px' }}>
            <option value="">All Employers</option>
            {allEmployers.map(e => <option key={e} value={e}>{e}</option>)}
          </select>
          <select className="hr-select" value={filterType} onChange={e => setFilterType(e.target.value)} style={{ fontSize: '13px' }}>
            <option value="">All Types</option>
            {allTypes.map(t => <option key={t} value={t}>{t}</option>)}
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
                      setHiddenPeople(prev => { const next = new Set(prev); next.has(p) ? next.delete(p) : next.add(p); return next })
                    }} />
                    {p}
                  </label>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Legend */}
      <div className="hr-pie-legend" style={{ marginBottom: '12px' }}>
        {Object.entries(TYPE_COLORS).map(([type, color]) => (
          <div key={type} className="hr-pie-legend-item" style={{ marginRight: '16px' }}>
            <span className="hr-pie-swatch" style={{ background: color, borderRadius: '2px' }} />
            <span>{type}</span>
          </div>
        ))}
      </div>

      {chart && (
        <div style={{ display: 'flex' }}>
          {/* Fixed Y labels */}
          <div style={{ flexShrink: 0, width: chart.padL }}>
            <svg viewBox={`0 0 ${chart.padL} ${chart.H}`} width={chart.padL} height={chart.H}>
              {chart.lanes.map((group, gi) => {
                const firstY = chart.padT + group.lanes[0].y * chart.rowH
                const lastY = chart.padT + group.lanes[group.lanes.length - 1].y * chart.rowH + chart.rowH
                return (
                  <g key={group.employee}>
                    {gi % 2 === 0 && <rect x={0} y={firstY - 2} width={chart.padL} height={lastY - firstY + 4} fill="var(--surface2)" opacity="0.5" />}
                    <text
                      x={chart.padL - 8}
                      y={(firstY + lastY) / 2 + 4}
                      textAnchor="end"
                      fontSize="12"
                      fill="var(--text)"
                    >
                      {group.employee}
                    </text>
                  </g>
                )
              })}
            </svg>
          </div>
          {/* Scrollable chart */}
          <div style={{ overflow: 'auto', flex: 1 }}>
          <svg viewBox={`${chart.padL} 0 ${chart.W - chart.padL} ${chart.H}`} style={{ width: `${chart.W - chart.padL}px`, height: `${chart.H}px`, display: 'block' }}>
            {/* Month grid */}
            {chart.monthLines.map((ml, i) => (
              <g key={i}>
                <line x1={ml.x} x2={ml.x} y1={chart.padT} y2={chart.H - chart.padB} stroke="var(--border)" strokeWidth="0.5" strokeDasharray="4,4" />
                <text x={ml.x} y={chart.H - chart.padB + 16} textAnchor="end" fontSize="10" fill="var(--text-muted)" transform={`rotate(-45, ${ml.x}, ${chart.H - chart.padB + 16})`}>{ml.label}</text>
              </g>
            ))}

            {/* Today line */}
            {(() => {
              const tx = chart.toX(chart.todayStr)
              if (tx >= chart.padL && tx <= chart.W - chart.padR) {
                return <line x1={tx} x2={tx} y1={chart.padT} y2={chart.H - chart.padB} stroke="var(--danger)" strokeWidth="1.5" strokeDasharray="6,3" />
              }
              return null
            })()}

            {/* Employee row backgrounds */}
            {chart.lanes.map((group, gi) => {
              const firstY = chart.padT + group.lanes[0].y * chart.rowH
              const lastY = chart.padT + group.lanes[group.lanes.length - 1].y * chart.rowH + chart.rowH
              return (
                <rect
                  key={`bg-${gi}`}
                  x={0}
                  y={firstY - 2}
                  width={chart.W}
                  height={lastY - firstY + 4}
                  fill={gi % 2 === 0 ? 'var(--surface2)' : 'transparent'}
                  opacity="0.5"
                />
              )
            })}

            {/* Contract bars */}
            {chart.lanes.map(group => (
              group.lanes.map(lane => {
                const c = lane.contract
                const color = TYPE_COLORS[c.contract_type] || '#999'
                const startX = c.valid_from ? chart.toX(c.valid_from) : chart.padL
                const endX = c.valid_to ? chart.toX(c.valid_to) : chart.W - chart.padR
                const y = chart.padT + lane.y * chart.rowH + chart.rowH / 2
                const barH = 14

                const rateLabel = c.hourly_rate
                  ? `${c.hourly_rate} ${c.rate_currency}/h`
                  : c.monthly_rate
                    ? `${c.monthly_rate.toLocaleString('cs-CZ')} ${c.rate_currency}/m`
                    : ''

                return (
                  <g key={c.contract_id}
                    style={{ cursor: 'pointer' }}
                    onClick={() => nav(`/hr/employee/${c.employee_id}?tab=smlouvy&contract=${c.contract_id}`)}
                    onMouseEnter={e => {
                      const svg = (e.currentTarget.closest('svg') as SVGSVGElement)
                      const pt = svg.createSVGPoint()
                      pt.x = e.clientX; pt.y = e.clientY
                      const svgP = pt.matrixTransform(svg.getScreenCTM()!.inverse())
                      setHover({ x: svgP.x, y: svgP.y, name: c.employee_name, type: c.contract_type, employer: c.employer, from: c.valid_from || '?', to: c.valid_to || 'ongoing', rate: rateLabel })
                    }}
                    onMouseLeave={() => setHover(null)}
                  >
                    {/* Bar */}
                    <rect
                      x={Math.max(startX, chart.padL)}
                      y={y - barH / 2}
                      width={Math.max(endX - Math.max(startX, chart.padL), 2)}
                      height={barH}
                      rx={3}
                      fill={color}
                      fillOpacity="0.75"
                    />
                    {/* Start dot */}
                    {c.valid_from && startX >= chart.padL && (
                      <circle cx={startX} cy={y} r={4} fill={color} stroke="#fff" strokeWidth="1.5" />
                    )}
                    {/* End dot or arrow */}
                    {c.valid_to ? (
                      <circle cx={endX} cy={y} r={4} fill={color} stroke="#fff" strokeWidth="1.5" />
                    ) : (
                      <polygon
                        points={`${chart.W - chart.padR - 8},${y - 5} ${chart.W - chart.padR},${y} ${chart.W - chart.padR - 8},${y + 5}`}
                        fill={color}
                      />
                    )}
                    {/* Label: type + employer + rate */}
                    <text
                      x={Math.max(startX, chart.padL) + 6}
                      y={y + 3.5}
                      fontSize="9"
                      fontWeight="600"
                      fill="#fff"
                      pointerEvents="none"
                    >
                      {c.contract_type} {nameToCode[c.employer] || c.employer} {rateLabel}
                    </text>
                  </g>
                )
              })
            ))}

            {/* Custom hover tooltip */}
            {hover && (() => {
              const tw = 220, th = 76, pad = 8
              let tx = hover.x + 12
              let ty = hover.y - th - 8
              if (tx + tw > chart.W - chart.padR) tx = hover.x - tw - 12
              if (ty < chart.padT) ty = hover.y + 16
              return (
                <g pointerEvents="none">
                  <rect x={tx} y={ty} width={tw} height={th} rx={6} fill="var(--surface)" stroke="var(--border)" strokeWidth="1" filter="drop-shadow(0 2px 6px rgba(0,0,0,.18))" />
                  <text x={tx + pad} y={ty + 16} fontSize="12" fontWeight="700" fill="var(--text)">{hover.name}</text>
                  <text x={tx + pad} y={ty + 32} fontSize="11" fill="var(--text-muted)">{hover.type} · {hover.employer}</text>
                  <text x={tx + pad} y={ty + 48} fontSize="11" fill="var(--text-muted)">{hover.from} → {hover.to}</text>
                  {hover.rate && <text x={tx + pad} y={ty + 64} fontSize="11" fill="var(--text)">{hover.rate}</text>}
                </g>
              )
            })()}

          </svg>
          </div>
        </div>
      )}
    </div>
  )
}
