import { useState, useEffect, useCallback, useRef, useMemo } from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import { useHR } from './HRContext'
import { fetchEmployee, fetchContracts, fetchPayroll, fetchSalaryChanges, fetchDocuments, fetchEmployees, createContract, updateContract, deleteContract, createPayroll, deleteEmployee, updateEmployee, fetchProjectHours, uploadDocument, getDocumentPreviewUrl, deleteDocument, fetchEmployeeForms, getFormPdfUrl, generateContractDocument, saveContractDocumentPdf, fetchCompanies } from './hrApi'
import type { EmployeeForm, GenerateDocumentResponse } from './hrApi'
import { getAccessToken } from '../api'
import type { Employee, Contract, PayrollRecord, SalaryChange, EmployeeDocument, EmployeeProjectHoursRecord } from './types'

/** Render inline **bold** in markdown text */
function renderBold(text: string) {
  const parts = text.split(/(\*\*.*?\*\*)/g)
  return parts.map((p, i) =>
    p.startsWith('**') && p.endsWith('**')
      ? <strong key={i}>{p.slice(2, -2)}</strong>
      : <span key={i}>{p}</span>
  )
}

type Tab = 'identifikace' | 'kontakt' | 'pracovni' | 'financni' | 'smlouvy' | 'mzdy' | 'historie_mezd' | 'projekty' | 'dokumenty' | 'forms'

/** Validate a date string is a real date (catches 31.4., 30.2. etc.) */
function isValidDate(s: string): boolean {
  if (!s) return true // empty is OK (optional field)
  const d = new Date(s)
  return !isNaN(d.getTime()) && d.toISOString().slice(0, 10) === s
}

const tabs: { key: Tab; label: string }[] = [
  { key: 'identifikace', label: 'Identification' },
  { key: 'kontakt', label: 'Contact' },
  { key: 'pracovni', label: 'Work Assignment' },
  { key: 'financni', label: 'Financial & Tax' },
  { key: 'smlouvy', label: 'Contracts' },
  { key: 'mzdy', label: 'Payroll' },
  { key: 'historie_mezd', label: 'Salary Changes' },
  { key: 'projekty', label: 'Projects' },
  { key: 'dokumenty', label: 'Documents' },
  { key: 'forms', label: 'Forms' },
]

const docTypeLabels: Record<string, string> = {
  smlouva: 'Employment Contract', dodatek: 'Contract Amendment', vyplatni_paska: 'Pay Slip',
  potvrzeni_prijmu: 'Income Certificate', bozp_souhlas: 'OHS Training', gdpr_souhlas: 'GDPR Consent',
  zaporny_list: 'Employment Record', doklad_totoznosti: 'Identity Document', jine: 'Other',
}

function Field({ label, value, fieldKey, onChange, editing = false }: {
  label: string;
  value: string | number | boolean | undefined | null;
  fieldKey?: string;
  onChange?: (key: string, val: string) => void;
  editing?: boolean;
}) {
  const display = value === undefined || value === null || value === ''
    ? '—'
    : typeof value === 'boolean'
      ? (value ? 'Yes' : 'No')
      : String(value)

  if (editing && fieldKey && onChange) {
    const inputValue = value === undefined || value === null ? '' : String(value)
    return (
      <div className="hr-field">
        <span className="hr-field-label">{label}</span>
        <input
          className="hr-input"
          value={inputValue}
          onChange={e => onChange(fieldKey, e.target.value)}
        />
      </div>
    )
  }

  return (
    <div className="hr-field">
      <span className="hr-field-label">{label}</span>
      <span className="hr-field-value">{display}</span>
    </div>
  )
}

function TabIdentifikace({ emp, editing, onChange }: { emp: Employee; editing?: boolean; onChange?: (key: string, val: string) => void }) {
  return (
    <div className="hr-fields-grid">
      <Field label="Title" value={emp.title} fieldKey="title" editing={editing} onChange={onChange} />
      <Field label="First Name" value={emp.first_name} fieldKey="first_name" editing={editing} onChange={onChange} />
      <Field label="Last Name" value={emp.last_name} fieldKey="last_name" editing={editing} onChange={onChange} />
      <Field label="Maiden Name" value={emp.maiden_name} fieldKey="maiden_name" editing={editing} onChange={onChange} />
      <Field label="Date of Birth" value={emp.birth_date ?? undefined} fieldKey="birth_date" editing={editing} onChange={onChange} />
      <Field label="Birth Number" value={emp.birth_number} fieldKey="birth_number" editing={editing} onChange={onChange} />
      <Field label="Birth Place" value={emp.birth_place} fieldKey="birth_place" editing={editing} onChange={onChange} />
      <Field label="ID Type" value={emp.personal_id_type} fieldKey="personal_id_type" editing={editing} onChange={onChange} />
      <Field label="ID Number" value={emp.personal_id_number} fieldKey="personal_id_number" editing={editing} onChange={onChange} />
      <Field label="Nationality" value={emp.nationality} fieldKey="nationality" editing={editing} onChange={onChange} />
      <Field label="Gender" value={emp.gender} fieldKey="gender" editing={editing} onChange={onChange} />
    </div>
  )
}

function TabKontakt({ emp, editing, onChange }: { emp: Employee; editing?: boolean; onChange?: (key: string, val: string) => void }) {
  return (
    <div className="hr-fields-grid">
      <Field label="Work Email" value={emp.email_work} fieldKey="email_work" editing={editing} onChange={onChange} />
      <Field label="Personal Email" value={emp.email_personal} fieldKey="email_personal" editing={editing} onChange={onChange} />
      <Field label="Work Phone" value={emp.phone_work} fieldKey="phone_work" editing={editing} onChange={onChange} />
      <Field label="Personal Phone" value={emp.phone_personal} fieldKey="phone_personal" editing={editing} onChange={onChange} />
      <Field label="Discord" value={emp.discord_name} fieldKey="discord_name" editing={editing} onChange={onChange} />
      <Field label="Permanent Address — Street" value={emp.address_permanent?.street} fieldKey="addr_street" editing={editing} onChange={onChange} />
      <Field label="Permanent Address — City" value={emp.address_permanent?.city} fieldKey="addr_city" editing={editing} onChange={onChange} />
      <Field label="Permanent Address — ZIP" value={emp.address_permanent?.zip} fieldKey="addr_zip" editing={editing} onChange={onChange} />
      <Field label="Work Address — Street" value={emp.work_addr_street} fieldKey="work_addr_street" editing={editing} onChange={onChange} />
      <Field label="Work Address — City" value={emp.work_addr_city} fieldKey="work_addr_city" editing={editing} onChange={onChange} />
      <Field label="Work Address — ZIP" value={emp.work_addr_zip} fieldKey="work_addr_zip" editing={editing} onChange={onChange} />
      <Field label="Emergency Contact" value={emp.emergency_contact_name} fieldKey="emergency_contact_name" editing={editing} onChange={onChange} />
      <Field label="Emergency Contact Phone" value={emp.emergency_contact_phone} fieldKey="emergency_contact_phone" editing={editing} onChange={onChange} />
    </div>
  )
}

function TabPracovni({ emp, allEmployees, editing, onChange }: { emp: Employee; allEmployees: Employee[]; editing?: boolean; onChange?: (key: string, val: string) => void }) {
  const manager = emp.manager_id ? allEmployees.find(e => e.employee_id === emp.manager_id) : null
  return (
    <div className="hr-fields-grid">
      <Field label="Hire Date" value={emp.hire_date} fieldKey="hire_date" editing={editing} onChange={onChange} />
      <Field label="Termination Date" value={emp.end_date ?? undefined} fieldKey="end_date" editing={editing} onChange={onChange} />
      {editing && onChange ? (
        <div className="hr-field">
          <span className="hr-field-label">Status</span>
          <select className="hr-input" value={emp.status} onChange={e => onChange('status', e.target.value)}>
            <option value="Probation">Probation</option>
            <option value="Employed">Employed</option>
            <option value="Suspended">Suspended</option>
            <option value="Dismissed">Dismissed</option>
            <option value="Resigned">Resigned</option>
          </select>
        </div>
      ) : (
        <Field label="Status" value={emp.status} />
      )}
      <Field label="Department" value={emp.department} fieldKey="department" editing={editing} onChange={onChange} />
      <Field label="Position" value={emp.position} fieldKey="position" editing={editing} onChange={onChange} />
      <Field label="Manager" value={manager ? `${manager.first_name} ${manager.last_name}` : undefined} />
      <Field label="Employment Type" value={emp.employment_type} fieldKey="employment_type" editing={editing} onChange={onChange} />
      <Field label="Work Location" value={emp.work_location} fieldKey="work_location" editing={editing} onChange={onChange} />
      <Field label="Seniority Level" value={emp.seniority_level} fieldKey="seniority_level" editing={editing} onChange={onChange} />
    </div>
  )
}

