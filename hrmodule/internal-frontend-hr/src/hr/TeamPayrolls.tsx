import { useState, useEffect, useMemo, useCallback } from 'react'
import { fetchTeamPayrolls } from './hrApi'
import type { TeamPayrollsData } from './hrApi'
import { usePersistedState, usePersistedSet } from './usePersistedState'
import { useClickOutside } from './useClickOutside'

export default function TeamPayrolls() {
  const [data, setData] = useState<TeamPayrollsData | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [filterFrom, setFilterFrom] = usePersistedState('tp-filterFrom', '')
  const [filterTo, setFilterTo] = usePersistedState('tp-filterTo', '')
  const [hiddenEmployees, setHiddenEmployees] = usePersistedSet('tp-hiddenEmployees')
  const [employeeFilterOpen, setEmployeeFilterOpen] = useState(false)
  const employeeRef = useClickOutside<HTMLDivElement>(useCallback(() => setEmployeeFilterOpen(false), []), employeeFilterOpen)
  const [sortCol, setSortCol] = usePersistedState<string | null>('tp-sortCol', null)
  const [sortDir, setSortDir] = usePersistedState<'asc' | 'desc'>('tp-sortDir', 'desc')

  useEffect(() => {
    fetchTeamPayrolls()
      .then(setData)
      .catch(e => setError(e.message))
      .finally(() => setLoading(false))
  }, [])

  const allEmployees = useMemo(() => data ? data.rows.map(r => r.employee) : [], [data])

  const filtered = useMemo(() => {
    if (!data || data.months.length === 0) return null

    let fromIdx = 0
    let toIdx = data.months.length - 1
    if (filterFrom) {
      const idx = data.months.indexOf(filterFrom)
      if (idx >= 0) fromIdx = idx
    }
    if (filterTo) {
      const idx = data.months.indexOf(filterTo)
      if (idx >= 0) toIdx = idx
    }
    if (fromIdx > toIdx) [fromIdx, toIdx] = [toIdx, fromIdx]

    const months = data.months.slice(fromIdx, toIdx + 1)
    const rows = data.rows
      .filter(r => !hiddenEmployees.has(r.employee))
      .map(r => {
        const total = months.reduce((sum, m) => sum + (r.months[m] || 0), 0)
        return { employee: r.employee, months: r.months, total }
      })
      .filter(r => r.total > 0)

    const colTotals: Record<string, number> = {}
    for (const m of months) {
      colTotals[m] = rows.reduce((sum, r) => sum + (r.months[m] || 0), 0)
    }
    const grandTotal = rows.reduce((sum, r) => sum + r.total, 0)

    return { months, rows, colTotals, grandTotal }
  }, [data, filterFrom, filterTo, hiddenEmployees])

  const sortedRows = useMemo(() => {
    if (!filtered) return []
    const rows = [...filtered.rows]
    if (!sortCol) return rows
    if (sortCol === '_employee') {
      rows.sort((a, b) => sortDir === 'asc' ? a.employee.localeCompare(b.employee) : b.employee.localeCompare(a.employee))
    } else if (sortCol === '_total') {
      rows.sort((a, b) => sortDir === 'asc' ? a.total - b.total : b.total - a.total)
    } else {
      rows.sort((a, b) => {
        const va = a.months[sortCol] || 0
        const vb = b.months[sortCol] || 0
        return sortDir === 'asc' ? va - vb : vb - va
      })
    }
    return rows
  }, [filtered, sortCol, sortDir])

  const toggleSort = (col: string) => {
    if (sortCol === col) {
      setSortDir(d => d === 'asc' ? 'desc' : 'asc')
    } else {
      setSortCol(col)
      setSortDir('desc')
    }
  }

  const fmt = (v: number) => v ? v.toLocaleString('cs-CZ', { maximumFractionDigits: 0 }) : '0'

  if (loading) return <div className="hr-page"><p className="hr-hint">Loading...</p></div>
  if (error) return <div className="hr-page"><p className="hr-errors"><span>{error}</span></p></div>
  if (!data || !filtered) return <div className="hr-page"><p className="hr-empty">No payroll data.</p></div>

  return (
    <div className="hr-page">
      <div className="hr-page-header" style={{ justifyContent: 'flex-start', gap: '24px' }}>
        <h2>Team Payrolls</h2>
        <div style={{ display: 'flex', gap: '12px', alignItems: 'center' }}>
          <label style={{ fontSize: '13px', color: 'var(--text-muted)' }}>From</label>
          <select className="hr-input" value={filterFrom} onChange={e => setFilterFrom(e.target.value)} style={{ width: '120px' }}>
            <option value="">—</option>
            {data.months.map(m => <option key={m} value={m}>{m}</option>)}
          </select>
          <label style={{ fontSize: '13px', color: 'var(--text-muted)' }}>To</label>
          <select className="hr-input" value={filterTo} onChange={e => setFilterTo(e.target.value)} style={{ width: '120px' }}>
            <option value="">—</option>
            {data.months.map(m => <option key={m} value={m}>{m}</option>)}
          </select>
          <div ref={employeeRef} style={{ position: 'relative' }}>
            <button className="hr-btn hr-btn-secondary" onClick={() => setEmployeeFilterOpen(o => !o)} style={{ fontSize: '13px' }}>
              Employees ({allEmployees.length - hiddenEmployees.size}/{allEmployees.length})
            </button>
            {employeeFilterOpen && (
              <div className="hr-dropdown-panel">
                <div style={{ display: 'flex', gap: '8px', marginBottom: '8px' }}>
                  <button className="hr-btn hr-btn-secondary" style={{ fontSize: '11px', padding: '2px 8px' }} onClick={() => setHiddenEmployees(new Set())}>All</button>
                  <button className="hr-btn hr-btn-secondary" style={{ fontSize: '11px', padding: '2px 8px' }} onClick={() => setHiddenEmployees(new Set(allEmployees))}>None</button>
                </div>
                {allEmployees.map(e => (
                  <label key={e} style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '12px', cursor: 'pointer', padding: '2px 0' }}>
                    <input type="checkbox" checked={!hiddenEmployees.has(e)} onChange={() => {
                      setHiddenEmployees(prev => {
                        const next = new Set(prev)
                        next.has(e) ? next.delete(e) : next.add(e)
                        return next
                      })
                    }} />
                    {e}
                  </label>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>

      <div className="hr-table-wrap">
        <table className="hr-table">
          <thead>
            <tr>
              <th className="hr-sortable-th hr-sticky-col" onClick={() => toggleSort('_employee')}>
                Employee {sortCol === '_employee' ? (sortDir === 'asc' ? '▲' : '▼') : '⇅'}
              </th>
              {filtered.months.map(m => (
                <th key={m} className="hr-sortable-th" onClick={() => toggleSort(m)} style={{ textAlign: 'right' }}>
                  {m} {sortCol === m ? (sortDir === 'asc' ? '▲' : '▼') : '⇅'}
                </th>
              ))}
              <th className="hr-sortable-th" onClick={() => toggleSort('_total')} style={{ textAlign: 'right' }}>
                Total {sortCol === '_total' ? (sortDir === 'asc' ? '▲' : '▼') : '⇅'}
              </th>
            </tr>
          </thead>
          <tbody>
            {sortedRows.map(row => (
              <tr key={row.employee}>
                <td className="hr-sticky-col">{row.employee}</td>
                {filtered.months.map(m => (
                  <td key={m} style={{ textAlign: 'right' }}>{fmt(row.months[m] || 0)}</td>
                ))}
                <td style={{ textAlign: 'right', fontWeight: 700 }}>{fmt(row.total)}</td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr style={{ fontWeight: 700 }}>
              <td className="hr-sticky-col">Total</td>
              {filtered.months.map(m => (
                <td key={m} style={{ textAlign: 'right' }}>{fmt(filtered.colTotals[m])}</td>
              ))}
              <td style={{ textAlign: 'right' }}>{fmt(filtered.grandTotal)}</td>
            </tr>
          </tfoot>
        </table>
      </div>
    </div>
  )
}
