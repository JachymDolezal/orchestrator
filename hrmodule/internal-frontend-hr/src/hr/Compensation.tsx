import { useState, useEffect, useCallback, useMemo } from 'react'
import { useNavigate } from 'react-router-dom'
import { fetchCompensation } from './hrApi'
import type { CompensationItem, ContractType } from './types'
import { usePersistedState } from './usePersistedState'

type SortKey = 'name' | 'department' | 'position' | 'contract_type' | 'rate'
type SortDir = 'asc' | 'desc'

function getRateDisplay(item: CompensationItem): string {
  const parts: string[] = []
  const cur = item.rate_currency || 'CZK'
  if (item.monthly_rate != null) {
    parts.push(`${Number(item.monthly_rate).toLocaleString('cs-CZ')} ${cur}/mo`)
  }
  if (item.hourly_rate != null) {
    parts.push(`${Number(item.hourly_rate).toLocaleString('cs-CZ')} ${cur}/hr`)
  }
  return parts.length > 0 ? parts.join(' + ') : '—'
}

export default function Compensation() {
  const navigate = useNavigate()
  const [items, setItems] = useState<CompensationItem[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [search, setSearch] = usePersistedState('comp-search', '')
  const [deptFilter, setDeptFilter] = usePersistedState('comp-dept', '')
  const [typeFilter, setTypeFilter] = usePersistedState<ContractType | ''>('comp-type', '')
  const [sortKey, setSortKey] = usePersistedState<SortKey>('comp-sortKey', 'name')
  const [sortDir, setSortDir] = usePersistedState<SortDir>('comp-sortDir', 'asc')

  const loadData = useCallback(() => {
    setLoading(true)
    setError('')
    fetchCompensation()
      .then(setItems)
      .catch(err => setError(err.message))
      .finally(() => setLoading(false))
  }, [])

  useEffect(() => { loadData() }, [loadData])

  const departments = useMemo(() =>
    [...new Set(items.map(i => i.department).filter(Boolean))].sort(),
    [items]
  )

  const toggleSort = (key: SortKey) => {
    if (sortKey === key) {
      setSortDir(d => d === 'asc' ? 'desc' : 'asc')
    } else {
      setSortKey(key)
      setSortDir('asc')
    }
  }

  const filtered = items.filter(i => {
    const matchesSearch = search === '' ||
      `${i.first_name} ${i.last_name}`.toLowerCase().includes(search.toLowerCase())
    const matchesDept = deptFilter === '' || i.department === deptFilter
    const matchesType = typeFilter === '' || i.contract_type === typeFilter
    return matchesSearch && matchesDept && matchesType
  })

  const sorted = useMemo(() => {
    const getValue = (i: CompensationItem): string | number => {
      switch (sortKey) {
        case 'name': return `${i.first_name} ${i.last_name}`.toLowerCase()
        case 'department': return (i.department ?? '').toLowerCase()
        case 'position': return (i.position ?? '').toLowerCase()
        case 'contract_type': return (i.contract_type ?? '').toLowerCase()
        case 'rate': return i.monthly_rate ?? i.hourly_rate ?? 0
      }
    }
    return [...filtered].sort((a, b) => {
      const va = getValue(a)
      const vb = getValue(b)
      const cmp = va < vb ? -1 : va > vb ? 1 : 0
      return sortDir === 'asc' ? cmp : -cmp
    })
  }, [filtered, sortKey, sortDir])

  const SortArrow = ({ col }: { col: SortKey }) => {
    const active = sortKey === col
    return (
      <span className={`hr-sort-arrow${active ? ' hr-sort-arrow-active' : ''}`}>
        {active ? (sortDir === 'asc' ? ' \u25B2' : ' \u25BC') : ' \u25B4'}
      </span>
    )
  }

  return (
    <div className="hr-page">
      <div className="hr-page-header">
        <h2>Compensation</h2>
      </div>

      <div className="hr-filters">
        <input
          type="text"
          placeholder="Search by name..."
          value={search}
          onChange={e => setSearch(e.target.value)}
          className="hr-input"
        />
        <select
          value={deptFilter}
          onChange={e => setDeptFilter(e.target.value)}
          className="hr-select"
        >
          <option value="">All Departments</option>
          {departments.map(d => <option key={d} value={d}>{d}</option>)}
        </select>
        <select
          value={typeFilter}
          onChange={e => setTypeFilter(e.target.value as ContractType | '')}
          className="hr-select"
        >
          <option value="">All Contract Types</option>
          <option value="HPP">HPP</option>
          <option value="DPP">DPP</option>
          <option value="DPČ">DPČ</option>
          <option value="B2B">B2B</option>
        </select>
      </div>

      {loading && <p className="hr-hint">Loading...</p>}
      {error && <p className="hr-errors"><span>{error}</span></p>}

      {!loading && (
        <div className="hr-table-wrap">
          <table className="hr-table">
            <thead>
              <tr>
                <th className="hr-th-sortable" onClick={() => toggleSort('name')}>Name<SortArrow col="name" /></th>
                <th className="hr-th-sortable" onClick={() => toggleSort('department')}>Department<SortArrow col="department" /></th>
                <th className="hr-th-sortable" onClick={() => toggleSort('position')}>Position<SortArrow col="position" /></th>
                <th className="hr-th-sortable" onClick={() => toggleSort('contract_type')}>Contract Type<SortArrow col="contract_type" /></th>
                <th className="hr-th-sortable" onClick={() => toggleSort('rate')}>Rate<SortArrow col="rate" /></th>
              </tr>
            </thead>
            <tbody>
              {sorted.map(i => (
                <tr
                  key={`${i.employee_id}-${i.contract_id}`}
                  className="hr-table-row-clickable"
                  onClick={() => navigate(`/hr/employee/${i.employee_id}`)}
                >
                  <td className="hr-td-name">{i.first_name} {i.last_name}</td>
                  <td>{i.department || '—'}</td>
                  <td>{i.position || '—'}</td>
                  <td>{i.contract_type === 'DPP' && i.employer ? `DPP/${i.employer}` : (i.contract_type || '—')}</td>
                  <td>{getRateDisplay(i)}</td>
                </tr>
              ))}
              {sorted.length === 0 && (
                <tr>
                  <td colSpan={5} className="hr-empty">No compensation records found</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