function TabFinancni({ emp, editing, onChange }: { emp: Employee; editing?: boolean; onChange?: (key: string, val: string) => void }) {
  return (
    <div className="hr-fields-grid">
      <Field label="Bank Account" value={emp.bank_account} fieldKey="bank_account" editing={editing} onChange={onChange} />
      <Field label="IBAN" value={emp.iban} fieldKey="iban" editing={editing} onChange={onChange} />
      <Field label="SWIFT" value={emp.swift} fieldKey="swift" editing={editing} onChange={onChange} />
      <Field label="IČO" value={emp.ico} fieldKey="ico" editing={editing} onChange={onChange} />
      <Field label="EPČ" value={emp.epc} fieldKey="epc" editing={editing} onChange={onChange} />
      <Field label="Tax Residence" value={emp.tax_residence} fieldKey="tax_residence" editing={editing} onChange={onChange} />
      <Field label="Children (Tax Credit)" value={emp.tax_discount_children} fieldKey="tax_discount_children" editing={editing} onChange={onChange} />
      <Field label="Spouse Tax Credit" value={emp.tax_discount_spouse} fieldKey="tax_discount_spouse" editing={editing} onChange={onChange} />
      <Field label="Student Loan" value={emp.student_loan} fieldKey="student_loan" editing={editing} onChange={onChange} />
      <Field label="Pension Insurance (3rd Pillar)" value={emp.pension_pillar_3} fieldKey="pension_pillar_3" editing={editing} onChange={onChange} />
      <Field label="Employer Contribution (%)" value={emp.pension_employer_pct} fieldKey="pension_employer_pct" editing={editing} onChange={onChange} />
      <Field label="Health Insurance Provider" value={emp.health_insurer_code} fieldKey="health_insurer_code" editing={editing} onChange={onChange} />
      <Field label="Health Ins. Valid From" value={emp.health_insurer_valid_from} fieldKey="health_insurer_valid_from" editing={editing} onChange={onChange} />
    </div>
  )
}

function TabSmlouvy({ empContracts, empDocs, employeeId, isAdmin, onRefresh }: { empContracts: Contract[]; empDocs: EmployeeDocument[]; employeeId: string; isAdmin: boolean; onRefresh: () => void }) {
  const [showForm, setShowForm] = useState(false)
  const [saving, setSaving] = useState(false)
  const [previewDocId, setPreviewDocId] = useState<string | null>(null)
  const [previewUrl, setPreviewUrl] = useState<string | null>(null)
  const [companyNames, setCompanyNames] = useState<string[]>([])
  useEffect(() => { fetchCompanies().then(cs => setCompanyNames(cs.filter(c => c.is_active).map(c => c.name))).catch(() => {}) }, [])
  const [filterEmployer, setFilterEmployer] = useState(() => sessionStorage.getItem('contract-filter-employer') || '')
  const [filterType, setFilterType] = useState(() => sessionStorage.getItem('contract-filter-type') || '')
  const [filterStatus, setFilterStatus] = useState(() => sessionStorage.getItem('contract-filter-status') || '')
  const [formError, setFormError] = useState('')
  const [f, setF] = useState({
    employer: '', contract_type: 'HPP', valid_from: '', valid_to: '', weekly_hours: '40',
    notice_period_days: '60', probation_end_date: '', non_compete_months: '',
    remote_allowed: false, hourly_rate: '', monthly_rate: '', rate_currency: 'CZK', gdpr_consent: true,
  })
  const up = (k: string, v: string | boolean) => setF(prev => {
    const next = { ...prev, [k]: v }
    if (k === 'valid_from' && typeof v === 'string' && v) {
      const d = new Date(v)
      if (!isNaN(d.getTime())) {
        d.setMonth(d.getMonth() + 3)
        next.probation_end_date = d.toISOString().slice(0, 10)
      }
    }
    return next
  })

  const handleSave = async () => {
    if (!f.valid_from || !f.weekly_hours || !f.notice_period_days) {
      setFormError('Please fill in required fields (valid from, weekly hours, notice period)')
      return
    }
    const badDates = [
      !isValidDate(f.valid_from) && 'Valid From',
      !isValidDate(f.valid_to) && 'Valid To',
      !isValidDate(f.probation_end_date) && 'Probation End Date',
    ].filter(Boolean)
    if (badDates.length) {
      setFormError(`Invalid date: ${badDates.join(', ')}`)
      return
    }
    setSaving(true)
    setFormError('')
    try {
      await createContract(employeeId, {
        employer: f.employer || null,
        contract_type: f.contract_type,
        valid_from: f.valid_from,
        valid_to: f.valid_to || null,
        weekly_hours: parseFloat(f.weekly_hours),
        notice_period_days: parseInt(f.notice_period_days),
        probation_end_date: f.probation_end_date || null,
        non_compete_months: f.non_compete_months ? parseInt(f.non_compete_months) : null,
        remote_allowed: f.remote_allowed,
        hourly_rate: f.hourly_rate ? parseFloat(f.hourly_rate) : null,
        monthly_rate: f.monthly_rate ? parseFloat(f.monthly_rate) : null,
        rate_currency: (f.hourly_rate || f.monthly_rate) ? f.rate_currency : null,
        gdpr_consent: f.gdpr_consent,
      })
      setShowForm(false)
      onRefresh()
    } catch (err) {
      setFormError((err as Error).message)
    } finally {
      setSaving(false)
    }
  }

  return (
    <div>
      {isAdmin && (
        <div style={{ marginBottom: '16px' }}>
          <button className="hr-btn-primary" onClick={() => setShowForm(!showForm)}>
            {showForm ? 'Cancel' : '+ New Contract'}
          </button>
        </div>
      )}

      {showForm && (
        <div className="hr-form" style={{ marginBottom: '20px' }}>
          <h3>New Contract</h3>
          {formError && <div className="hr-errors"><p>{formError}</p></div>}
          <div className="hr-form-grid">
            <label>Employer
              <select className="hr-select" value={f.employer} onChange={e => up('employer', e.target.value)}>
                <option value="">— select —</option>
                {companyNames.map(n => <option key={n} value={n}>{n}</option>)}
              </select>
            </label>
            <label>Contract Type *
              <select className="hr-select" value={f.contract_type} onChange={e => up('contract_type', e.target.value)}>
                <option value="HPP">HPP — monthly flat rate</option>
                <option value="DPP">DPP — hourly rate</option>
                <option value="B2B">B2B — hourly rate + flat rate</option>
              </select>
            </label>
            <label>Valid From *<input className="hr-input" type="date" value={f.valid_from} onChange={e => up('valid_from', e.target.value)} /></label>
            <label>Valid To<input className="hr-input" type="date" value={f.valid_to} onChange={e => up('valid_to', e.target.value)} /></label>
            <label>Weekly Hours *<input className="hr-input" type="number" value={f.weekly_hours} onChange={e => up('weekly_hours', e.target.value)} /></label>
            <label>Notice Period (days) *<input className="hr-input" type="number" value={f.notice_period_days} onChange={e => up('notice_period_days', e.target.value)} /></label>
            <label>Probation End Date<input className="hr-input" type="date" value={f.probation_end_date} onChange={e => up('probation_end_date', e.target.value)} /></label>
            <label>Non-Compete Clause (months)<input className="hr-input" type="number" value={f.non_compete_months} onChange={e => up('non_compete_months', e.target.value)} /></label>
            {(f.contract_type === 'DPP' || f.contract_type === 'B2B') && (
              <label>Hourly Rate<input className="hr-input" type="number" value={f.hourly_rate} onChange={e => up('hourly_rate', e.target.value)} /></label>
            )}
            {(f.contract_type === 'HPP' || f.contract_type === 'B2B') && (
              <label>Monthly Flat Rate<input className="hr-input" type="number" value={f.monthly_rate} onChange={e => up('monthly_rate', e.target.value)} /></label>
            )}
            <label>Currency
              <select className="hr-select" value={f.rate_currency} onChange={e => up('rate_currency', e.target.value)}>
                <option value="CZK">CZK</option>
                <option value="EUR">EUR</option>
                <option value="USD">USD</option>
              </select>
            </label>
            <label className="hr-checkbox-label">
              <input type="checkbox" checked={f.remote_allowed as boolean} onChange={e => up('remote_allowed', e.target.checked)} />
              Remote Allowed
            </label>
            <label className="hr-checkbox-label">
              <input type="checkbox" checked={f.gdpr_consent as boolean} onChange={e => up('gdpr_consent', e.target.checked)} />
              GDPR Consent
            </label>
          </div>
          <div className="hr-form-actions">
            <button className="hr-btn-primary" onClick={handleSave} disabled={saving}>{saving ? 'Saving...' : 'Save Contract'}</button>
            <button className="hr-btn" onClick={() => setShowForm(false)}>Cancel</button>
          </div>
        </div>
      )}

      {empContracts.length > 1 && (
        <div className="hr-filters" style={{ marginBottom: '12px' }}>
          <select className="hr-select" value={filterEmployer} onChange={e => { setFilterEmployer(e.target.value); sessionStorage.setItem('contract-filter-employer', e.target.value) }}>
            <option value="">All Employers</option>
            {[...new Set(empContracts.map(c => c.employer).filter(Boolean))].sort().map(e => (
              <option key={e} value={e!}>{e}</option>
            ))}
          </select>
          <select className="hr-select" value={filterType} onChange={e => { setFilterType(e.target.value); sessionStorage.setItem('contract-filter-type', e.target.value) }}>
            <option value="">All Types</option>
            {[...new Set(empContracts.map(c => c.contract_type).filter(Boolean))].sort().map(t => (
              <option key={t} value={t!}>{t}</option>
            ))}
          </select>
          <select className="hr-select" value={filterStatus} onChange={e => { setFilterStatus(e.target.value); sessionStorage.setItem('contract-filter-status', e.target.value) }}>
            <option value="">All Status</option>
            <option value="active">Active</option>
            <option value="terminated">Terminated</option>
            <option value="pending">Pending</option>
          </select>
          {(filterEmployer || filterType || filterStatus) && (
            <button className="hr-btn" style={{ fontSize: '12px' }} onClick={() => { setFilterEmployer(''); setFilterType(''); setFilterStatus(''); sessionStorage.removeItem('contract-filter-employer'); sessionStorage.removeItem('contract-filter-type'); sessionStorage.removeItem('contract-filter-status') }}>Clear</button>
          )}
        </div>
      )}

      {(() => {
        const nowISO = new Date().toISOString().slice(0, 10)
        const filtered = empContracts.filter(c => {
          if (filterEmployer && c.employer !== filterEmployer) return false
          if (filterType && c.contract_type !== filterType) return false
          if (filterStatus) {
            const from = c.valid_from || ''
            const to = c.valid_to || ''
            const s = (to && to < nowISO) ? 'terminated' : (from && from > nowISO) ? 'pending' : 'active'
            if (s !== filterStatus) return false
          }
          return true
        }
        )
        return filtered.length === 0 && !showForm
          ? <p className="hr-empty">No contracts{(filterEmployer || filterType) ? ' matching filter' : ''}</p>
          : filtered.map(c => (
            <ContractCard key={c.contract_id} contract={c} docs={empDocs.filter(d => d.contract_id === c.contract_id)} employeeId={employeeId} isAdmin={isAdmin} onRefresh={onRefresh} companyNames={companyNames} />
          ))
      })()}

      {/* PDF Preview Modal */}
      {previewDocId && (
        <div className="hr-modal-overlay" onClick={() => { setPreviewDocId(null); setPreviewUrl(null) }}>
          <div className="hr-modal-content" onClick={e => e.stopPropagation()}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '8px' }}>
              <strong>Document Preview</strong>
              <button className="hr-btn" onClick={() => { setPreviewDocId(null); setPreviewUrl(null) }}>Close</button>
            </div>
            {previewUrl && <iframe src={previewUrl} style={{ width: '100%', height: 'calc(90vh - 60px)', border: 'none' }} />}
          </div>
        </div>
      )}
    </div>
  )
}

