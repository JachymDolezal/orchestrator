import { useState, useEffect, useCallback, useMemo } from 'react'
import { useNavigate } from 'react-router-dom'
import { useHR } from './HRContext'
import { fetchEmployees, deleteAllEmployees } from './hrApi'
import CsvImport from './CsvImport'
import type { Employee, EmployeeStatus, ContractType } from './types'
import { usePersistedState } from './usePersistedState'

type SortKey = 'name' | 'position' | 'department' | 'contract_types' | 'hire_date' | 'status'
type SortDir = 'asc' | 'desc'

const statusLabels: Record<EmployeeStatus, string> = {
  'Probation': 'Probation',
  'Employed': 'Employed',
  'Suspended': 'Suspended',
  'Dismissed': 'Dismissed',
  'Resigned': 'Resigned',
}

const statusColors: Record<EmployeeStatus, string> = {
  'Probation': '#F5821F',
  'Employed': '#1E8A4A',
  'Suspended': '#2E7DC8',
  'Dismissed': '#C83232',
  'Resigned': '#9B59B6',
}

const contractTypeLabels: Record<string, string> = {
  HPP: 'HPP',
  DPP: 'DPP',
  'DPČ': 'DPČ',
  B2B: 'B2B',
  INTERNSHIP: 'Internship',
}

