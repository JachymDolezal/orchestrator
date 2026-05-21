import React, { useState, useEffect, useCallback, useMemo, useRef } from 'react'
import { startTogglProjectsTask, getTogglTaskStatus, fetchEmployees, downloadCsv, importProjectsCsv } from './hrApi'
import { backend } from '../api'
import type { Employee } from './types'
import { usePersistedState } from './usePersistedState'

const MONTHS = [
  'January', 'February', 'March', 'April', 'May', 'June',
  'July', 'August', 'September', 'October', 'November', 'December',
]

export default function TogglProjects() {
  const now = new Date()
  const [yearFrom, setYearFrom] = usePersistedState('tp-yearFrom', now.getFullYear())
  const [monthFrom, setMonthFrom] = usePersistedState('tp-monthFrom', now.getMonth() + 1)
  const [yearTo, setYearTo] = usePersistedState('tp-yearTo', now.getFullYear())
  const [monthTo, setMonthTo] = usePersistedState('tp-monthTo', now.getMonth() + 1)
  const [running, setRunning] = useState(false)
  const [logs, setLogs] = useState<string[]>([])
  const [taskDone, setTaskDone] = useState(false)
  const [error, setError] = useState('')
  const [employees, setEmployees] = useState<Employee[]>([])
  const [summary, setSummary] = useState<{ name: string; project: string; hours: number }[] | null>(null)
  const logEndRef = useRef<HTMLDivElement>(null)
  const pollRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const csvInputRef = useRef<HTMLInputElement>(null)
  const [taskId, setTaskId] = useState<string | null>(null)

  useEffect(() => {
    fetchEmployees().then(setEmployees).catch(() => {})
  }, [])

  const stopPolling = useCallback(() => {
    if (pollRef.current) {
      clearTimeout(pollRef.current)
      pollRef.current = null
    }
  }, [])

  useEffect(() => () => stopPolling(), [stopPolling])

  // Auto-scroll log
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
          // Load summary from DB
          try {
            const s = await backend.get<{ rows: { name: string; project: string; hours: number }[] }>('/hr/project-hours-summary')
            setSummary(s.rows)
          } catch { /* ignore */ }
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

  const handleStart = useCallback(async (save: boolean) => {
    setRunning(true)
    setError('')
    setLogs([])
    setTaskDone(false)
    setTaskId(null)
    try {
      const resp = await startTogglProjectsTask(yearFrom, monthFrom, yearTo, monthTo, save)
      setTaskId(resp.task_id)
      pollTask(resp.task_id)
    } catch (e: unknown) {
      setError((e as Error).message)
      setRunning(false)
    }
  }, [yearFrom, monthFrom, yearTo, monthTo, pollTask])

  const handleExportCsv = async () => {
    const pad = (n: number) => String(n).padStart(2, '0')
    const filename = `toggl_projects_${yearFrom}${pad(monthFrom)}-${yearTo}${pad(monthTo)}.csv`
    try {
      await downloadCsv('/hr/toggl/export-projects-csv', filename)
    } catch (err) {
      setError((err as Error).message)
    }
  }

  const handleImportCsv = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) return
    setError('')
    try {
      const resp = await importProjectsCsv(file)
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
      setLogs([`Imported ${resp.imported} records into DB (${from} → ${to})`])
      setTaskDone(true)
    } catch (err) {
      setError((err as Error).message)
    }
    if (csvInputRef.current) csvInputRef.current.value = ''
  }

  const currentYear = new Date().getFullYear()
  const years = Array.from({ length: 5 }, (_, i) => currentYear - 2 + i)

  return (
    <div className="hr-page">
      <div className="hr-page-header">
        <h2>Projects Import</h2>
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
          <button className="hr-btn hr-btn-primary" onClick={() => handleStart(false)} disabled={running}>
            {running ? 'Running...' : 'Fetch from Toggl'}
          </button>
          <span className="hr-step-arrow">&rarr;</span>
          <button className="hr-btn hr-btn-primary" onClick={() => handleStart(true)} disabled={running}>
            {running ? 'Running...' : 'Sync to DB'}
          </button>
        </div>
        <div className="hr-step-buttons">
          <button className="hr-btn hr-btn-secondary" onClick={handleExportCsv} style={{ fontSize: '12px' }}>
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
      {/* Summary table */}
      {summary && summary.length > 0 && (
        <>
          <div className="hr-sync-summary" style={{ marginTop: '16px' }}>
            {summary.length} records in DB
          </div>
          <div className="hr-table-wrap">
            <table className="hr-table">
              <thead>
                <tr>
                  <th>Employee</th>
                  <th>Project</th>
                  <th style={{ textAlign: 'right' }}>Total Hours</th>
                </tr>
              </thead>
              <tbody>
                {summary.map((r, i) => (
                  <tr key={i}>
                    <td className="hr-td-name">{r.name}</td>
                    <td>{r.project}</td>
                    <td style={{ textAlign: 'right' }}>{r.hours}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  )
}