function ContractCard({ contract: c, docs, employeeId, isAdmin, onRefresh, companyNames = [] }: { contract: Contract; docs: EmployeeDocument[]; employeeId: string; isAdmin: boolean; onRefresh: () => void; companyNames?: string[] }) {
  const fileInputRef = useRef<HTMLInputElement>(null)
  const [uploading, setUploading] = useState(false)
  const [editing, setEditing] = useState(false)
  const [genData, setGenData] = useState<GenerateDocumentResponse | null>(null)
  const [genMarkdown, setGenMarkdown] = useState('')
  const [generating, setGenerating] = useState(false)
  const [savingPdf, setSavingPdf] = useState(false)
  const [genError, setGenError] = useState('')
  const [genDocType, setGenDocType] = useState('contract')
  const [saving, setSaving] = useState(false)
  const [editError, setEditError] = useState('')
  const [ef, setEf] = useState({
    employer: c.employer || '',
    contract_type: c.contract_type || 'HPP',
    valid_from: c.valid_from || '',
    valid_to: c.valid_to || '',
    weekly_hours: String(c.weekly_hours ?? ''),
    notice_period_days: String(c.notice_period_days ?? ''),
    probation_end_date: c.probation_end_date || '',
    non_compete_months: c.non_compete_months != null ? String(c.non_compete_months) : '',
    remote_allowed: c.remote_allowed ?? false,
    hourly_rate: c.hourly_rate != null ? String(Number(c.hourly_rate)) : '',
    monthly_rate: c.monthly_rate != null ? String(Number(c.monthly_rate)) : '',
    rate_currency: c.rate_currency || 'CZK',
    signed_date: c.signed_date || '',
    gdpr_consent: c.gdpr_consent ?? true,
  })
  const uef = (k: string, v: string | boolean) => setEf(prev => ({ ...prev, [k]: v }))

  const handleEditSave = async () => {
    const badDates = [
      !isValidDate(ef.valid_from) && 'Valid From',
      !isValidDate(ef.valid_to) && 'Valid To',
      !isValidDate(ef.signed_date) && 'Signing Date',
      !isValidDate(ef.probation_end_date) && 'Probation End Date',
    ].filter(Boolean)
    if (badDates.length) {
      setEditError(`Invalid date: ${badDates.join(', ')}`)
      return
    }
    setSaving(true)
    setEditError('')
    try {
      await updateContract(employeeId, c.contract_id, {
        employer: ef.employer || null,
        contract_type: ef.contract_type,
        valid_from: ef.valid_from || null,
        valid_to: ef.valid_to || null,
        weekly_hours: ef.weekly_hours ? parseFloat(ef.weekly_hours) : null,
        notice_period_days: ef.notice_period_days ? parseInt(ef.notice_period_days) : null,
        probation_end_date: ef.probation_end_date || null,
        non_compete_months: ef.non_compete_months ? parseInt(ef.non_compete_months) : null,
        remote_allowed: ef.remote_allowed,
        hourly_rate: ef.hourly_rate ? parseFloat(ef.hourly_rate) : null,
        monthly_rate: ef.monthly_rate ? parseFloat(ef.monthly_rate) : null,
        rate_currency: (ef.hourly_rate || ef.monthly_rate) ? ef.rate_currency : null,
        signed_date: ef.signed_date || null,
        gdpr_consent: ef.gdpr_consent,
      })
      setEditing(false)
      onRefresh()
    } catch (err) {
      setEditError((err as Error).message)
    } finally {
      setSaving(false)
    }
  }

  if (editing) {
    return (
      <div className="hr-card">
        <div className="hr-form">
          {editError && <div className="hr-errors"><p>{editError}</p></div>}
          <div className="hr-form-grid">
            <label>Employer
              <select className="hr-select" value={ef.employer} onChange={e => uef('employer', e.target.value)}>
                <option value="">— select —</option>
                {companyNames.map(n => <option key={n} value={n}>{n}</option>)}
              </select>
            </label>
            <label>Contract Type
              <select className="hr-select" value={ef.contract_type} onChange={e => uef('contract_type', e.target.value)}>
                <option value="HPP">HPP</option>
                <option value="DPP">DPP</option>
                <option value="DPČ">DPČ</option>
                <option value="B2B">B2B</option>
              </select>
            </label>
            <label>Valid From<input className="hr-input" type="date" value={ef.valid_from} onChange={e => uef('valid_from', e.target.value)} /></label>
            <label>Valid To<input className="hr-input" type="date" value={ef.valid_to} onChange={e => uef('valid_to', e.target.value)} /></label>
            <label>Weekly Hours<input className="hr-input" type="number" value={ef.weekly_hours} onChange={e => uef('weekly_hours', e.target.value)} /></label>
            <label>Notice Period (days)<input className="hr-input" type="number" value={ef.notice_period_days} onChange={e => uef('notice_period_days', e.target.value)} /></label>
            <label>Probation End Date<input className="hr-input" type="date" value={ef.probation_end_date} onChange={e => uef('probation_end_date', e.target.value)} /></label>
            <label>Non-Compete (months)<input className="hr-input" type="number" value={ef.non_compete_months} onChange={e => uef('non_compete_months', e.target.value)} /></label>
            <label>Hourly Rate<input className="hr-input" type="number" value={ef.hourly_rate} onChange={e => uef('hourly_rate', e.target.value)} /></label>
            <label>Monthly Flat Rate<input className="hr-input" type="number" value={ef.monthly_rate} onChange={e => uef('monthly_rate', e.target.value)} /></label>
            <label>Currency
              <select className="hr-select" value={ef.rate_currency} onChange={e => uef('rate_currency', e.target.value)}>
                <option value="CZK">CZK</option>
                <option value="EUR">EUR</option>
                <option value="USD">USD</option>
              </select>
            </label>
            <label className="hr-checkbox-label">
              <input type="checkbox" checked={ef.remote_allowed as boolean} onChange={e => uef('remote_allowed', e.target.checked)} />
              Remote Allowed
            </label>
            <label>Signing Date<input className="hr-input" type="date" value={ef.signed_date} onChange={e => uef('signed_date', e.target.value)} /></label>
            <label className="hr-checkbox-label">
              <input type="checkbox" checked={ef.gdpr_consent as boolean} onChange={e => uef('gdpr_consent', e.target.checked)} />
              GDPR Consent
            </label>
          </div>
          <div className="hr-form-actions">
            <button className="hr-btn-primary" onClick={handleEditSave} disabled={saving}>{saving ? 'Saving...' : 'Save'}</button>
            <button className="hr-btn" onClick={() => setEditing(false)}>Cancel</button>
            <button
              className="hr-btn"
              style={{ color: 'var(--danger)', borderColor: 'var(--danger)', marginLeft: 'auto' }}
              onClick={async () => {
                if (!confirm(`Delete this ${c.contract_type || ''} contract at ${c.employer || ''}? This cannot be undone.`)) return
                try {
                  await deleteContract(employeeId, c.contract_id)
                  onRefresh()
                } catch (err) {
                  setEditError((err as Error).message)
                }
              }}
            >
              Delete Contract
            </button>
          </div>

          {/* Documents in edit mode — upload + delete enabled */}
          <div style={{ marginTop: '16px', borderTop: '1px solid var(--border)', paddingTop: '10px' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '8px' }}>
              <span style={{ fontSize: '12px', fontWeight: 600, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.5px' }}>Documents</span>
              <label className="hr-btn" style={{ fontSize: '12px', padding: '3px 10px', cursor: 'pointer' }}>
                Upload PDF
                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".pdf"
                  style={{ display: 'none' }}
                  onChange={async (e) => {
                    const file = e.target.files?.[0]
                    if (!file) return
                    setUploading(true)
                    try {
                      await uploadDocument(employeeId, file, 'smlouva', c.contract_id)
                      onRefresh()
                    } catch { /* ignore */ }
                    setUploading(false)
                    if (fileInputRef.current) fileInputRef.current.value = ''
                  }}
                />
              </label>
              {uploading && <span style={{ fontSize: '12px', color: 'var(--text-muted)' }}>Uploading...</span>}
            </div>
            {docs.length > 0 ? (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
                {docs.map(d => (
                  <div key={d.document_id} style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '13px' }}>
                    <span>{d.file.split('/').pop()}</span>
                    <span style={{ color: 'var(--text-muted)', fontSize: '11px' }}>{new Date(d.uploaded_at).toLocaleString('cs-CZ')}</span>
                    <button
                      style={{ background: 'none', border: 'none', color: 'var(--danger)', cursor: 'pointer', fontSize: '12px' }}
                      onClick={async () => {
                        if (!confirm('Delete this document?')) return
                        await deleteDocument(d.document_id)
                        onRefresh()
                      }}
                    >
                      Delete
                    </button>
                  </div>
                ))}
              </div>
            ) : (
              <span style={{ fontSize: '12px', color: 'var(--text-muted)' }}>No documents attached</span>
            )}
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className="hr-card" id={`contract-${c.contract_id}`}>
      {isAdmin && (
        <div style={{ display: 'flex', justifyContent: 'flex-end', marginBottom: '8px', gap: '6px' }}>
          <select
            className="hr-select"
            value={genDocType}
            onChange={e => setGenDocType(e.target.value)}
            style={{ width: 'auto', fontSize: '12px', padding: '4px 8px' }}
          >
            <option value="contract">Contract</option>
            <option value="amendment">Amendment</option>
            <option value="termination">Termination</option>
          </select>
          <button
            className="hr-btn-primary"
            disabled={generating}
            onClick={async () => {
              setGenerating(true)
              setGenError('')
              try {
                const res = await generateContractDocument(employeeId, c.contract_id, undefined, genDocType)
                setGenData(res)
                setGenMarkdown(res.preview_markdown)
              } catch (e) {
                setGenError((e as Error).message)
              } finally {
                setGenerating(false)
              }
            }}
          >
            {generating ? 'Generating...' : 'Generate'}
          </button>
          <button className="hr-btn" onClick={() => setEditing(true)}>Edit</button>
        </div>
      )}

      {genError && <div className="hr-errors" style={{ marginBottom: '8px' }}><p>{genError}</p></div>}

      {genData && (
        <div className="hr-modal-overlay" onClick={() => setGenData(null)}>
          <div className="hr-modal-content" onClick={e => e.stopPropagation()} style={{ maxWidth: '1000px', width: '95vw' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '12px' }}>
              <strong>Generate Document — {genData.template_name}</strong>
              <div style={{ display: 'flex', gap: '6px' }}>
                <button
                  className="hr-btn-primary"
                  disabled={savingPdf}
                  onClick={async () => {
                    setSavingPdf(true)
                    try {
                      await saveContractDocumentPdf(employeeId, c.contract_id, genMarkdown, genData.template_name, genDocType)
                      setGenData(null)
                      onRefresh()
                    } catch (e) {
                      setGenError((e as Error).message)
                    } finally {
                      setSavingPdf(false)
                    }
                  }}
                >
                  {savingPdf ? 'Saving...' : 'Save as PDF'}
                </button>
                <button className="hr-btn" onClick={() => setGenData(null)}>Close</button>
              </div>
            </div>
            <div style={{ display: 'flex', gap: '12px', height: 'calc(80vh - 60px)' }}>
              <textarea
                value={genMarkdown}
                onChange={e => setGenMarkdown(e.target.value)}
                style={{ flex: 1, fontFamily: 'monospace', fontSize: '12px', padding: '12px', border: '1px solid var(--border)', borderRadius: '6px', resize: 'none', background: 'var(--bg)', color: 'var(--text)' }}
              />
              <div style={{ flex: 1, overflow: 'auto', padding: '12px', border: '1px solid var(--border)', borderRadius: '6px', fontSize: '13px', lineHeight: '1.6' }}>
                {genMarkdown.split('\n').map((line, i) => {
                  const s = line.trim()
                  if (!s) return <br key={i} />
                  if (s.startsWith('# ')) return <h1 key={i} style={{ fontSize: '20px', fontWeight: 700, margin: '12px 0 4px' }}>{s.slice(2)}</h1>
                  if (s.startsWith('## ')) return <h2 key={i} style={{ fontSize: '16px', fontWeight: 700, margin: '10px 0 4px' }}>{s.slice(3)}</h2>
                  if (s.startsWith('### ')) return <h3 key={i} style={{ fontSize: '14px', fontWeight: 700, margin: '8px 0 2px' }}>{s.slice(4)}</h3>
                  if (s === '---' || s === '***') return <hr key={i} style={{ margin: '8px 0' }} />
                  if (s.startsWith('- ') || s.startsWith('* ')) return <div key={i} style={{ paddingLeft: '16px' }}>{'\u2022 '}{renderBold(s.slice(2))}</div>
                  return <p key={i} style={{ margin: '2px 0' }}>{renderBold(s)}</p>
                })}
              </div>
            </div>
          </div>
        </div>
      )}

      <div className="hr-fields-grid">
        <Field label="Employer" value={c.employer} />
        <Field label="Contract Type" value={c.contract_type} />
        <div className="hr-field">
          <span className="hr-field-label">Status</span>
          <span className="hr-status-badge" style={{
            color: (() => {
              const now = new Date().toISOString().slice(0, 10)
              const from = c.valid_from || ''
              const to = c.valid_to || ''
              if (to && to < now) return '#C83232'
              if (from && from > now) return '#2E7DC8'
              return '#1E8A4A'
            })(),
            borderColor: (() => {
              const now = new Date().toISOString().slice(0, 10)
              const from = c.valid_from || ''
              const to = c.valid_to || ''
              if (to && to < now) return '#C83232'
              if (from && from > now) return '#2E7DC8'
              return '#1E8A4A'
            })(),
          }}>
            {(() => {
              const now = new Date().toISOString().slice(0, 10)
              const from = c.valid_from || ''
              const to = c.valid_to || ''
              if (to && to < now) return 'Terminated'
              if (from && from > now) return 'Pending'
              return 'Active'
            })()}
          </span>
        </div>
        <Field label="Valid From" value={c.valid_from ? new Date(c.valid_from).toLocaleDateString('cs-CZ') : undefined} />
        <Field label="Valid To" value={c.valid_to ? new Date(c.valid_to).toLocaleDateString('cs-CZ') : 'Indefinite'} />
        <Field label="Weekly Hours" value={c.weekly_hours} />
        <Field label="Notice Period (days)" value={c.notice_period_days} />
        <Field label="Probation End Date" value={c.probation_end_date ? new Date(c.probation_end_date).toLocaleDateString('cs-CZ') : undefined} />
        <Field label="Non-Compete Clause (months)" value={c.non_compete_months} />
        <Field label="Remote Allowed" value={c.remote_allowed} />
        <Field label="Hourly Rate" value={c.hourly_rate != null ? `${Number(c.hourly_rate).toLocaleString('cs-CZ')} ${c.rate_currency || 'CZK'}` : undefined} />
        {c.contract_type !== 'DPP' && (
          <Field label="Monthly Flat Rate" value={c.monthly_rate != null ? `${Number(c.monthly_rate).toLocaleString('cs-CZ')} ${c.rate_currency || 'CZK'}` : undefined} />
        )}
        <Field label="Signing Date" value={c.signed_date ? new Date(c.signed_date).toLocaleDateString('cs-CZ') : undefined} />
        <Field label="GDPR Consent" value={c.gdpr_consent} />
      </div>
      {c.amendments.length > 0 && (
        <div className="hr-amendments">
          <h4>Amendments</h4>
          {c.amendments.map(a => (
            <div key={a.amendment_id} className="hr-amendment-item">
              <Field label="Valid From" value={new Date(a.valid_from).toLocaleDateString('cs-CZ')} />
              <Field label="Description" value={a.description} />
            </div>
          ))}
        </div>
      )}

      {/* Documents attached to this contract */}
      <div style={{ marginTop: '12px', borderTop: '1px solid var(--border)', paddingTop: '10px' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '8px' }}>
          <span style={{ fontSize: '12px', fontWeight: 600, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.5px' }}>Documents</span>
        </div>
        {docs.length > 0 ? (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
            {docs.map(d => (
              <div key={d.document_id} style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '13px' }}>
                <button
                  className="hr-btn"
                  style={{ fontSize: '12px', padding: '2px 8px' }}
                  onClick={async () => {
                    const url = getDocumentPreviewUrl(d.document_id)
                    const token = await getAccessToken()
                    const resp = await fetch(url, { headers: token ? { Authorization: `Bearer ${token}` } : {} })
                    const blob = await resp.blob()
                    const blobUrl = URL.createObjectURL(blob)
                    window.open(blobUrl, '_blank')
                  }}
                >
                  Preview
                </button>
                <span style={{ color: 'var(--text-muted)' }}>{d.doc_type}</span>
                <span>{d.file.split('/').pop()}</span>
                <span style={{ color: 'var(--text-muted)', fontSize: '11px' }}>{new Date(d.uploaded_at).toLocaleString('cs-CZ')}</span>
              </div>
            ))}
          </div>
        ) : (
          <span style={{ fontSize: '12px', color: 'var(--text-muted)' }}>No documents attached</span>
        )}
      </div>
    </div>
  )
}

function PayrollTable({ records }: { records: PayrollRecord[] }) {
  const [fPeriod, setFPeriod] = useState('')
  const [fCompany, setFCompany] = useState('')
  const [fContract, setFContract] = useState('')
  const [fPayDate, setFPayDate] = useState('')

  const filtered = records.filter(p => {
    const period = `${p.period_month}/${p.period_year}`
    const company = p.company ?? ''
    const contract = p.contract_type ?? ''
    const payDate = new Date(p.payment_date).toLocaleDateString('cs-CZ')
    return (!fPeriod || period.includes(fPeriod))
      && (!fCompany || company.toLowerCase().includes(fCompany.toLowerCase()))
      && (!fContract || contract.toLowerCase().includes(fContract.toLowerCase()))
      && (!fPayDate || payDate.includes(fPayDate))
  })

  const hasFilter = fPeriod || fCompany || fContract || fPayDate

  return (
    <div>
      <div style={{ display: 'flex', gap: '8px', marginBottom: '10px', alignItems: 'center' }}>
        <input className="hr-input" placeholder="Period..." value={fPeriod} onChange={e => setFPeriod(e.target.value)} style={{ width: '90px', fontSize: '12px' }} />
        <input className="hr-input" placeholder="Company..." value={fCompany} onChange={e => setFCompany(e.target.value)} style={{ width: '120px', fontSize: '12px' }} />
        <input className="hr-input" placeholder="Contract..." value={fContract} onChange={e => setFContract(e.target.value)} style={{ width: '100px', fontSize: '12px' }} />
        <input className="hr-input" placeholder="Payment date..." value={fPayDate} onChange={e => setFPayDate(e.target.value)} style={{ width: '120px', fontSize: '12px' }} />
        {hasFilter && <button className="hr-btn" style={{ fontSize: '11px', padding: '3px 8px' }} onClick={() => { setFPeriod(''); setFCompany(''); setFContract(''); setFPayDate('') }}>Clear</button>}
        <span style={{ fontSize: '11px', color: 'var(--text-muted)' }}>{filtered.length}/{records.length}</span>
      </div>
      <div className="hr-table-wrap">
        <table className="hr-table">
          <thead>
            <tr>
              <th>Period</th><th>Company</th><th>Contract</th><th>Hours</th><th>Rate</th><th>Gross Salary</th><th>Bonus</th><th>Tax</th>
              <th>SI (Employee)</th><th>HI (Employee)</th><th>Net Salary</th><th>Payment Date</th>
            </tr>
          </thead>
          <tbody>
            {filtered.map(p => (
              <tr key={p.payroll_id} className={p.period_month % 2 === 1 ? 'hr-row-shaded' : ''}>
                <td>{p.period_month}/{p.period_year}</td>
                <td>{p.company ?? '—'}</td>
                <td>{p.contract_type ?? '—'}</td>
                <td style={{ textAlign: 'right' }}>{p.hours != null ? Number(p.hours).toLocaleString('cs-CZ') : '—'}</td>
                <td style={{ textAlign: 'right' }}>{p.hourly_rate != null ? `${Number(p.hourly_rate).toLocaleString('cs-CZ')} ${p.salary_currency}/h` : '—'}</td>
                <td>{Number(p.gross_salary).toLocaleString('cs-CZ')} {p.salary_currency}</td>
                <td>{p.bonus ? `${Number(p.bonus).toLocaleString('cs-CZ')} ${p.salary_currency}` : '—'}</td>
                <td>{Number(p.tax_deducted).toLocaleString('cs-CZ')}</td>
                <td>{Number(p.social_insurance_employee).toLocaleString('cs-CZ')}</td>
                <td>{Number(p.health_insurance_employee).toLocaleString('cs-CZ')}</td>
                <td className="hr-td-name">{Number(p.net_salary).toLocaleString('cs-CZ')} {p.salary_currency}</td>
                <td>{new Date(p.payment_date).toLocaleDateString('cs-CZ')}</td>
              </tr>
            ))}
            {filtered.length === 0 && <tr><td colSpan={12} style={{ textAlign: 'center', color: 'var(--text-muted)' }}>No records matching filter</td></tr>}
          </tbody>
        </table>
      </div>
    </div>
  )
}

function TabMzdy({ empPayroll, empContracts, employeeId, isAdmin, onRefresh }: { empPayroll: PayrollRecord[]; empContracts: Contract[]; employeeId: string; isAdmin: boolean; onRefresh: () => void }) {
  const [showForm, setShowForm] = useState(false)
  const [saving, setSaving] = useState(false)
  const [formError, setFormError] = useState('')
  const now = new Date()

  // Find active contract
  const activeContract = empContracts.find(c => {
    if (!c.valid_from) return true
    const from = new Date(c.valid_from)
    const to = c.valid_to ? new Date(c.valid_to) : new Date('2099-12-31')
    return from <= now && now <= to
  }) || empContracts[0]

  const cType = activeContract?.contract_type || 'HPP'
  const isB2B = cType === 'B2B'
  const isDPP = cType === 'DPP'
  const isHPP = cType === 'HPP'

  const initGross = (isHPP && activeContract?.monthly_rate) ? String(Number(activeContract.monthly_rate)) : ''
  const initRate = (isDPP || isB2B) && activeContract?.hourly_rate ? String(Number(activeContract.hourly_rate)) : ''
  const initCurrency = activeContract?.rate_currency || 'CZK'

  const initYear = now.getFullYear()
  const initMonth = now.getMonth() + 1
  const payDate = `${initYear}-${String(initMonth).padStart(2, '0')}-15`

  const [f, setF] = useState({
    period_year: String(initYear), period_month: String(initMonth),
    hours: '', hourly_rate: initRate,
    gross_salary: initGross, salary_currency: initCurrency,
    bonus: '', bonus_type: '', overtime_pay: '', payment_date: payDate,
  })
  const up = (k: string, v: string) => {
    setF(prev => {
      const next = { ...prev, [k]: v }
      // Auto-update payment_date when year/month changes
      if (k === 'period_year' || k === 'period_month') {
        const y = k === 'period_year' ? v : prev.period_year
        const m = k === 'period_month' ? v : prev.period_month
        next.payment_date = `${y}-${String(parseInt(m)).padStart(2, '0')}-15`
      }
      return next
    })
  }

  // Auto-calculate
  const hours = parseFloat(f.hours) || 0
  const hourlyRate = parseFloat(f.hourly_rate) || 0
  const bonus = parseFloat(f.bonus) || 0
  const overtime = parseFloat(f.overtime_pay) || 0

  let gross: number
  if (isDPP || isB2B) {
    gross = hours * hourlyRate
  } else {
    gross = parseFloat(f.gross_salary) || 0
  }
  const totalGross = gross + bonus + overtime

  // CZ payroll rules
  let spEmployee = 0, spEmployer = 0, zpEmployee = 0, zpEmployer = 0, tax = 0, net = 0

  if (isHPP) {
    // HPP: full deductions
    spEmployee = Math.round(totalGross * 0.071)   // 7.1% (2024+)
    spEmployer = Math.round(totalGross * 0.248)    // 24.8%
    zpEmployee = Math.round(totalGross * 0.045)    // 4.5%
    zpEmployer = Math.round(totalGross * 0.09)     // 9%
    tax = Math.round(totalGross * 0.15)            // 15% záloha
    net = totalGross - spEmployee - zpEmployee - tax
  } else if (isDPP) {
    // DPP: under 10,000 CZK — no SP/ZP, only 15% srážková daň
    // Over 10,000 CZK — same as HPP
    if (totalGross > 10000) {
      spEmployee = Math.round(totalGross * 0.071)
      spEmployer = Math.round(totalGross * 0.248)
      zpEmployee = Math.round(totalGross * 0.045)
      zpEmployer = Math.round(totalGross * 0.09)
      tax = Math.round(totalGross * 0.15)
      net = totalGross - spEmployee - zpEmployee - tax
    } else {
      tax = Math.round(totalGross * 0.15)  // srážková daň
      net = totalGross - tax
    }
  } else if (isB2B) {
    // B2B: no deductions, just invoice
    net = totalGross
  }

  const handleSave = async () => {
    if (totalGross <= 0 || !f.payment_date) {
      setFormError('Please fill in the required fields')
      return
    }
    setSaving(true)
    setFormError('')
    try {
      await createPayroll(employeeId, {
        period_year: parseInt(f.period_year),
        period_month: parseInt(f.period_month),
        gross_salary: totalGross,
        salary_currency: f.salary_currency,
        bonus: bonus || null,
        bonus_type: f.bonus_type || null,
        overtime_pay: overtime || null,
        tax_deducted: tax,
        social_insurance_employee: spEmployee,
        social_insurance_employer: spEmployer,
        health_insurance_employee: zpEmployee,
        health_insurance_employer: zpEmployer,
        net_salary: net,
        payment_date: f.payment_date,
      })
      setShowForm(false)
      onRefresh()
    } catch (err) {
      setFormError((err as Error).message)
    } finally {
      setSaving(false)
    }
  }

  const fmt = (n: number) => n.toLocaleString('cs-CZ')

  return (
    <div>
      {isAdmin && (
        <div style={{ marginBottom: '16px' }}>
          <button className="hr-btn-primary" onClick={() => setShowForm(!showForm)}>
            {showForm ? 'Cancel' : '+ New Payroll Record'}
          </button>
        </div>
      )}

      {showForm && (
        <div className="hr-form" style={{ marginBottom: '20px' }}>
          <h3>New Payroll Record — {cType}</h3>
          {!activeContract && <div className="hr-errors"><p>Employee has no contract. Please create a contract first.</p></div>}
          {activeContract && (
            <p className="hr-hint" style={{ marginBottom: '16px' }}>
              Contract: {cType}
              {isHPP && activeContract.monthly_rate ? ` · flat rate ${fmt(Number(activeContract.monthly_rate))} ${initCurrency}/mo` : ''}
              {(isDPP || isB2B) && activeContract.hourly_rate ? ` · rate ${fmt(Number(activeContract.hourly_rate))} ${initCurrency}/hr` : ''}
              {isB2B ? ' · no deductions (invoicing)' : ''}
              {isDPP ? ' · under 10,000 CZK no SI/HI' : ''}
            </p>
          )}
          {formError && <div className="hr-errors"><p>{formError}</p></div>}
          <div className="hr-form-grid">
            <label>Year *<input className="hr-input" type="number" value={f.period_year} onChange={e => up('period_year', e.target.value)} /></label>
            <label>Month *
              <select className="hr-select" value={f.period_month} onChange={e => up('period_month', e.target.value)}>
                {[...Array(12)].map((_, i) => <option key={i+1} value={i+1}>{i+1}</option>)}
              </select>
            </label>

            {/* HPP: gross from contract, editable */}
            {isHPP && (
              <label>Gross Salary (monthly flat rate) *<input className="hr-input" type="number" value={f.gross_salary} onChange={e => up('gross_salary', e.target.value)} /></label>
            )}

            {/* DPP / B2B: hours + hourly rate */}
            {(isDPP || isB2B) && (
              <>
                <label>Hourly Rate ({initCurrency})<input className="hr-input" type="number" value={f.hourly_rate} onChange={e => up('hourly_rate', e.target.value)} /></label>
                <label>Hours Worked *<input className="hr-input" type="number" value={f.hours} onChange={e => up('hours', e.target.value)} /></label>
              </>
            )}

            <label>Currency
              <select className="hr-select" value={f.salary_currency} onChange={e => up('salary_currency', e.target.value)}>
                <option value="CZK">CZK</option><option value="EUR">EUR</option><option value="USD">USD</option>
              </select>
            </label>

            {!isB2B && (
              <>
                <label>Bonus<input className="hr-input" type="number" value={f.bonus} onChange={e => up('bonus', e.target.value)} /></label>
                <label>Bonus Type
                  <select className="hr-select" value={f.bonus_type} onChange={e => up('bonus_type', e.target.value)}>
                    <option value="">—</option>
                    <option value="výkonnostní">Performance</option>
                    <option value="roční">Annual</option>
                    <option value="projektový">Project</option>
                    <option value="jiný">Other</option>
                  </select>
                </label>
                <label>Overtime<input className="hr-input" type="number" value={f.overtime_pay} onChange={e => up('overtime_pay', e.target.value)} /></label>
              </>
            )}

            <label>Payment Date *<input className="hr-input" type="date" value={f.payment_date} onChange={e => up('payment_date', e.target.value)} /></label>
          </div>

          {/* Auto-calculated summary */}
          {totalGross > 0 && (
            <div className="hr-calc-summary">
              <h4>Calculation</h4>
              <div className="hr-calc-grid">
                <div className="hr-calc-row">
                  <span>Gross Salary{(isDPP || isB2B) ? ` (${hours} hrs × ${fmt(hourlyRate)})` : ''}</span>
                  <strong>{fmt(gross)} {f.salary_currency}</strong>
                </div>
                {bonus > 0 && <div className="hr-calc-row"><span>Bonus</span><span>+ {fmt(bonus)}</span></div>}
                {overtime > 0 && <div className="hr-calc-row"><span>Overtime</span><span>+ {fmt(overtime)}</span></div>}
                {(bonus > 0 || overtime > 0) && <div className="hr-calc-row"><span>Total Gross</span><strong>{fmt(totalGross)}</strong></div>}
                {!isB2B && <div className="hr-calc-divider" />}
                {spEmployee > 0 && <div className="hr-calc-row"><span>SI Employee ({isDPP && totalGross <= 10000 ? '0' : '7.1'} %)</span><span>− {fmt(spEmployee)}</span></div>}
                {zpEmployee > 0 && <div className="hr-calc-row"><span>HI Employee ({isDPP && totalGross <= 10000 ? '0' : '4.5'} %)</span><span>− {fmt(zpEmployee)}</span></div>}
                {tax > 0 && <div className="hr-calc-row"><span>{isDPP && totalGross <= 10000 ? 'Withholding Tax' : 'Tax Advance'} (15 %)</span><span>− {fmt(tax)}</span></div>}
                {isB2B && <div className="hr-calc-row hr-calc-hint"><span>B2B — no deductions, invoicing</span><span></span></div>}
                {isDPP && totalGross <= 10000 && <div className="hr-calc-row hr-calc-hint"><span>DPP under 10,000 CZK — no SI/HI</span><span></span></div>}
                <div className="hr-calc-divider" />
                <div className="hr-calc-row hr-calc-total">
                  <span>{isB2B ? 'To Invoice' : 'Net Salary'}</span>
                  <strong>{fmt(net)} {f.salary_currency}</strong>
                </div>
                {!isB2B && spEmployer > 0 && (
                  <div className="hr-calc-row hr-calc-hint"><span>SI Employer (24.8 %): {fmt(spEmployer)} · HI Employer (9 %): {fmt(zpEmployer)}</span><span></span></div>
                )}
              </div>
            </div>
          )}

          <div className="hr-form-actions">
            <button className="hr-btn-primary" onClick={handleSave} disabled={saving || totalGross <= 0}>{saving ? 'Saving...' : 'Save Record'}</button>
            <button className="hr-btn" onClick={() => setShowForm(false)}>Cancel</button>
          </div>
        </div>
      )}

      {empPayroll.length === 0 && !showForm && <p className="hr-empty">No payroll records</p>}
      {empPayroll.length > 0 && <PayrollTable records={empPayroll} />}
    </div>
  )
}

function TabHistorieMezd({ empChanges, allEmployees }: { empChanges: SalaryChange[]; allEmployees: Employee[] }) {
  if (empChanges.length === 0) return <p className="hr-empty">No salary changes</p>
  return (
    <div className="hr-table-wrap">
      <table className="hr-table">
        <thead><tr><th>Date</th><th>Previous Gross</th><th>New Gross</th><th>Reason</th><th>Approved By</th><th>Note</th></tr></thead>
        <tbody>
          {empChanges.map(sc => {
            const approver = allEmployees.find(e => e.employee_id === sc.approved_by)
            return (
              <tr key={sc.change_id}>
                <td>{new Date(sc.change_date).toLocaleDateString('cs-CZ')}</td>
                <td>{Number(sc.old_gross).toLocaleString('cs-CZ')} CZK</td>
                <td>{Number(sc.new_gross).toLocaleString('cs-CZ')} CZK</td>
                <td>{sc.reason}</td>
                <td>{approver ? `${approver.first_name} ${approver.last_name}` : sc.approved_by}</td>
                <td>{sc.note || '—'}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

function TabProjekty({ records }: { records: EmployeeProjectHoursRecord[] }) {
  if (records.length === 0) return <p className="hr-empty">No project hours</p>

  // Pivot: rows = months (YYYY-MM), columns = project names
  const allProjects = new Set<string>()
  const byMonth = new Map<string, Map<string, number>>()

  for (const r of records) {
    const key = `${r.period_year}-${String(r.period_month).padStart(2, '0')}`
    allProjects.add(r.project_name)
    if (!byMonth.has(key)) byMonth.set(key, new Map())
    const m = byMonth.get(key)!
    m.set(r.project_name, (m.get(r.project_name) || 0) + r.total_hours)
  }

  const projects = [...allProjects].sort()
  const months = [...byMonth.keys()].sort().reverse()

  // Column totals
  const colTotals = new Map<string, number>()
  for (const p of projects) {
    let sum = 0
    for (const m of months) {
      sum += byMonth.get(m)?.get(p) || 0
    }
    colTotals.set(p, Math.round(sum * 100) / 100)
  }

  // Pie chart data
  const grandTotal = [...colTotals.values()].reduce((a, b) => a + b, 0)
  const pieData = projects
    .map(p => ({ name: p, hours: colTotals.get(p) || 0 }))
    .filter(d => d.hours > 0)
    .sort((a, b) => b.hours - a.hours)

  const PIE_COLORS = [
    '#F5821F', '#2196F3', '#4CAF50', '#FF5722', '#9C27B0',
    '#00BCD4', '#FF9800', '#E91E63', '#607D8B', '#8BC34A',
    '#3F51B5', '#CDDC39', '#795548', '#009688', '#FFC107',
  ]

  // Build SVG pie slices
  const slices: { d: string; color: string; name: string; hours: number; pct: number }[] = []
  let cumAngle = 0
  for (let i = 0; i < pieData.length; i++) {
    const pct = pieData[i].hours / grandTotal
    const angle = pct * 2 * Math.PI
    const x1 = Math.cos(cumAngle)
    const y1 = Math.sin(cumAngle)
    const x2 = Math.cos(cumAngle + angle)
    const y2 = Math.sin(cumAngle + angle)
    const largeArc = angle > Math.PI ? 1 : 0
    slices.push({
      d: `M0,0 L${x1},${y1} A1,1 0 ${largeArc},1 ${x2},${y2} Z`,
      color: PIE_COLORS[i % PIE_COLORS.length],
      name: pieData[i].name,
      hours: pieData[i].hours,
      pct: Math.round(pct * 1000) / 10,
    })
    cumAngle += angle
  }

  return (
    <div>
      <div className="hr-table-wrap">
        <table className="hr-table">
          <thead>
            <tr>
              <th>Period</th>
              {projects.map(p => (
                <th key={p} style={{ textAlign: 'right', fontSize: '12px', whiteSpace: 'nowrap' }}>{p}</th>
              ))}
              <th style={{ textAlign: 'right' }}>Total</th>
            </tr>
          </thead>
          <tbody>
            {months.map(month => {
              const row = byMonth.get(month)!
              let rowTotal = 0
              return (
                <tr key={month} className={parseInt(month.split('-')[1]) % 2 === 1 ? 'hr-row-shaded' : ''}>
                  <td className="hr-td-name">{month}</td>
                  {projects.map(p => {
                    const h = row.get(p) || 0
                    rowTotal += h
                    return <td key={p} style={{ textAlign: 'right' }}>{h || 0}</td>
                  })}
                  <td style={{ textAlign: 'right' }}><strong>{Math.round(rowTotal * 100) / 100}</strong></td>
                </tr>
              )
            })}
            <tr style={{ fontWeight: 600 }}>
              <td>Total</td>
              {projects.map(p => (
                <td key={p} style={{ textAlign: 'right' }}>{colTotals.get(p) || 0}</td>
              ))}
              <td style={{ textAlign: 'right' }}>
                <strong>{Math.round(grandTotal * 100) / 100}</strong>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      {pieData.length > 0 && (
        <div className="hr-pie-wrap">
          <svg viewBox="-1.2 -1.2 2.4 2.4" className="hr-pie-chart">
            {slices.map((s, i) => (
              <path key={i} d={s.d} fill={s.color} />
            ))}
          </svg>
          <div className="hr-pie-legend">
            {slices.map((s, i) => (
              <div key={i} className="hr-pie-legend-item">
                <span className="hr-pie-swatch" style={{ background: s.color }} />
                <span>{s.name}</span>
                <span className="hr-pie-value">{s.hours} h ({s.pct}%)</span>
              </div>
            ))}
          </div>
        </div>
      )}

      {(() => {
        // Stacked bar chart: x = months (chronological), y = hours, layers = projects
        const barMonths = [...months].reverse() // chronological order
        const maxTotal = Math.max(...barMonths.map(m => {
          let sum = 0
          for (const p of projects) sum += byMonth.get(m)?.get(p) || 0
          return sum
        }), 1)

        const chartW = 600
        const chartH = 260
        const padL = 45
        const padB = 50
        const padT = 10
        const padR = 10
        const barW = Math.min(40, (chartW - padL - padR) / barMonths.length - 4)
        const barGap = ((chartW - padL - padR) - barW * barMonths.length) / (barMonths.length + 1)

        // Y-axis ticks
        const yTicks: number[] = []
        const step = Math.ceil(maxTotal / 5 / 10) * 10
        for (let v = 0; v <= maxTotal; v += step) yTicks.push(v)
        if (yTicks[yTicks.length - 1] < maxTotal) yTicks.push(yTicks[yTicks.length - 1] + step)
        const yMax = yTicks[yTicks.length - 1]

        const toY = (v: number) => padT + (chartH - padT - padB) * (1 - v / yMax)

        // Project → color map (same as pie)
        const projColor = new Map<string, string>()
        for (let i = 0; i < pieData.length; i++) {
          projColor.set(pieData[i].name, PIE_COLORS[i % PIE_COLORS.length])
        }

        return (
          <div className="hr-bar-wrap">
            <svg viewBox={`0 0 ${chartW} ${chartH}`} className="hr-bar-chart">
              {/* Y-axis grid + labels */}
              {yTicks.map(v => (
                <g key={v}>
                  <line x1={padL} x2={chartW - padR} y1={toY(v)} y2={toY(v)} stroke="var(--border)" strokeWidth="0.5" />
                  <text x={padL - 6} y={toY(v) + 4} textAnchor="end" fontSize="10" fill="var(--text-muted)">{v}</text>
                </g>
              ))}

              {/* Bars */}
              {barMonths.map((m, i) => {
                const x = padL + barGap + i * (barW + barGap)
                let cumY = 0
                const row = byMonth.get(m)!
                return (
                  <g key={m}>
                    {projects.map(p => {
                      const h = row.get(p) || 0
                      if (h <= 0) return null
                      const barH = (h / yMax) * (chartH - padT - padB)
                      const y = toY(cumY + h)
                      cumY += h
                      return (
                        <rect
                          key={p}
                          x={x}
                          y={y}
                          width={barW}
                          height={barH}
                          fill={projColor.get(p) || '#999'}
                        />
                      )
                    })}
                    {/* X label */}
                    <text
                      x={x + barW / 2}
                      y={chartH - padB + 14}
                      textAnchor="end"
                      fontSize="10"
                      fill="var(--text-muted)"
                      transform={`rotate(-45, ${x + barW / 2}, ${chartH - padB + 14})`}
                    >
                      {m}
                    </text>
                  </g>
                )
              })}

              {/* Axes */}
              <line x1={padL} x2={padL} y1={padT} y2={chartH - padB} stroke="var(--border)" strokeWidth="1" />
              <line x1={padL} x2={chartW - padR} y1={chartH - padB} y2={chartH - padB} stroke="var(--border)" strokeWidth="1" />
            </svg>
          </div>
        )
      })()}
    </div>
  )
}

function TabForms({ forms, employeeId }: { forms: EmployeeForm[]; employeeId: string }) {
  const statusColors: Record<string, string> = {
    invited: '#F5821F',
    in_progress: '#2196F3',
    submitted: '#9C27B0',
    approved: '#1E8A4A',
    expired: '#999',
  }

  const handlePreview = async (candidateId: string) => {
    const url = getFormPdfUrl(employeeId, candidateId)
    const token = await import('../api').then(m => m.getAccessToken())
    const resp = await fetch(url, { headers: token ? { Authorization: `Bearer ${token}` } : {} })
    if (!resp.ok) {
      alert('Failed to load PDF')
      return
    }
    const blob = await resp.blob()
    const blobUrl = URL.createObjectURL(blob)
    window.open(blobUrl, '_blank')
  }

  if (forms.length === 0) return <p className="hr-empty">No forms submitted</p>

  return (
    <div className="hr-table-wrap">
      <table className="hr-table">
        <thead>
          <tr>
            <th>Submitted</th>
            <th>Form</th>
            <th>Status</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          {forms.map(f => (
            <tr key={f.candidate_id}>
              <td>{f.submitted_at ? new Date(f.submitted_at).toLocaleDateString('cs-CZ') : new Date(f.created_at).toLocaleDateString('cs-CZ')}</td>
              <td className="hr-td-name">{f.template_name}</td>
              <td>
                <span className="hr-status-badge" style={{ color: statusColors[f.status] || '#666', borderColor: statusColors[f.status] || '#666' }}>
                  {f.status}
                </span>
              </td>
              <td>
                <button
                  className="hr-btn"
                  style={{ fontSize: '12px', padding: '2px 10px', display: 'flex', alignItems: 'center', gap: '4px' }}
                  onClick={() => handlePreview(f.candidate_id)}
                >
                  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                    <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
                    <polyline points="14 2 14 8 20 8" />
                    <line x1="16" y1="13" x2="8" y2="13" />
                    <line x1="16" y1="17" x2="8" y2="17" />
                    <polyline points="10 9 9 9 8 9" />
                  </svg>
                  PDF
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function TabDokumenty({ empDocs, empContracts, isAdmin }: { empDocs: EmployeeDocument[]; empContracts: Contract[]; isAdmin: boolean }) {
  const contractNames = new Map(empContracts.map(c => [c.contract_id, `${c.contract_type || '?'} ${c.employer || ''}`]))

  return (
    <div>
      {empDocs.length === 0 ? (
        <p className="hr-empty">No documents</p>
      ) : (
        <div className="hr-table-wrap">
          <table className="hr-table">
            <thead>
              <tr><th>Type</th><th>Contract</th><th>File</th><th>Uploaded</th><th>Note</th><th></th></tr>
            </thead>
            <tbody>
              {empDocs.map(d => (
                <tr key={d.document_id}>
                  <td>{docTypeLabels[d.doc_type] || d.doc_type}</td>
                  <td>{d.contract_id ? contractNames.get(d.contract_id) || '—' : '—'}</td>
                  <td>{d.file.split('/').pop()}</td>
                  <td>{new Date(d.uploaded_at).toLocaleString('cs-CZ')}</td>
                  <td>{d.note || '—'}</td>
                  <td>
                    <button
                      className="hr-btn"
                      style={{ fontSize: '12px', padding: '2px 8px' }}
                      onClick={async () => {
                        const url = getDocumentPreviewUrl(d.document_id)
                        const token = await getAccessToken()
                        const resp = await fetch(url, { headers: token ? { Authorization: `Bearer ${token}` } : {} })
                        const blob = await resp.blob()
                        const blobUrl = URL.createObjectURL(blob)
                        window.open(blobUrl, '_blank')
                      }}
                    >
                      Preview
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

export default function EmployeeDetail() {
  const { id } = useParams<{ id: string }>()
  const navigate = useNavigate()
  const { role, currentEmployeeId } = useHR()
  // Read URL params once on mount (no useSearchParams to avoid re-render interference)
  const initParams = useMemo(() => new URLSearchParams(window.location.search), [])
  const highlightContractId = initParams.get('contract')
  const [activeTab, setActiveTab] = useState<Tab>(() => {
    const fromUrl = initParams.get('tab')
    if (fromUrl && ['identifikace','kontakt','pracovni','financni','smlouvy','mzdy','historie_mezd','projekty','dokumenty','forms'].includes(fromUrl)) return fromUrl as Tab
    const saved = sessionStorage.getItem('employee-detail-tab')
    return saved && ['identifikace','kontakt','pracovni','financni','smlouvy','mzdy','historie_mezd','projekty','dokumenty','forms'].includes(saved)
      ? saved as Tab : 'identifikace'
  })

  const [emp, setEmp] = useState<Employee | null>(null)
  const [allEmployees, setAllEmployees] = useState<Employee[]>([])
  const [empContracts, setContracts] = useState<Contract[]>([])
  const [empPayroll, setPayroll] = useState<PayrollRecord[]>([])
  const [empChanges, setChanges] = useState<SalaryChange[]>([])
  const [empDocs, setDocs] = useState<EmployeeDocument[]>([])
  const [empProjectHours, setProjectHours] = useState<EmployeeProjectHoursRecord[]>([])
  const [empForms, setForms] = useState<EmployeeForm[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [editing, setEditing] = useState(false)
  const [editData, setEditData] = useState<Record<string, unknown>>({})
  const [saving, setSaving] = useState(false)

  const loadData = useCallback(() => {
    if (!id) return
    setLoading(true)
    setError('')
    Promise.all([
      fetchEmployee(id),
      fetchEmployees(),
      fetchContracts(id),
      fetchPayroll(id),
      fetchSalaryChanges(id),
      fetchDocuments(id),
      fetchProjectHours(id),
      fetchEmployeeForms(id),
    ])
      .then(([employee, employees, contracts, payroll, changes, docs, projectHours, forms]) => {
        setEmp(employee)
        setAllEmployees(employees)
        setContracts(contracts)
        setPayroll(payroll)
        setChanges(changes)
        setDocs(docs)
        setProjectHours(projectHours)
        setForms(forms)
      })
      .catch(err => setError(err.message))
      .finally(() => setLoading(false))
  }, [id])

  useEffect(() => { loadData() }, [loadData])

  // Scroll to highlighted contract after data loads
  useEffect(() => {
    if (!loading && highlightContractId) {
      requestAnimationFrame(() => {
        const el = document.getElementById(`contract-${highlightContractId}`)
        if (el) {
          el.scrollIntoView({ behavior: 'smooth', block: 'center' })
          el.classList.add('hr-highlight-flash')
          setTimeout(() => el.classList.remove('hr-highlight-flash'), 2000)
        }
      })
      // Clean up query params without triggering React Router re-renders
      window.history.replaceState({}, '', window.location.pathname)
    }
  }, [loading, highlightContractId])

  if (loading) return <div className="hr-page"><p className="hr-hint">Loading...</p></div>
  if (error) return <div className="hr-page"><p className="hr-errors"><span>{error}</span></p></div>

  if (!emp) {
    return (
      <div className="hr-page">
        <p className="hr-empty">Employee not found</p>
        <button className="hr-btn" onClick={() => navigate('/hr/employees')}>Back to list</button>
      </div>
    )
  }

  if (role === 'employee' && emp.employee_id !== currentEmployeeId) {
    return (
      <div className="hr-page">
        <p className="hr-empty">You do not have access to this profile</p>
        <button className="hr-btn" onClick={() => navigate('/hr/employees')}>Back to list</button>
      </div>
    )
  }

  const isAdmin = role === 'hr_admin'

  const handleFieldChange = (key: string, val: string) => {
    setEditData(prev => ({ ...prev, [key]: val }))
  }

  // Build a merged employee view when editing so inputs reflect in-progress changes
  const displayEmp: Employee = editing
    ? { ...emp, ...editData } as Employee
    : emp

  return (
    <div className="hr-page">
      <div className="hr-page-header">
        <div className="hr-detail-title">
          <button className="hr-btn-back" onClick={() => navigate('/hr/employees')}>&larr;</button>
          <h2>{displayEmp.first_name} {displayEmp.last_name}</h2>
          <span className="hr-status-badge" style={{
            color:
              emp.status === 'Employed' ? '#1E8A4A' :
              emp.status === 'Probation' ? '#F5821F' :
              emp.status === 'Dismissed' ? '#C83232' :
              emp.status === 'Suspended' ? '#2E7DC8' :
              emp.status === 'Resigned' ? '#9B59B6' : '#F5821F',
            borderColor:
              emp.status === 'Employed' ? '#1E8A4A' :
              emp.status === 'Probation' ? '#F5821F' :
              emp.status === 'Dismissed' ? '#C83232' :
              emp.status === 'Suspended' ? '#2E7DC8' :
              emp.status === 'Resigned' ? '#9B59B6' : '#F5821F'
          }}>
            {emp.status}
          </span>
        </div>
        {role === 'hr_admin' && (
          <div style={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
            {editing && (
              <button
                className="hr-btn-primary"
                disabled={saving}
                onClick={async () => {
                  setSaving(true)
                  try {
                    // Pack flat addr_* fields into nested address_permanent for the backend
                    const payload = { ...editData }
                    if ('addr_street' in payload || 'addr_city' in payload || 'addr_zip' in payload) {
                      payload.address_permanent = {
                        street: (payload.addr_street as string) || emp.address_permanent?.street || '',
                        city: (payload.addr_city as string) || emp.address_permanent?.city || '',
                        zip: (payload.addr_zip as string) || emp.address_permanent?.zip || '',
                        country: emp.address_permanent?.country || 'CZ',
                      }
                      delete payload.addr_street
                      delete payload.addr_city
                      delete payload.addr_zip
                    }
                    await updateEmployee(emp.employee_id, payload)
                    setEditing(false)
                    setEditData({})
                    loadData()
                  } catch (err) {
                    alert((err as Error).message)
                  } finally {
                    setSaving(false)
                  }
                }}
              >
                {saving ? 'Saving...' : 'Save'}
              </button>
            )}
            <button
              className="hr-btn"
              onClick={() => {
                if (editing) {
                  setEditing(false)
                  setEditData({})
                } else {
                  setEditing(true)
                  setEditData({
                    first_name: emp.first_name,
                    last_name: emp.last_name,
                    maiden_name: emp.maiden_name ?? '',
                    birth_date: emp.birth_date ?? '',
                    birth_number: emp.birth_number ?? '',
                    personal_id_type: emp.personal_id_type ?? '',
                    personal_id_number: emp.personal_id_number ?? '',
                    nationality: emp.nationality ?? '',
                    gender: emp.gender ?? '',
                    email_work: emp.email_work ?? '',
                    email_personal: emp.email_personal ?? '',
                    phone_work: emp.phone_work ?? '',
                    phone_personal: emp.phone_personal ?? '',
                    addr_street: emp.address_permanent?.street ?? '',
                    addr_city: emp.address_permanent?.city ?? '',
                    addr_zip: emp.address_permanent?.zip ?? '',
                    emergency_contact_name: emp.emergency_contact_name ?? '',
                    emergency_contact_phone: emp.emergency_contact_phone ?? '',
                    hire_date: emp.hire_date ?? '',
                    end_date: emp.end_date ?? '',
                    status: emp.status ?? '',
                    department: emp.department ?? '',
                    position: emp.position ?? '',
                    employment_type: emp.employment_type ?? '',
                    work_location: emp.work_location ?? '',
                    seniority_level: emp.seniority_level ?? '',
                    bank_account: emp.bank_account ?? '',
                    tax_residence: emp.tax_residence ?? '',
                    tax_discount_children: emp.tax_discount_children ?? '',
                    tax_discount_spouse: emp.tax_discount_spouse ?? '',
                    student_loan: emp.student_loan ?? '',
                    pension_pillar_3: emp.pension_pillar_3 ?? '',
                    pension_employer_pct: emp.pension_employer_pct ?? '',
                    health_insurer_code: emp.health_insurer_code ?? '',
                    health_insurer_valid_from: emp.health_insurer_valid_from ?? '',
                  })
                }
              }}
            >
              {editing ? 'Cancel' : 'Edit'}
            </button>
            <button
              className="hr-btn"
              style={{ color: 'var(--danger)', borderColor: 'var(--danger)' }}
              onClick={async () => {
                if (confirm(`Delete ${emp.first_name} ${emp.last_name}? This cannot be undone.`)) {
                  await deleteEmployee(emp.employee_id)
                  navigate('/hr/employees')
                }
              }}
            >
              Delete Employee
            </button>
          </div>
        )}
      </div>

      <div className="hr-tabs">
        {tabs.map(tab => (
          <button
            key={tab.key}
            className={`hr-tab ${activeTab === tab.key ? 'active' : ''}`}
            onClick={() => { setActiveTab(tab.key); sessionStorage.setItem('employee-detail-tab', tab.key) }}
          >
            {tab.label}
          </button>
        ))}
      </div>

      <div className="hr-tab-content">
        {activeTab === 'identifikace' && <TabIdentifikace emp={displayEmp} editing={editing} onChange={handleFieldChange} />}
        {activeTab === 'kontakt' && <TabKontakt emp={displayEmp} editing={editing} onChange={handleFieldChange} />}
        {activeTab === 'pracovni' && <TabPracovni emp={displayEmp} allEmployees={allEmployees} editing={editing} onChange={handleFieldChange} />}
        {activeTab === 'financni' && <TabFinancni emp={displayEmp} editing={editing} onChange={handleFieldChange} />}
        {activeTab === 'smlouvy' && <TabSmlouvy empContracts={empContracts} empDocs={empDocs} employeeId={emp.employee_id} isAdmin={isAdmin} onRefresh={loadData} />}
        {activeTab === 'mzdy' && <TabMzdy empPayroll={empPayroll} empContracts={empContracts} employeeId={emp.employee_id} isAdmin={isAdmin} onRefresh={loadData} />}
        {activeTab === 'historie_mezd' && <TabHistorieMezd empChanges={empChanges} allEmployees={allEmployees} />}
        {activeTab === 'projekty' && <TabProjekty records={empProjectHours} />}
        {activeTab === 'dokumenty' && <TabDokumenty empDocs={empDocs} empContracts={empContracts} isAdmin={isAdmin} />}
        {activeTab === 'forms' && <TabForms forms={empForms} employeeId={emp.employee_id} />}
      </div>
    </div>
  )
}