export default function EmployeeList() {
  const navigate = useNavigate()
  const { role, currentEmployeeId } = useHR()
  const [search, setSearch] = usePersistedState('el-search', '')
  const [statusFilter, setStatusFilter] = usePersistedState<EmployeeStatus | ''>('el-status', '')
  const [positionFilter, setPositionFilter] = usePersistedState('el-position', '')
  const [departmentFilter, setDepartmentFilter] = usePersistedState('el-department', '')
  const [contractFilter, setContractFilter] = usePersistedState<ContractType | ''>('el-contract', '')
  const [employees, setEmployees] = useState<Employee[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [showImport, setShowImport] = useState(false)
  const [sortKey, setSortKey] = usePersistedState<SortKey>('el-sortKey', 'name')
  const [sortDir, setSortDir] = usePersistedState<SortDir>('el-sortDir', 'asc')

  const toggleSort = (key: SortKey) => {
    if (sortKey === key) {
      setSortDir(d => d === 'asc' ? 'desc' : 'asc')
    } else {
      setSortKey(key)
      setSortDir('asc')
    }
  }

  const loadEmployees = useCallback(() => {
    setLoading(true)
    setError('')
    fetchEmployees()
      .then(setEmployees)
      .catch(err => setError(err.message))
      .finally(() => setLoading(false))
  }, [])

  useEffect(() => { loadEmployees() }, [loadEmployees])

  const visibleEmployees = role === 'employee'
    ? employees.filter(e => e.employee_id === currentEmployeeId)
    : employees

  const positions = useMemo(() =>
    [...new Set(visibleEmployees.map(e => e.position).filter(Boolean))].sort(),
    [visibleEmployees]
  )
  const departments = useMemo(() =>
    [...new Set(visibleEmployees.map(e => e.department).filter(Boolean))].sort(),
    [visibleEmployees]
  )

  const filtered = visibleEmployees.filter(e => {
    const matchesSearch = search === '' ||
      `${e.first_name} ${e.last_name}`.toLowerCase().includes(search.toLowerCase())
    const matchesStatus = statusFilter === '' || e.status === statusFilter
    const matchesPosition = positionFilter === '' || e.position === positionFilter
    const matchesDept = departmentFilter === '' || e.department === departmentFilter
    const matchesContract = contractFilter === '' || (e.contract_types ?? []).includes(contractFilter)
    return matchesSearch && matchesStatus && matchesPosition && matchesDept && matchesContract
  })

  const sorted = useMemo(() => {
    const getValue = (e: Employee): string => {
      switch (sortKey) {
        case 'name': return `${e.first_name} ${e.last_name}`.toLowerCase()
        case 'position': return (e.position ?? '').toLowerCase()
        case 'department': return (e.department ?? '').toLowerCase()
        case 'contract_types': return (e.contract_types ?? []).join(', ').toLowerCase()
        case 'hire_date': return e.hire_date ?? ''
        case 'status': return (statusLabels[e.status] ?? '').toLowerCase()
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
        <h2>Employees</h2>
        {role === 'hr_admin' && (
          <div style={{ display: 'flex', gap: '10px' }}>
            <button className="hr-btn" style={{ color: 'var(--danger)', borderColor: 'var(--danger)' }} onClick={async () => {
              if (confirm('Delete all employees?')) {
                await deleteAllEmployees()
                loadEmployees()
              }
            }}>
              Delete All
            </button>
            <button className="hr-btn" onClick={() => setShowImport(!showImport)}>
              Import CSV
            </button>
            <button className="hr-btn-primary" onClick={() => navigate('/hr/new')}>
              + New Employee
            </button>
          </div>
        )}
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
          value={positionFilter}
          onChange={e => setPositionFilter(e.target.value)}
          className="hr-select"
        >
          <option value="">All Positions</option>
          {positions.map(p => <option key={p} value={p}>{p}</option>)}
        </select>
        <select
          value={departmentFilter}
          onChange={e => setDepartmentFilter(e.target.value)}
          className="hr-select"
        >
          <option value="">All Departments</option>
          {departments.map(d => <option key={d} value={d}>{d}</option>)}
        </select>
        <select
          value={contractFilter}
          onChange={e => setContractFilter(e.target.value as ContractType | '')}
          className="hr-select"
        >
          <option value="">All Contract Types</option>
          <option value="HPP">HPP</option>
          <option value="DPP">DPP</option>
          <option value="DPČ">DPČ</option>
          <option value="B2B">B2B</option>
        </select>
        <select
          value={statusFilter}
          onChange={e => setStatusFilter(e.target.value as EmployeeStatus | '')}
          className="hr-select"
        >
          <option value="">All Statuses</option>
          {Object.entries(statusLabels).map(([val, label]) => (
            <option key={val} value={val}>{label}</option>
          ))}
        </select>
      </div>

      {showImport && role === 'hr_admin' && (
        <CsvImport onDone={loadEmployees} />
      )}

      {loading && <p className="hr-hint">Loading...</p>}
      {error && <p className="hr-errors"><span>{error}</span></p>}

      {!loading && (
        <div className="hr-table-wrap">
          <table className="hr-table">
            <thead>
              <tr>
                <th className="hr-th-sortable" onClick={() => toggleSort('name')}>Name<SortArrow col="name" /></th>
                <th className="hr-th-sortable" onClick={() => toggleSort('position')}>Position<SortArrow col="position" /></th>
                <th className="hr-th-sortable" onClick={() => toggleSort('department')}>Department<SortArrow col="department" /></th>
                <th className="hr-th-sortable" onClick={() => toggleSort('contract_types')}>Contract Type<SortArrow col="contract_types" /></th>
                <th className="hr-th-sortable" onClick={() => toggleSort('hire_date')}>Hire Date<SortArrow col="hire_date" /></th>
                <th className="hr-th-sortable" onClick={() => toggleSort('status')}>Status<SortArrow col="status" /></th>
              </tr>
            </thead>
            <tbody>
              {sorted.map(e => (
                <tr
                  key={e.employee_id}
                  className="hr-table-row-clickable"
                  onClick={() => navigate(`/hr/employee/${e.employee_id}`)}
                >
                  <td className="hr-td-name">{e.first_name} {e.last_name}</td>
                  <td>{e.position}</td>
                  <td>{e.department}</td>
                  <td>{(e.contract_types ?? []).length > 0 ? e.contract_types!.map(ct => contractTypeLabels[ct] || ct).join(', ') : '—'}</td>
                  <td>{e.hire_date ? new Date(e.hire_date).toLocaleDateString('cs-CZ') : '—'}</td>
                  <td>
                    <span
                      className="hr-status-badge"
                      style={{ color: statusColors[e.status], borderColor: statusColors[e.status] }}
                    >
                      {statusLabels[e.status]}
                    </span>
                  </td>
                </tr>
              ))}
              {filtered.length === 0 && (
                <tr>
                  <td colSpan={6} className="hr-empty">No employees found</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
