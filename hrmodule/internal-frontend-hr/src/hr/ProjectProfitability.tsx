import React, { useState, useEffect, useMemo, useCallback } from 'react'
import { fetchProfitability } from './hrApi'
import type { ProfitabilityData } from './hrApi'
import { usePersistedState, usePersistedSet } from './usePersistedState'
import { useClickOutside } from './useClickOutside'

const COLORS_REV = ['#4CAF50', '#66BB6A', '#81C784', '#A5D6A7', '#C8E6C9', '#2E7D32', '#388E3C', '#43A047', '#1B5E20']
const COLORS_COST = ['#F5821F', '#FF9800', '#FFB74D', '#E65100', '#FF5722', '#BF360C', '#D84315', '#E64A19', '#F4511E']

const fmtCZK = (v: number) => v ? v.toLocaleString('cs-CZ', { maximumFractionDigits: 0 }) : '0'

export default function ProjectProfitability() {
  const [data, setData] = useState<ProfitabilityData | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [viewMode, setViewMode] = usePersistedState<'monthly' | 'cumulative'>('pp-viewMode', 'cumulative')
  const [filterFrom, setFilterFrom] = usePersistedState('pp-filterFrom', '')
  const [filterTo, setFilterTo] = usePersistedState('pp-filterTo', '')
  const [hiddenProjects, setHiddenProjects] = usePersistedSet('pp-hiddenProjects')
  const [projectFilterOpen, setProjectFilterOpen] = useState(false)
  const projectRef = useClickOutside<HTMLDivElement>(useCallback(() => setProjectFilterOpen(false), []), projectFilterOpen)

  useEffect(() => {
    fetchProfitability()
      .then(setData)
      .catch(e => setError(e.message))
      .finally(() => setLoading(false))
  }, [])

  const allMonths = data?.months ?? []
  const allProjects = useMemo(() => data ? [...data.customers.map(c => c.label), 'Internal', 'Product'].sort() : [], [data])

  const filtered = useMemo(() => {
    if (!data) return null

    let fromIdx = 0
    let toIdx = data.months.length - 1
    if (filterFrom) { const idx = data.months.indexOf(filterFrom); if (idx >= 0) fromIdx = idx }
    if (filterTo) { const idx = data.months.indexOf(filterTo); if (idx >= 0) toIdx = idx }
    if (fromIdx > toIdx) [fromIdx, toIdx] = [toIdx, fromIdx]

    const months = data.months.slice(fromIdx, toIdx + 1)
    const customers = data.customers.filter(c => !hiddenProjects.has(c.label))
    const showInternal = !hiddenProjects.has('Internal')
    const showProduct = !hiddenProjects.has('Product')

    const internal_cost: Record<string, number> = {}
    const product_cost: Record<string, number> = {}
    const totals_revenue: Record<string, number> = {}
    const totals_cost: Record<string, number> = {}
    for (const m of months) {
      if (showInternal) internal_cost[m] = data.internal_cost[m] || 0
      if (showProduct) product_cost[m] = data.product_cost[m] || 0
      totals_revenue[m] = customers.reduce((s, c) => s + (c.revenue[m] || 0), 0)
      totals_cost[m] = customers.reduce((s, c) => s + (c.cost[m] || 0), 0) + (internal_cost[m] || 0) + (product_cost[m] || 0)
    }

    return { months, customers, internal_cost, product_cost, totals_revenue, totals_cost }
  }, [data, filterFrom, filterTo, hiddenProjects])

  // Stream graph data
  const streamChart = useMemo(() => {
    if (!filtered || filtered.months.length === 0) return null

    const months = filtered.months
    const n = months.length

    // Revenue layers (per customer) + Cost layers (per customer + internal + product)
    const revLayers = filtered.customers.filter(c => c.total_revenue > 0).map((c, i) => ({
      label: c.label + ' (rev)',
      color: COLORS_REV[i % COLORS_REV.length],
      values: months.map(m => c.revenue[m] || 0),
    }))
    const costLayers = filtered.customers.filter(c => c.total_cost > 0).map((c, i) => ({
      label: c.label + ' (cost)',
      color: COLORS_COST[i % COLORS_COST.length],
      values: months.map(m => c.cost[m] || 0),
    }))

    // Add internal + product cost layers
    const intValues = months.map(m => filtered.internal_cost[m] || 0)
    if (intValues.some(v => v > 0)) {
      costLayers.push({ label: 'Internal (cost)', color: '#607D8B', values: intValues })
    }
    const prodValues = months.map(m => filtered.product_cost[m] || 0)
    if (prodValues.some(v => v > 0)) {
      costLayers.push({ label: 'Product (cost)', color: '#9C27B0', values: prodValues })
    }

    // Revenue goes up from 0, cost goes down from 0
    const maxRev = Math.max(...months.map((_, i) => revLayers.reduce((s, l) => s + l.values[i], 0)), 1)
    const maxCost = Math.max(...months.map((_, i) => costLayers.reduce((s, l) => s + l.values[i], 0)), 1)
    const yMax = Math.max(maxRev, maxCost)

    const W = 1600, H = 400, padL = 70, padR = 20, padT = 20, padB = 50
    const plotW = W - padL - padR, plotH = H - padT - padB

    const toX = (i: number) => padL + (i / Math.max(n - 1, 1)) * plotW
    const toY = (v: number) => padT + plotH / 2 - (v / yMax) * (plotH / 2)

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

    // Build revenue paths (stacked upward from 0)
    const revPaths: { label: string; color: string; d: string }[] = []
    for (let li = 0; li < revLayers.length; li++) {
      const topPts = months.map((_, i) => {
        let cum = 0; for (let k = 0; k <= li; k++) cum += revLayers[k].values[i]
        return { sx: toX(i), sy: toY(cum) }
      })
      const botPts = [...months].map((_, i) => {
        let cum = 0; for (let k = 0; k < li; k++) cum += revLayers[k].values[i]
        return { sx: toX(i), sy: toY(cum) }
      }).reverse()
      revPaths.push({ label: revLayers[li].label, color: revLayers[li].color, d: `M${topPts[0].sx},${topPts[0].sy} ${smoothLine(topPts)} ${smoothLine(botPts)} Z` })
    }

    // Build cost paths (stacked downward from 0)
    const costPaths: { label: string; color: string; d: string }[] = []
    for (let li = 0; li < costLayers.length; li++) {
      const topPts = months.map((_, i) => {
        let cum = 0; for (let k = 0; k < li; k++) cum += costLayers[k].values[i]
        return { sx: toX(i), sy: toY(-cum) }
      })
      const botPts = [...months].map((_, i) => {
        let cum = 0; for (let k = 0; k <= li; k++) cum += costLayers[k].values[i]
        return { sx: toX(i), sy: toY(-cum) }
      }).reverse()
      costPaths.push({ label: costLayers[li].label, color: costLayers[li].color, d: `M${topPts[0].sx},${topPts[0].sy} ${smoothLine(topPts)} ${smoothLine(botPts)} Z` })
    }

    const yStep = Math.ceil(yMax / 4 / 10000) * 10000 || 10000
    const yTicks: number[] = []
    for (let v = -Math.ceil(yMax / yStep) * yStep; v <= yMax; v += yStep) yTicks.push(v)

    const labelEvery = Math.max(1, Math.ceil(n / 16))

    return { W, H, padL, padR, padT, padB, toX, toY, yTicks, revPaths, costPaths, months, labelEvery }
  }, [filtered])

  // Table data (monthly or cumulative)
  const tableData = useMemo(() => {
    if (!filtered || filtered.months.length === 0) return null
    const months = filtered.months

    const customers = filtered.customers.map(c => {
      const rev: Record<string, number> = {}
      const cost: Record<string, number> = {}
      const profit: Record<string, number> = {}
      const margin: Record<string, number | null> = {}
      const sparkline: number[] = []
      let cumRev = 0, cumCost = 0

      for (const m of months) {
        const r = c.revenue[m] || 0
        const ct = c.cost[m] || 0
        if (viewMode === 'cumulative') {
          cumRev += r; cumCost += ct
          rev[m] = cumRev; cost[m] = cumCost
          profit[m] = cumRev - cumCost
          margin[m] = cumRev > 0 ? Math.round((cumRev - cumCost) / cumRev * 1000) / 10 : null
        } else {
          rev[m] = r; cost[m] = ct
          profit[m] = r - ct
          margin[m] = r > 0 ? Math.round((r - ct) / r * 1000) / 10 : null
        }
        sparkline.push(profit[m])
      }

      return { ...c, rev, cost, profit, margin, sparkline }
    })

    // Add Internal and Product as cost-only rows
    for (const [label, costData] of [['Internal', filtered.internal_cost], ['Product', filtered.product_cost]] as const) {
      const hasData = Object.values(costData).some(v => v > 0)
      if (!hasData) continue
      const rev: Record<string, number> = {}
      const cost: Record<string, number> = {}
      const profit: Record<string, number> = {}
      const margin: Record<string, number | null> = {}
      const sparkline: number[] = []
      let cumCost = 0
      for (const m of months) {
        const ct = costData[m] || 0
        if (viewMode === 'cumulative') {
          cumCost += ct
          rev[m] = 0; cost[m] = cumCost; profit[m] = -cumCost; margin[m] = null
        } else {
          rev[m] = 0; cost[m] = ct; profit[m] = -ct; margin[m] = null
        }
        sparkline.push(profit[m])
      }
      customers.push({
        label, revenue: {},
        total_revenue: 0, total_cost: Object.values(costData).reduce((a, b) => a + b, 0),
        total_profit: -Object.values(costData).reduce((a, b) => a + b, 0), total_margin: null,
        rev, cost, profit, margin, sparkline,
      } as typeof customers[0])
    }

    return { months, customers }
  }, [filtered, viewMode])

  // Dual-axis bar chart
  const barChart = useMemo(() => {
    if (!filtered || filtered.months.length === 0) return null
    const months = filtered.months
    const n = months.length

    const profits = months.map(m => {
      const rev = filtered.totals_revenue[m] || 0
      const cost = filtered.totals_cost[m] || 0
      return rev - cost
    })

    // Cumulative margin line
    let cumRev = 0, cumCost = 0
    const cumMargins = months.map(m => {
      cumRev += filtered.totals_revenue[m] || 0
      cumCost += filtered.totals_cost[m] || 0
      return cumRev > 0 ? (cumRev - cumCost) / cumRev * 100 : 0
    })

    const maxProfit = Math.max(...profits.map(Math.abs), 1)
    const maxMargin = Math.max(...cumMargins.map(Math.abs), 10)

    const W = 1600, H = 300, padL = 70, padR = 60, padT = 20, padB = 50
    const plotW = W - padL - padR, plotH = H - padT - padB
    const barW = Math.min(40, plotW / n - 4)
    const barGap = (plotW - barW * n) / (n + 1)

    const toBarY = (v: number) => padT + plotH / 2 - (v / maxProfit) * (plotH / 2)
    const toLineY = (v: number) => padT + plotH - (v / (maxMargin * 1.2)) * plotH

    const labelEvery = Math.max(1, Math.ceil(n / 16))

    return { W, H, padL, padR, padT, padB, barW, barGap, toBarY, toLineY, months, profits, cumMargins, maxProfit, labelEvery, plotH }
  }, [filtered])

  if (loading) return <div className="hr-page"><p className="hr-hint">Loading...</p></div>
  if (error) return <div className="hr-page"><p className="hr-errors"><span>{error}</span></p></div>
  if (!data || data.months.length === 0) return <div className="hr-page"><p className="hr-empty">No data. Import revenue and sync projects first.</p></div>

  return (
    <div className="hr-page">
      <div className="hr-page-header" style={{ justifyContent: 'flex-start', gap: '24px' }}>
        <h2>Project Profitability</h2>
        <div style={{ display: 'flex', gap: '12px', alignItems: 'center' }}>
          <label style={{ fontSize: '13px', color: 'var(--text-muted)' }}>From</label>
          <select className="hr-input" value={filterFrom} onChange={e => setFilterFrom(e.target.value)} style={{ width: '120px' }}>
            <option value="">—</option>
            {allMonths.map(m => <option key={m} value={m}>{m}</option>)}
          </select>
          <label style={{ fontSize: '13px', color: 'var(--text-muted)' }}>To</label>
          <select className="hr-input" value={filterTo} onChange={e => setFilterTo(e.target.value)} style={{ width: '120px' }}>
            <option value="">—</option>
            {allMonths.map(m => <option key={m} value={m}>{m}</option>)}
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
        </div>
      </div>

      {/* 1. Stream graph: Revenue (up) vs Cost (down) */}
      {streamChart && (
        <div className="hr-stream-wrap">
          <svg viewBox={`0 0 ${streamChart.W} ${streamChart.H}`} className="hr-stream-chart">
            {streamChart.yTicks.map(v => (
              <g key={v}>
                <line x1={streamChart.padL} x2={streamChart.W - streamChart.padR} y1={streamChart.toY(v)} y2={streamChart.toY(v)} stroke="var(--border)" strokeWidth="0.5" strokeDasharray={v === 0 ? '' : '3,3'} />
                <text x={streamChart.padL - 6} y={streamChart.toY(v) + 4} textAnchor="end" fontSize="10" fill="var(--text-muted)">{v >= 0 ? fmtCZK(v) : ''}</text>
              </g>
            ))}
            {/* Center line */}
            <line x1={streamChart.padL} x2={streamChart.W - streamChart.padR} y1={streamChart.toY(0)} y2={streamChart.toY(0)} stroke="var(--text)" strokeWidth="1" />
            {/* Revenue layers (above) */}
            {streamChart.revPaths.map((p, i) => <path key={`r${i}`} d={p.d} fill={p.color} fillOpacity="0.8" stroke="#fff" strokeWidth="0.5" />)}
            {/* Cost layers (below) */}
            {streamChart.costPaths.map((p, i) => <path key={`c${i}`} d={p.d} fill={p.color} fillOpacity="0.8" stroke="#fff" strokeWidth="0.5" />)}
            {/* Labels */}
            <text x={streamChart.padL + 4} y={streamChart.toY(0) - 6} fontSize="11" fontWeight="bold" fill="var(--success)">Revenue</text>
            <text x={streamChart.padL + 4} y={streamChart.toY(0) + 14} fontSize="11" fontWeight="bold" fill="var(--h-orange)">Cost</text>
            {/* X labels */}
            {streamChart.months.map((m, i) => {
              if (i % streamChart.labelEvery !== 0) return null
              return <text key={m} x={streamChart.toX(i)} y={streamChart.H - streamChart.padB + 16} textAnchor="end" fontSize="9" fill="var(--text-muted)" transform={`rotate(-45, ${streamChart.toX(i)}, ${streamChart.H - streamChart.padB + 16})`}>{m}</text>
            })}
          </svg>
        </div>
      )}

      {/* 2. Table with toggle */}
      {tableData && (<>
        <div style={{ marginTop: '24px', marginBottom: '8px', display: 'flex', alignItems: 'center', gap: '16px' }}>
          <div className="hr-theme-toggle" style={{ display: 'inline-flex' }}>
            <button className={`hr-theme-btn ${viewMode === 'monthly' ? 'active' : ''}`} onClick={() => setViewMode('monthly')}>Monthly</button>
            <button className={`hr-theme-btn ${viewMode === 'cumulative' ? 'active' : ''}`} onClick={() => setViewMode('cumulative')}>Cumulative</button>
          </div>
        </div>

        <div className="hr-table-wrap">
          <table className="hr-table">
            <thead>
              <tr>
                <th className="hr-sticky-col">Customer</th>
                <th className="hr-sticky-col2"></th>
                {tableData.months.map(m => <th key={m} style={{ textAlign: 'right' }}>{m}</th>)}
                <th style={{ textAlign: 'right' }}>Total</th>
                <th style={{ textAlign: 'center', minWidth: '120px' }}>Trend</th>
              </tr>
            </thead>
            <tbody>
              {tableData.customers.map(c => (
                <React.Fragment key={c.label}>
                  <tr className="hr-row-shaded">
                    <td className="hr-sticky-col hr-td-name" rowSpan={4}>{c.label}</td>
                    <td className="hr-sticky-col2" style={{ fontSize: '11px', color: 'var(--text-muted)' }}>Revenue</td>
                    {tableData.months.map(m => <td key={m} style={{ textAlign: 'right', color: 'var(--success)' }}>{c.rev[m] ? fmtCZK(c.rev[m]) : ''}</td>)}
                    <td style={{ textAlign: 'right', fontWeight: 700, color: 'var(--success)' }}>{fmtCZK(c.total_revenue)}</td>
                    <td rowSpan={4} style={{ textAlign: 'center', verticalAlign: 'middle' }}>
                      {/* Sparkline */}
                      <svg viewBox={`0 0 120 40`} style={{ width: '120px', height: '40px' }}>
                        {(() => {
                          const vals = c.sparkline
                          const max = Math.max(...vals.map(Math.abs), 1)
                          const pts = vals.map((v, i) => `${(i / Math.max(vals.length - 1, 1)) * 116 + 2},${20 - (v / max) * 18}`).join(' ')
                          return <>
                            <line x1="0" x2="120" y1="20" y2="20" stroke="var(--border)" strokeWidth="0.5" />
                            <polyline points={pts} fill="none" stroke={vals[vals.length - 1] >= 0 ? 'var(--success)' : 'var(--danger)'} strokeWidth="1.5" />
                          </>
                        })()}
                      </svg>
                    </td>
                  </tr>
                  <tr>
                    <td className="hr-sticky-col2" style={{ fontSize: '11px', color: 'var(--text-muted)' }}>Cost</td>
                    {tableData.months.map(m => <td key={m} style={{ textAlign: 'right', color: 'var(--h-orange)' }}>{c.cost[m] ? fmtCZK(c.cost[m]) : ''}</td>)}
                    <td style={{ textAlign: 'right', fontWeight: 700, color: 'var(--h-orange)' }}>{fmtCZK(c.total_cost)}</td>
                  </tr>
                  <tr>
                    <td className="hr-sticky-col2" style={{ fontSize: '11px', color: 'var(--text-muted)' }}>Profit</td>
                    {tableData.months.map(m => {
                      const p = c.profit[m]
                      return <td key={m} style={{ textAlign: 'right', fontWeight: 600, color: p >= 0 ? 'var(--success)' : 'var(--danger)' }}>{p ? fmtCZK(p) : ''}</td>
                    })}
                    <td style={{ textAlign: 'right', fontWeight: 700, color: c.total_profit >= 0 ? 'var(--success)' : 'var(--danger)' }}>{fmtCZK(c.total_profit)}</td>
                  </tr>
                  <tr>
                    <td className="hr-sticky-col2" style={{ fontSize: '11px', color: 'var(--text-muted)' }}>Margin</td>
                    {tableData.months.map(m => {
                      const mg = c.margin[m]
                      return <td key={m} style={{ textAlign: 'right', fontSize: '11px', color: mg != null && mg >= 0 ? 'var(--success)' : 'var(--danger)' }}>{mg != null ? `${mg}%` : ''}</td>
                    })}
                    <td style={{ textAlign: 'right', fontWeight: 600, color: c.total_margin != null && c.total_margin >= 0 ? 'var(--success)' : 'var(--danger)' }}>{c.total_margin != null ? `${c.total_margin}%` : ''}</td>
                  </tr>
                </React.Fragment>
              ))}
            </tbody>
          </table>
        </div>
      </>)}

      {/* 3. Dual-axis bar chart: Profit/Loss + Cumulative Margin line */}
      {barChart && (
        <div className="hr-stream-wrap" style={{ marginTop: '24px' }}>
          <svg viewBox={`0 0 ${barChart.W} ${barChart.H}`} className="hr-stream-chart">
            {/* Zero line */}
            <line x1={barChart.padL} x2={barChart.W - barChart.padR} y1={barChart.toBarY(0)} y2={barChart.toBarY(0)} stroke="var(--text)" strokeWidth="0.5" />

            {/* Profit/Loss bars */}
            {barChart.months.map((m, i) => {
              const p = barChart.profits[i]
              const x = barChart.padL + barChart.barGap + i * (barChart.barW + barChart.barGap)
              const y = p >= 0 ? barChart.toBarY(p) : barChart.toBarY(0)
              const h = Math.abs(barChart.toBarY(p) - barChart.toBarY(0))
              return <rect key={m} x={x} y={y} width={barChart.barW} height={h} fill={p >= 0 ? 'var(--success)' : 'var(--danger)'} fillOpacity="0.7" />
            })}

            {/* Cumulative margin line */}
            {(() => {
              const pts = barChart.cumMargins.map((v, i) => {
                const x = barChart.padL + barChart.barGap + i * (barChart.barW + barChart.barGap) + barChart.barW / 2
                return `${x},${barChart.toLineY(v)}`
              }).join(' ')
              return <polyline points={pts} fill="none" stroke="#2196F3" strokeWidth="2" />
            })()}

            {/* Right Y axis label (margin %) */}
            <text x={barChart.W - barChart.padR + 8} y={barChart.padT + 14} fontSize="10" fill="#2196F3">Margin %</text>
            {[0, 25, 50, 75].map(v => (
              <text key={v} x={barChart.W - barChart.padR + 8} y={barChart.toLineY(v) + 4} fontSize="9" fill="#2196F3">{v}%</text>
            ))}

            {/* X labels */}
            {barChart.months.map((m, i) => {
              if (i % barChart.labelEvery !== 0) return null
              const x = barChart.padL + barChart.barGap + i * (barChart.barW + barChart.barGap) + barChart.barW / 2
              return <text key={m} x={x} y={barChart.H - barChart.padB + 16} textAnchor="end" fontSize="9" fill="var(--text-muted)" transform={`rotate(-45, ${x}, ${barChart.H - barChart.padB + 16})`}>{m}</text>
            })}

            {/* Left Y axis */}
            <line x1={barChart.padL} x2={barChart.padL} y1={barChart.padT} y2={barChart.H - barChart.padB} stroke="var(--border)" strokeWidth="1" />
            <text x={barChart.padL - 6} y={barChart.padT + 14} fontSize="10" fill="var(--text-muted)" textAnchor="end">Profit</text>
          </svg>
        </div>
      )}
    </div>
  )
}
