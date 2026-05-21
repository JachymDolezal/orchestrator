import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { fetchEmployees, fetchDocuments, fetchPayroll, fetchDashboardKPIs } from './hrApi'
import type { Employee, EmployeeDocument, PayrollRecord } from './types'
import type { DashboardKPIs } from './hrApi'

interface PayrollMonthStats {
  year: number
  month: number
  count: number
  totalGross: number
  totalNet: number
  totalTax: number
  totalSpEmployee: number
  totalSpEmployer: number
  totalZpEmployee: number
  totalZpEmployer: number
  totalCost: number // gross + SP employer + ZP employer
}

interface Stats {
  total: number
  active: number
  probation: number
  terminated: number
  byDepartment: Record<string, number>
  byType: Record<string, number>
  recentHires: Employee[]
  expiringDocs: { emp: Employee; doc: EmployeeDocument }[]
  payrollMonths: PayrollMonthStats[]
  currentMonthPayroll: PayrollMonthStats | null
}

function computeStats(
  employees: Employee[],
  allDocs: { empId: string; docs: EmployeeDocument[] }[],
  allPayroll: PayrollRecord[],
): Stats {
  const now = new Date()
  const in30days = new Date(now.getTime() + 30 * 24 * 60 * 60 * 1000)
  const thirtyDaysAgo = new Date(now.getTime() - 30 * 24 * 60 * 60 * 1000)

  const byDepartment: Record<string, number> = {}
  const byType: Record<string, number> = {}
  let active = 0, probation = 0, terminated = 0

  for (const e of employees) {
    if (e.status === 'Employed') active++
    else if (e.status === 'Probation') probation++
    else if (e.status === 'Dismissed' || e.status === 'Resigned') terminated++
    const dept = e.department || 'N/A'
    byDepartment[dept] = (byDepartment[dept] || 0) + 1
    const ctypes = e.contract_types ?? []
    if (ctypes.length === 0) {
      byType['N/A'] = (byType['N/A'] || 0) + 1
    } else {
      for (const ct of ctypes) byType[ct] = (byType[ct] || 0) + 1
    }
  }

  const recentHires = employees
    .filter(e => e.hire_date && new Date(e.hire_date) >= thirtyDaysAgo && e.status !== 'Dismissed' && e.status !== 'Resigned')
    .sort((a, b) => new Date(b.hire_date!).getTime() - new Date(a.hire_date!).getTime())
    .slice(0, 5)

  const expiringDocs: { emp: Employee; doc: EmployeeDocument }[] = []
  for (const { empId, docs } of allDocs) {
    const emp = employees.find(e => e.employee_id === empId)
    if (!emp) continue
    for (const doc of docs) {
      if (doc.expiry_date) {
        const exp = new Date(doc.expiry_date)
        if (exp <= in30days && exp >= now) {
          expiringDocs.push({ emp, doc })
        }
      }
    }
  }

  // Payroll by month
  const monthMap = new Map<string, PayrollRecord[]>()
  for (const p of allPayroll) {
    const key = `${p.period_year}-${p.period_month}`
    if (!monthMap.has(key)) monthMap.set(key, [])
    monthMap.get(key)!.push(p)
  }

  const payrollMonths: PayrollMonthStats[] = []
  for (const [, records] of monthMap) {
    const first = records[0]
    const s: PayrollMonthStats = {
      year: first.period_year, month: first.period_month,
      count: records.length,
      totalGross: 0, totalNet: 0, totalTax: 0,
      totalSpEmployee: 0, totalSpEmployer: 0,
      totalZpEmployee: 0, totalZpEmployer: 0,
      totalCost: 0,
    }
    for (const r of records) {
      s.totalGross += Number(r.gross_salary)
      s.totalNet += Number(r.net_salary)
      s.totalTax += Number(r.tax_deducted)
      s.totalSpEmployee += Number(r.social_insurance_employee)
      s.totalSpEmployer += Number(r.social_insurance_employer)
      s.totalZpEmployee += Number(r.health_insurance_employee)
      s.totalZpEmployer += Number(r.health_insurance_employer)
    }
    s.totalCost = s.totalGross + s.totalSpEmployer + s.totalZpEmployer
    payrollMonths.push(s)
  }
  payrollMonths.sort((a, b) => b.year - a.year || b.month - a.month)

  const currentMonthPayroll = payrollMonths.find(
    p => p.year === now.getFullYear() && p.month === now.getMonth() + 1
  ) || payrollMonths[0] || null

  return {
    total: employees.length,
    active, probation, terminated,
    byDepartment, byType,
    recentHires, expiringDocs,
    payrollMonths, currentMonthPayroll,
  }
}

