import React, { useState, useEffect, useCallback, useMemo, useRef } from 'react'
import { startTogglSyncTask, getTogglSyncResult, getTogglTaskStatus, fetchEmployees, calculatePayrolls, savePayrolls, downloadCsv, importTimesheetsCsv } from './hrApi'
import type { TogglSyncResult, TogglTimeEntrySummary, Employee, CalculatePayrollsResult } from './types'
import { usePersistedState } from './usePersistedState'

interface MatchedRow extends TogglTimeEntrySummary {
  matchedEmployee: Employee | null
}

const MONTHS = [
  'January', 'February', 'March', 'April', 'May', 'June',
  'July', 'August', 'September', 'October', 'November', 'December',
]

export default function TogglSync() {
  const now = new Date()
  const [yearFrom, setYearFrom] = usePersistedState('ts-yearFrom', now.getFullYear())
  const [monthFrom, setMonthFrom] = usePersistedState('ts-monthFrom', now.getMonth() + 1)
  const [yearTo, setYearTo] = usePersistedState('ts-yearTo', now.getFullYear())
  const [monthTo, setMonthTo] = usePersistedState('ts-monthTo', now.getMonth() + 1)
  const [running, setRunning] = useState(false)
  const [logs, setLogs] = useState<string[]>([])
  const [taskDone, setTaskDone] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState<TogglSyncResult | null>(null)
  const [employees, setEmployees] = useState<Employee[]>([])
  const [payrolls, setPayrolls] = useState<CalculatePayrollsResult | null>(null)
  const [calcLoading, setCalcLoading] = useState(false)
  const [saveLoading, setSaveLoading] = useState(false)
  const [syncTaskId, setSyncTaskId] = useState<string | null>(null)
  const logEndRef = useRef<HTMLDivElement>(null)
  const pollRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const csvInputRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    fetchEmployees().then(setEmployees).catch(() => {})
  }, [])

  const stopPolling = useCallback(() => {
    if (pollRef.current) { clearTimeout(pollRef.current); pollRef.current = null }
  }, [])

  useEffect(() => () => stopPolling(), [stopPolling])

  useEffect(() => {
    const el = logEndRef.current?.parentElement
    if (el) el.scrollTop = el.scrollHeight
  }, [logs])

  const pollTask = useCallback((taskId: string) => {
    let logOffset = 0
    setLogs([])
    setTaskDone(false)

    const poll = async () => {
      try {
        const status = await getTogglTaskStatus(taskId, logOffset)
        if (status.logs.length > 0) {
          const newLines = status.logs.map(l => {
            const prefix = l.level === 'warn' ? '⚠ ' : l.level === 'error' ? '✗ ' : ''
            return `${prefix}${l.message}`
          })
          setLogs(prev => [...prev, ...newLines])
          logOffset = status.log_count
        }
        if (status.status !== 'running') {
          pollRef.current = null
          setRunning(false)
          setTaskDone(true)
          // Fetch the sync result data for the table
          if (status.status === 'done') {
            try {
              const syncResult = await getTogglSyncResult(taskId)
              setResult(syncResult)
            } catch { /* result may not exist for non-fetch tasks */ }
          }
          return
        }
      } catch {
        pollRef.current = null
        setRunning(false)
        setTaskDone(true)
        return
      }
      pollRef.current = setTimeout(poll, 1500)
    }
    pollRef.current = setTimeout(poll, 500)
  }, [])

  const handleSync = useCallback(async () => {
    setRunning(true)
    setError('')
    setLogs([])
    setResult(null)
    setPayrolls(null)
    setTaskDone(false)
    setSyncTaskId(null)
    try {
      const resp = await startTogglSyncTask(yearFrom, monthFrom, yearTo, monthTo)
      setSyncTaskId(resp.task_id)
      pollTask(resp.task_id)
    } catch (e: unknown) {
      setError((e as Error).message)
      setRunning(false)
    }
  }, [yearFrom, monthFrom, yearTo, monthTo, pollTask])

  const handleCalculate = useCallback(() => {
    setCalcLoading(true)
    setError('')
    calculatePayrolls(yearFrom, monthFrom, yearTo, monthTo)
      .then(setPayrolls)
      .catch(e => setError(e.message))
      .finally(() => setCalcLoading(false))
  }, [yearFrom, monthFrom, yearTo, monthTo])

  const handleSave = useCallback(() => {
    setSaveLoading(true)
    setError('')
    savePayrolls(yearFrom, monthFrom, yearTo, monthTo)
      .then(setPayrolls)
      .catch(e => setError(e.message))
      .finally(() => setSaveLoading(false))
  }, [yearFrom, monthFrom, yearTo, monthTo])

  const handleExportCsv = async () => {
    if (!syncTaskId) return
    const pad = (n: number) => String(n).padStart(2, '0')
    const filename = `toggl_timesheets_${yearFrom}${pad(monthFrom)}-${yearTo}${pad(monthTo)}.csv`
    try {
      await downloadCsv(`/hr/toggl/export-timesheets-csv/${syncTaskId}`, filename)
    } catch (err) {
      setError((err as Error).message)
    }
  }

  const handleImportCsv = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) return
    setError('')
    try {
      const resp = await importTimesheetsCsv(file)
      if (resp.year_from && resp.month_from) {
        setYearFrom(resp.year_from)
        setMonthFrom(resp.month_from)
      }
      if (resp.year_to && resp.month_to) {
        setYearTo(resp.year_to)
        setMonthTo(resp.month_to)
      }
      const from = resp.year_from && resp.month_from ? `${resp.year_from}-${String(resp.month_from).padStart(2, '0')}` : '?'
      const to = resp.year_to && resp.month_to ? `${resp.year_to}-${String(resp.month_to).padStart(2, '0')}` : '?'
      setLogs([`Imported ${resp.imported} records into DB (${from} → ${to}) — ready for Calculate Payrolls`])
      setTaskDone(true)
    } catch (err) {
      setError((err as Error).message)
    }
    if (csvInputRef.current) csvInputRef.current.value = ''
  }

  const emailMap = useMemo(() => {
    const map = new Map<string, Employee>()
    for (const emp of employees) {
      if (emp.email_work) map.set(emp.email_work.toLowerCase(), emp)
      if (emp.email_personal) {
        const key = emp.email_personal.toLowerCase()
        if (!map.has(key)) map.set(key, emp)
      }
    }
    return map
  }, [employees])

  const rows: MatchedRow[] = useMemo(() => {
    if (!result) return []
    return result.members.map(m => ({
      ...m,
      matchedEmployee: m.email ? emailMap.get(m.email.toLowerCase()) ?? null : null,
    }))
  }, [result, emailMap])

  const matchedCount = rows.filter(r => r.matchedEmployee).length
  const unmatchedCount = rows.filter(r => !r.matchedEmployee).length

  const companies = useMemo(() => {
    const set = new Set<string>()
    for (const r of rows) {
      for (const c of r.by_company) set.add(c.company)
    }
    return [...set].sort()
  }, [rows])

  const getCompanyHours = (row: MatchedRow, company: string, dpp: boolean) => {
    const c = row.by_company.find(b => b.company === company && b.dpp === dpp)
    return c ? c.total_hours : 0
  }

  const currentYear = new Date().getFullYear()
  const years = Array.from({ length: 5 }, (_, i) => currentYear - 2 + i)

  return (
    <div className="hr-page">
      <div className="hr-page-header">
        <h2>Timesheets Import</h2>
      </div>

      <div className="hr-filters">
        <label className="hr-filter-group">
          <span className="hr-filter-label">From</span>
          <select className="hr-select" value={monthFrom} onChange={e => setMonthFrom(Number(e.target.value))}>
            {MONTHS.map((name, i) => <option key={i + 1} value={i + 1}>{name}</option>)}
          </select>
        </label>
        <label className="hr-filter-group">
          <select className="hr-select" value={yearFrom} onChange={e => setYearFrom(Number(e.target.value))}>
            {years.map(y => <option key={y} value={y}>{y}</option>)}
          </select>
        </label>
        <label className="hr-filter-group">
          <span className="hr-filter-label">To</span>
          <select className="hr-select" value={monthTo} onChange={e => setMonthTo(Number(e.target.value))}>
            {MONTHS.map((name, i) => <option key={i + 1} value={i + 1}>{name}</option>)}
          </select>
        </label>
        <label className="hr-filter-group">
          <select className="hr-select" value={yearTo} onChange={e => setYearTo(Number(e.target.value))}>
            {years.map(y => <option key={y} value={y}>{y}</option>)}
          </select>
        </label>
        <div className="hr-step-buttons">
          <button className="hr-btn hr-btn-primary" onClick={handleSync} disabled={running}>
            {running ? 'Running...' : 'Fetch from Toggl'}
          </button>
          <span className="hr-step-arrow">&rarr;</span>
          <button className="hr-btn hr-btn-primary" onClick={handleCalculate} disabled={calcLoading}>
            {calcLoading ? 'Calculating...' : 'Calculate Payrolls'}
          </button>
          <span className="hr-step-arrow">&rarr;</span>
          <button className="hr-btn hr-btn-primary" onClick={handleSave} disabled={saveLoading || !payrolls}>
            {saveLoading ? 'Saving...' : 'Sync to DB'}
          </button>
        </div>
        <div className="hr-step-buttons">
          <button className="hr-btn hr-btn-secondary" onClick={handleExportCsv} disabled={!syncTaskId} style={{ fontSize: '12px' }}>
            Export CSV
          </button>
          <label className="hr-btn hr-btn-secondary" style={{ fontSize: '12px', cursor: 'pointer' }}>
            Import CSV
            <input ref={csvInputRef} type="file" accept=".csv" onChange={handleImportCsv} style={{ display: 'none' }} />
          </label>
        </div>
      </div>

      {error && <div className="hr-errors">{error}</div>}

      {logs.length > 0 && (
        <div style={{
          background: '#1E1E1E', color: '#EEEEEE', fontFamily: 'monospace', fontSize: 12,
          padding: 12, maxHeight: 300, overflowY: 'auto', marginBottom: 16,
          borderRadius: 6, border: '1px solid #444444',
        }}>
          {logs.map((line, i) => (
            <div key={i} style={{
              padding: '2px 0',
              color: line.startsWith('⚠') ? '#F5821F' : line.startsWith('✗') ? '#C83232' : '#EEEEEE',
            }}>{line}</div>
          ))}
          <div ref={logEndRef} />
          {taskDone && (
            <div style={{ marginTop: 8, paddingTop: 8, borderTop: '1px solid #444444' }}>
              <button
                onClick={() => { setLogs([]); setTaskDone(false) }}
                style={{
                  background: 'transparent', border: '1px solid #555555', color: '#AAAAAA',
                  padding: '4px 12px', cursor: 'pointer', fontSize: 11,
                }}>
                Close log
              </button>
            </div>
          )}
        </div>
      )}

      {result && (
        <>
          <div className="hr-sync-summary">
            {result.workspace_name} &middot; <strong>{result.total_hours} h</strong> total
          </div>

          <div className="hr-table-wrap">
            <table className="hr-table">
              <thead>
                <tr>
                  <th>Toggl Name</th>
                  <th>Email</th>
                  <th>HR Employee</th>
                  {companies.map(c => (
                    <th key={c} colSpan={2} style={{ textAlign: 'center' }}>{c}</th>
                  ))}
                  <th style={{ textAlign: 'right' }}>Total</th>
                  <th style={{ textAlign: 'right' }}>Entries</th>
                </tr>
                <tr>
                  <th colSpan={3}></th>
                  {companies.map(c => (
                    <React.Fragment key={c}>
                      <th style={{ textAlign: 'right', fontSize: '11px', fontWeight: 500 }}>B2B</th>
                      <th style={{ textAlign: 'right', fontSize: '11px', fontWeight: 500 }}>DPP</th>
                    </React.Fragment>
                  ))}
                  <th colSpan={2}></th>
                </tr>
              </thead>
              <tbody>
                {rows.map(r => (
                  <tr key={r.user_id}>
                    <td className="hr-td-name">{r.name ?? '—'}</td>
                    <td>{r.email ?? '—'}</td>
                    <td>
                      {r.matchedEmployee ? (
                        <span className="hr-match-ok">{r.matchedEmployee.first_name} {r.matchedEmployee.last_name}</span>
                      ) : (
                        <span className="hr-match-no">unmatched</span>
                      )}
                    </td>
                    {companies.map(c => (
                      <React.Fragment key={c}>
                        <td style={{ textAlign: 'right' }}>{getCompanyHours(r, c, false) || '—'}</td>
                        <td style={{ textAlign: 'right' }}>{getCompanyHours(r, c, true) || '—'}</td>
                      </React.Fragment>
                    ))}
                    <td style={{ textAlign: 'right' }}><strong>{r.total_hours}</strong></td>
                    <td style={{ textAlign: 'right' }}>{r.entries_count}</td>
                  </tr>
                ))}
                {rows.length === 0 && (
                  <tr>
                    <td colSpan={5 + companies.length * 2} className="hr-empty">No time entries for this period</td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>

          <div className="hr-sync-footer">
            <span className="hr-match-ok">{matchedCount} matched</span>
            {unmatchedCount > 0 && (
              <span className="hr-match-no">{unmatchedCount} unmatched</span>
            )}
            {result.quota_remaining != null && (
              <span className="hr-quota">
                API quota: {result.quota_remaining} remaining
                {result.quota_resets_in != null && ` (resets in ${Math.ceil(result.quota_resets_in / 60)} min)`}
              </span>
            )}
          </div>
        </>
      )}

      {payrolls && (
        <>
          <div className="hr-sync-summary" style={{ marginTop: '24px' }}>
            Payroll Calculation &middot; {MONTHS[payrolls.period_month - 1]} {payrolls.period_year} &middot; <strong>{payrolls.saved_count} saved</strong> to employee cards
          </div>

          <div className="hr-table-wrap">
            <table className="hr-table">
              <thead>
                <tr>
                  <th>Employee</th>
                  <th>Contract</th>
                  <th>Company</th>
                  <th style={{ textAlign: 'right' }}>Rate</th>
                  <th style={{ textAlign: 'right' }}>Hours</th>
                  <th style={{ textAlign: 'right' }}>Amount</th>
                </tr>
              </thead>
              <tbody>
                {payrolls.lines.map((l, i) => (
                  <tr key={i}>
                    <td className="hr-td-name">{l.employee_name}</td>
                    <td>{l.contract_type}</td>
                    <td>{l.company}</td>
                    <td style={{ textAlign: 'right' }}>
                      {l.hourly_rate != null ? `${l.hourly_rate} ${l.currency}/h` : <span className="hr-match-no">N/A</span>}
                    </td>
                    <td style={{ textAlign: 'right' }}>{l.hours}</td>
                    <td style={{ textAlign: 'right' }}>
                      <strong>{l.amount != null ? `${l.amount.toLocaleString()} ${l.currency}` : <span className="hr-match-no">N/A</span>}</strong>
                    </td>
                  </tr>
                ))}
                {payrolls.lines.length === 0 && (
                  <tr>
                    <td colSpan={6} className="hr-empty">No payroll lines calculated</td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  )
}
