import React, { useState, useEffect, useCallback, useRef } from 'react'
import { importProjectRevenue, fetchProjectRevenue } from './hrApi'
import type { ProjectRevenueData } from './hrApi'

const fmtCZK = (v: number) => v ? v.toLocaleString('cs-CZ', { maximumFractionDigits: 0 }) : '0'

export default function ProjectRevenueImport() {
  const [data, setData] = useState<ProjectRevenueData | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [importMsg, setImportMsg] = useState('')
  const csvInputRef = useRef<HTMLInputElement>(null)

  const loadData = useCallback(() => {
    setLoading(true)
    fetchProjectRevenue()
      .then(setData)
      .catch(e => setError(e.message))
      .finally(() => setLoading(false))
  }, [])

  useEffect(() => { loadData() }, [loadData])

  const handleImport = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) return
    setError('')
    setImportMsg('')
    try {
      const resp = await importProjectRevenue(file)
      setImportMsg(`Imported ${resp.imported} records`)
      loadData()
    } catch (err) {
      setError((err as Error).message)
    }
    if (csvInputRef.current) csvInputRef.current.value = ''
  }

  return (
    <div className="hr-page">
      <div className="hr-page-header">
        <h2>Revenue Import</h2>
      </div>

      <div className="hr-filters">
        <label className="hr-btn hr-btn-primary" style={{ cursor: 'pointer' }}>
          Import CSV
          <input ref={csvInputRef} type="file" accept=".csv" onChange={handleImport} style={{ display: 'none' }} />
        </label>
      </div>

      {error && <div className="hr-errors">{error}</div>}
      {importMsg && <div className="hr-import-success">{importMsg}</div>}

      {loading && !data && <p className="hr-hint">Loading...</p>}

      {data && data.rows.length > 0 && (
        <div className="hr-table-wrap">
          <table className="hr-table">
            <thead>
              <tr>
                <th className="hr-sticky-col">Project</th>
                {data.months.map(m => (
                  <th key={m} style={{ textAlign: 'right' }}>{m}</th>
                ))}
                <th style={{ textAlign: 'right' }}>Total</th>
              </tr>
            </thead>
            <tbody>
              {data.rows.map(row => (
                <tr key={row.project}>
                  <td className="hr-sticky-col">{row.project}</td>
                  {data.months.map(m => (
                    <td key={m} style={{ textAlign: 'right' }}>
                      {row.months[m] ? fmtCZK(row.months[m]) : ''}
                    </td>
                  ))}
                  <td style={{ textAlign: 'right', fontWeight: 700 }}>{fmtCZK(row.total)}</td>
                </tr>
              ))}
            </tbody>
            <tfoot>
              <tr style={{ fontWeight: 700 }}>
                <td className="hr-sticky-col">Total</td>
                {data.months.map(m => (
                  <td key={m} style={{ textAlign: 'right' }}>{fmtCZK(data.col_totals[m] || 0)}</td>
                ))}
                <td style={{ textAlign: 'right' }}>{fmtCZK(data.grand_total)}</td>
              </tr>
            </tfoot>
          </table>
        </div>
      )}

      {data && data.rows.length === 0 && !loading && (
        <p className="hr-empty">No revenue data. Import a CSV file.</p>
      )}
    </div>
  )
}