const typeLabels: Record<string, string> = {
  HPP: 'HPP', DPP: 'DPP', B2B: 'B2B',
}

const docTypeLabels: Record<string, string> = {
  smlouva: 'Contract', dodatek: 'Amendment', vyplatni_paska: 'Pay Slip',
  potvrzeni_prijmu: 'Income Confirmation', bozp_souhlas: 'Health & Safety', gdpr_souhlas: 'GDPR',
  zaporny_list: 'Employment Record', doklad_totoznosti: 'ID Document', jine: 'Other',
}

const monthNames = ['', 'January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']

const fmt = (n: number) => Math.round(n).toLocaleString('cs-CZ')

export default function HRDashboard() {
  const navigate = useNavigate()
  const [stats, setStats] = useState<Stats | null>(null)
  const [kpis, setKpis] = useState<DashboardKPIs | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    (async () => {
      try {
        const employees = await fetchEmployees()
        const [allDocs, allPayrollNested] = await Promise.all([
          Promise.all(employees.map(async e => ({
            empId: e.employee_id,
            docs: await fetchDocuments(e.employee_id),
          }))),
          Promise.all(employees.map(e => fetchPayroll(e.employee_id))),
        ])
        const allPayroll = allPayrollNested.flat()
        setStats(computeStats(employees, allDocs, allPayroll))
        fetchDashboardKPIs().then(setKpis).catch(() => {})
      } catch {
        setStats(null)
      } finally {
        setLoading(false)
      }
    })()
  }, [])

  if (loading) return <div className="hr-page"><p className="hr-hint">Loading...</p></div>
  if (!stats) return <div className="hr-page"><p className="hr-empty">Failed to load data</p></div>

  const cp = stats.currentMonthPayroll

  return (
    <div className="hr-page">
      <div className="hr-page-header">
        <h2>Dashboard</h2>
      </div>

      {/* ── Project & Financial KPIs (previous month) ── */}
      {kpis && (<>
        <div className="hr-dash-section">
          <h3>Projects & Financials — Previous Month</h3>
          <div className="hr-dash-metrics" style={{ marginTop: '12px' }}>
            <div className="hr-dash-card">
              <span className="hr-dash-number">{kpis.projects.total_hours}</span>
              <span className="hr-dash-label">Total Hours</span>
            </div>
            <div className="hr-dash-card">
              <span className="hr-dash-number">{kpis.projects.active_projects}</span>
              <span className="hr-dash-label">Active Projects</span>
            </div>
            <div className="hr-dash-card">
              <span className="hr-dash-number">{kpis.people.active_contracts}</span>
              <span className="hr-dash-label">Contracts ({kpis.people.b2b_count} B2B / {kpis.people.dpp_count} DPP)</span>
            </div>
            <div className="hr-dash-card">
              <span className="hr-dash-number">{fmt(kpis.people.avg_rate)}</span>
              <span className="hr-dash-label">Avg Rate (CZK/h)</span>
            </div>
          </div>
          <div className="hr-dash-metrics" style={{ marginTop: '12px' }}>
            <div className="hr-dash-card">
              <span className="hr-dash-number" style={{ color: '#1E8A4A' }}>{fmt(kpis.financials.revenue)}</span>
              <span className="hr-dash-label">Revenue (CZK)</span>
            </div>
            <div className="hr-dash-card">
              <span className="hr-dash-number" style={{ color: '#F5821F' }}>{fmt(kpis.financials.cost)}</span>
              <span className="hr-dash-label">Cost (CZK)</span>
            </div>
            <div className="hr-dash-card">
              <span className="hr-dash-number" style={{ color: kpis.financials.profit >= 0 ? '#1E8A4A' : '#C83232' }}>{fmt(kpis.financials.profit)}</span>
              <span className="hr-dash-label">Profit (CZK)</span>
            </div>
            <div className="hr-dash-card">
              <span className="hr-dash-number" style={{ color: kpis.financials.margin != null && kpis.financials.margin >= 0 ? '#1E8A4A' : '#C83232' }}>{kpis.financials.margin != null ? `${kpis.financials.margin}%` : 'N/A'}</span>
              <span className="hr-dash-label">Margin</span>
            </div>
          </div>
        </div>

        {/* YTD */}
        <div className="hr-dash-section" style={{ marginTop: '24px' }}>
          <h3>Year-to-Date {kpis.ytd.year}</h3>
          <div className="hr-dash-metrics" style={{ marginTop: '12px' }}>
            <div className="hr-dash-card">
              <span className="hr-dash-number">{kpis.ytd.hours}</span>
              <span className="hr-dash-label">Total Hours</span>
            </div>
            <div className="hr-dash-card">
              <span className="hr-dash-number" style={{ color: '#1E8A4A' }}>{fmt(kpis.ytd.revenue)}</span>
              <span className="hr-dash-label">Revenue (CZK)</span>
            </div>
            <div className="hr-dash-card">
              <span className="hr-dash-number" style={{ color: '#F5821F' }}>{fmt(kpis.ytd.cost)}</span>
              <span className="hr-dash-label">Cost (CZK)</span>
            </div>
            <div className="hr-dash-card">
              <span className="hr-dash-number" style={{ color: kpis.ytd.profit >= 0 ? '#1E8A4A' : '#C83232' }}>{fmt(kpis.ytd.profit)}</span>
              <span className="hr-dash-label">Profit (CZK)</span>
            </div>
            <div className="hr-dash-card">
              <span className="hr-dash-number" style={{ color: kpis.ytd.margin != null && kpis.ytd.margin >= 0 ? '#1E8A4A' : '#C83232' }}>{kpis.ytd.margin != null ? `${kpis.ytd.margin}%` : 'N/A'}</span>
              <span className="hr-dash-label">Margin</span>
            </div>
          </div>
        </div>

        {/* Revenue vs Cost chart */}
        <div className="hr-dash-section" style={{ marginTop: '24px' }}>
          <h3>Revenue vs Cost (Last 6 Months)</h3>
          <svg viewBox="0 0 600 200" style={{ width: '100%', maxWidth: '600px', height: 'auto', marginTop: '12px' }}>
            {(() => {
              const d = kpis.rev_cost_chart
              const n = d.months.length
              const max = Math.max(...d.revenue, ...d.cost, 1)
              const barW = 30
              const gap = (560 / n - barW * 2) / 3
              const padL = 20, padB = 30
              return <>
                {d.months.map((m, i) => {
                  const x = padL + i * (560 / n)
                  const rH = (d.revenue[i] / max) * 150
                  const cH = (d.cost[i] / max) * 150
                  return <g key={m}>
                    <rect x={x + gap} y={170 - padB - rH} width={barW} height={rH} fill="#4CAF50" fillOpacity="0.8" rx="2" />
                    <rect x={x + gap + barW + 2} y={170 - padB - cH} width={barW} height={cH} fill="#F5821F" fillOpacity="0.8" rx="2" />
                    <text x={x + gap + barW} y={185} textAnchor="middle" fontSize="9" fill="var(--text-muted)">{m}</text>
                  </g>
                })}
                <line x1={padL} x2={580} y1={170 - padB} y2={170 - padB} stroke="var(--border)" strokeWidth="0.5" />
              </>
            })()}
          </svg>
          <div className="hr-pie-legend" style={{ marginTop: '8px' }}>
            <div className="hr-pie-legend-item" style={{ marginRight: '16px' }}><span className="hr-pie-swatch" style={{ background: '#4CAF50' }} /><span>Revenue</span></div>
            <div className="hr-pie-legend-item"><span className="hr-pie-swatch" style={{ background: '#F5821F' }} /><span>Cost</span></div>
          </div>
        </div>

        {/* Project Mix + Top 5 Profit side by side */}
        <div style={{ display: 'flex', gap: '24px', marginTop: '24px', flexWrap: 'wrap' }}>
          {kpis.project_mix.length > 0 && (
            <div className="hr-dash-section" style={{ flex: '1', minWidth: '280px' }}>
              <h3>Project Mix (Previous Month)</h3>
              <div style={{ display: 'flex', alignItems: 'flex-start', gap: '16px', marginTop: '12px' }}>
                <svg viewBox="-1.2 -1.2 2.4 2.4" style={{ width: '160px', height: '160px', transform: 'rotate(-90deg)' }}>
                  {(() => {
                    const total = kpis.project_mix.reduce((s, p) => s + p.hours, 0)
                    const colors = ['#F5821F', '#2196F3', '#4CAF50', '#FF5722', '#9C27B0', '#00BCD4', '#FF9800', '#E91E63']
                    let cum = 0
                    return kpis.project_mix.map((p, i) => {
                      const pct = p.hours / total
                      const angle = pct * 2 * Math.PI
                      const x1 = Math.cos(cum), y1 = Math.sin(cum)
                      const x2 = Math.cos(cum + angle), y2 = Math.sin(cum + angle)
                      const large = angle > Math.PI ? 1 : 0
                      const d = `M0,0 L${x1},${y1} A1,1 0 ${large},1 ${x2},${y2} Z`
                      cum += angle
                      return <path key={i} d={d} fill={colors[i % colors.length]} />
                    })
                  })()}
                </svg>
                <div className="hr-pie-legend">
                  {kpis.project_mix.map((p, i) => {
                    const colors = ['#F5821F', '#2196F3', '#4CAF50', '#FF5722', '#9C27B0', '#00BCD4', '#FF9800', '#E91E63']
                    return <div key={i} className="hr-pie-legend-item">
                      <span className="hr-pie-swatch" style={{ background: colors[i % colors.length] }} />
                      <span>{p.project}</span>
                      <span className="hr-pie-value">{p.hours}h</span>
                    </div>
                  })}
                </div>
              </div>
            </div>
          )}

          {kpis.top_profit.length > 0 && (
            <div className="hr-dash-section" style={{ flex: '1', minWidth: '280px' }}>
              <h3>Top 5 Projects by Profit</h3>
              <svg viewBox="0 0 400 180" style={{ width: '100%', maxWidth: '400px', height: 'auto', marginTop: '12px' }}>
                {(() => {
                  const max = Math.max(...kpis.top_profit.map(p => Math.abs(p.profit)), 1)
                  const padL = 120
                  return kpis.top_profit.map((p, i) => {
                    const w = (p.profit / max) * (400 - padL - 10)
                    const y = i * 34 + 5
                    return <g key={i}>
                      <text x={padL - 6} y={y + 16} textAnchor="end" fontSize="11" fill="var(--text)">{p.label}</text>
                      <rect x={padL} y={y + 2} width={Math.max(Math.abs(w), 2)} height={22} rx="3" fill={p.profit >= 0 ? '#4CAF50' : '#C83232'} fillOpacity="0.8" />
                      <text x={padL + Math.abs(w) + 6} y={y + 16} fontSize="10" fill="var(--text-muted)">{fmt(p.profit)}</text>
                    </g>
                  })
                })()}
              </svg>
            </div>
          )}
        </div>

        {/* Team Utilization */}
        {kpis.team_util.length > 0 && (
          <div className="hr-dash-section" style={{ marginTop: '24px' }}>
            <h3>Team Utilization (Previous Month)</h3>
            <svg viewBox={`0 0 800 ${kpis.team_util.length * 24 + 10}`} style={{ width: '100%', maxWidth: '800px', height: 'auto', marginTop: '12px' }}>
              {(() => {
                const max = Math.max(...kpis.team_util.map(t => t.hours), 1)
                const padL = 150
                return kpis.team_util.map((t, i) => {
                  const w = (t.hours / max) * (800 - padL - 40)
                  const y = i * 24 + 2
                  return <g key={i}>
                    <text x={padL - 6} y={y + 14} textAnchor="end" fontSize="11" fill="var(--text)">{t.name}</text>
                    <rect x={padL} y={y} width={w} height={18} rx="3" fill="#2196F3" fillOpacity="0.7" />
                    <text x={padL + w + 6} y={y + 13} fontSize="10" fill="var(--text-muted)">{t.hours}h</text>
                  </g>
                })
              })()}
            </svg>
          </div>
        )}
      </>)}

      {/* ── Employee section ── */}

      {/* Employee metric cards */}
      <div className="hr-dash-metrics">
        <div className="hr-dash-card">
          <span className="hr-dash-number">{stats.total}</span>
          <span className="hr-dash-label">Total Employees</span>
        </div>
        <div className="hr-dash-card">
          <span className="hr-dash-number" style={{ color: '#1E8A4A' }}>{stats.active}</span>
          <span className="hr-dash-label">Active</span>
        </div>
        <div className="hr-dash-card">
          <span className="hr-dash-number" style={{ color: '#F5821F' }}>{stats.probation}</span>
          <span className="hr-dash-label">Probation</span>
        </div>
        <div className="hr-dash-card">
          <span className="hr-dash-number" style={{ color: '#C83232' }}>{stats.terminated}</span>
          <span className="hr-dash-label">Terminated</span>
        </div>
      </div>

      {/* Payroll current month summary */}
      {cp && (
        <div className="hr-dash-section" style={{ marginBottom: '24px' }}>
          <h3>Payroll — {monthNames[cp.month]} {cp.year}</h3>
          <div className="hr-dash-metrics" style={{ marginTop: '12px' }}>
            <div className="hr-dash-card">
              <span className="hr-dash-number">{cp.count}</span>
              <span className="hr-dash-label">Payslips Processed</span>
            </div>
            <div className="hr-dash-card">
              <span className="hr-dash-number">{fmt(cp.totalGross)}</span>
              <span className="hr-dash-label">Gross Salaries (CZK)</span>
            </div>
            <div className="hr-dash-card">
              <span className="hr-dash-number">{fmt(cp.totalNet)}</span>
              <span className="hr-dash-label">Net Salaries (CZK)</span>
            </div>
            <div className="hr-dash-card">
              <span className="hr-dash-number" style={{ color: '#F5821F' }}>{fmt(cp.totalCost)}</span>
              <span className="hr-dash-label">Total Cost (CZK)</span>
            </div>
          </div>
          <div className="hr-dash-payroll-detail">
            <div className="hr-calc-grid" style={{ marginTop: '12px' }}>
              <div className="hr-calc-row"><span>Tax Advance</span><span>{fmt(cp.totalTax)} CZK</span></div>
              <div className="hr-calc-row"><span>Social Insurance (Employee)</span><span>{fmt(cp.totalSpEmployee)} CZK</span></div>
              <div className="hr-calc-row"><span>Social Insurance (Employer)</span><span>{fmt(cp.totalSpEmployer)} CZK</span></div>
              <div className="hr-calc-row"><span>Health Insurance (Employee)</span><span>{fmt(cp.totalZpEmployee)} CZK</span></div>
              <div className="hr-calc-row"><span>Health Insurance (Employer)</span><span>{fmt(cp.totalZpEmployer)} CZK</span></div>
            </div>
          </div>
        </div>
      )}

      {/* Payroll history */}
      {stats.payrollMonths.length > 1 && (
        <div className="hr-dash-section" style={{ marginBottom: '24px' }}>
          <h3>Monthly Payroll Overview</h3>
          <div className="hr-table-wrap" style={{ marginTop: '12px' }}>
            <table className="hr-table">
              <thead>
                <tr>
                  <th>Period</th>
                  <th>Payslips</th>
                  <th>Gross Salaries</th>
                  <th>Contributions (SI+HI)</th>
                  <th>Tax</th>
                  <th>Net Salaries</th>
                  <th>Total Cost</th>
                </tr>
              </thead>
              <tbody>
                {stats.payrollMonths.map(p => (
                  <tr key={`${p.year}-${p.month}`}>
                    <td className="hr-td-name">{monthNames[p.month]} {p.year}</td>
                    <td>{p.count}</td>
                    <td>{fmt(p.totalGross)}</td>
                    <td>{fmt(p.totalSpEmployee + p.totalZpEmployee + p.totalSpEmployer + p.totalZpEmployer)}</td>
                    <td>{fmt(p.totalTax)}</td>
                    <td>{fmt(p.totalNet)}</td>
                    <td className="hr-td-name" style={{ color: '#F5821F' }}>{fmt(p.totalCost)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <div className="hr-dash-grid">
        {/* By department */}
        <div className="hr-dash-section">
          <h3>By Department</h3>
          <div className="hr-dash-bars">
            {Object.entries(stats.byDepartment)
              .sort(([, a], [, b]) => b - a)
              .map(([dept, count]) => (
                <div key={dept} className="hr-dash-bar-row">
                  <span className="hr-dash-bar-label">{dept}</span>
                  <div className="hr-dash-bar-track">
                    <div className="hr-dash-bar-fill" style={{ width: `${(count / stats.total) * 100}%` }} />
                  </div>
                  <span className="hr-dash-bar-val">{count}</span>
                </div>
              ))}
          </div>
        </div>

        {/* By contract type */}
        <div className="hr-dash-section">
          <h3>By Contract Type</h3>
          <div className="hr-dash-bars">
            {Object.entries(stats.byType)
              .sort(([, a], [, b]) => b - a)
              .map(([type, count]) => (
                <div key={type} className="hr-dash-bar-row">
                  <span className="hr-dash-bar-label">{typeLabels[type] || type}</span>
                  <div className="hr-dash-bar-track">
                    <div className="hr-dash-bar-fill" style={{ width: `${(count / stats.total) * 100}%` }} />
                  </div>
                  <span className="hr-dash-bar-val">{count}</span>
                </div>
              ))}
          </div>
        </div>
      </div>

      {/* Recent hires */}
      {stats.recentHires.length > 0 && (
        <div className="hr-dash-section" style={{ marginTop: '24px' }}>
          <h3>Recent Hires (Last 30 Days)</h3>
          <div className="hr-table-wrap" style={{ marginTop: '12px' }}>
            <table className="hr-table">
              <thead>
                <tr><th>Name</th><th>Position</th><th>Department</th><th>Hire Date</th><th>Type</th></tr>
              </thead>
              <tbody>
                {stats.recentHires.map(e => (
                  <tr key={e.employee_id} className="hr-table-row-clickable" onClick={() => navigate(`/hr/employee/${e.employee_id}`)}>
                    <td className="hr-td-name">{e.first_name} {e.last_name}</td>
                    <td>{e.position}</td>
                    <td>{e.department}</td>
                    <td>{e.hire_date ? new Date(e.hire_date).toLocaleDateString('cs-CZ') : '—'}</td>
                    <td>{(e.contract_types ?? []).length > 0 ? e.contract_types!.map(ct => typeLabels[ct] || ct).join(', ') : '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Expiring documents */}
      {stats.expiringDocs.length > 0 && (
        <div className="hr-dash-section" style={{ marginTop: '24px' }}>
          <h3>Expiring Documents (Within 30 Days)</h3>
          <div className="hr-table-wrap" style={{ marginTop: '12px' }}>
            <table className="hr-table">
              <thead>
                <tr><th>Employee</th><th>Document</th><th>Expiration</th></tr>
              </thead>
              <tbody>
                {stats.expiringDocs.map(({ emp, doc }) => (
                  <tr key={doc.document_id} className="hr-table-row-clickable" onClick={() => navigate(`/hr/employee/${emp.employee_id}`)}>
                    <td className="hr-td-name">{emp.first_name} {emp.last_name}</td>
                    <td>{docTypeLabels[doc.doc_type] || doc.doc_type}</td>
                    <td style={{ color: '#C83232', fontWeight: 600 }}>{new Date(doc.expiry_date!).toLocaleDateString('cs-CZ')}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  )
}
