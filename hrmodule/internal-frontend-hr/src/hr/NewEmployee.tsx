import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useHR } from './HRContext'
import { createEmployee } from './hrApi'
import type {
  PersonalIdType,
  Gender,
  ContractType,
  WorkLocation,
  SeniorityLevel,
  HealthInsurerCode,
} from './types'

interface FormData {
  // Step 1 — Employee record
  first_name: string
  last_name: string
  maiden_name: string
  birth_date: string
  birth_number: string
  personal_id_type: PersonalIdType
  personal_id_number: string
  nationality: string
  gender: Gender | ''
  email_work: string
  email_personal: string
  phone_work: string
  phone_personal: string
  street: string
  city: string
  zip: string
  country: string
  emergency_contact_name: string
  emergency_contact_phone: string
  // Step 2 — Contract
  hire_date: string
  department: string
  position: string
  employment_type: ContractType | ''
  work_location: WorkLocation | ''
  seniority_level: SeniorityLevel | ''
  contract_valid_from: string
  contract_valid_to: string
  weekly_hours: string
  notice_period_days: string
  probation_end_date: string
  gdpr_consent: boolean
  // Step 3 — ID document
  id_doc_uploaded: boolean
  // Step 4 — Health insurer
  health_insurer_code: HealthInsurerCode | ''
  health_insurer_valid_from: string
  // Step 5 — Financial
  bank_account: string
  tax_residence: string
  tax_discount_children: string
  tax_discount_spouse: boolean
  // Step 6-10 — auto/manual steps
  bozp_completed: boolean
}

const initialForm: FormData = {
  first_name: '', last_name: '', maiden_name: '', birth_date: '', birth_number: '',
  personal_id_type: 'OP', personal_id_number: '', nationality: 'CZ', gender: '',
  email_work: '', email_personal: '', phone_work: '', phone_personal: '',
  street: '', city: '', zip: '', country: 'CZ',
  emergency_contact_name: '', emergency_contact_phone: '',
  hire_date: '', department: '', position: '', employment_type: '', work_location: '', seniority_level: '',
  contract_valid_from: '', contract_valid_to: '', weekly_hours: '40', notice_period_days: '60',
  probation_end_date: '', gdpr_consent: false,
  id_doc_uploaded: false,
  health_insurer_code: '', health_insurer_valid_from: '',
  bank_account: '', tax_residence: 'CZ', tax_discount_children: '0', tax_discount_spouse: false,
  bozp_completed: false,
}

const steps = [
  { num: 1, label: 'Personal details & contact' },
  { num: 2, label: 'Contract & job assignment' },
  { num: 3, label: 'Identity document' },
  { num: 4, label: 'Health insurance' },
  { num: 5, label: 'Bank account & taxes' },
  { num: 6, label: 'OHS & GDPR' },
]

function getChecklist(form: FormData) {
  return {
    employee_record_complete: !!(form.first_name && form.last_name && form.birth_date && form.birth_number && form.personal_id_number && form.email_work && form.phone_work && form.street && form.city && form.zip),
    contract_uploaded_signed: !!(form.employment_type && form.contract_valid_from && form.weekly_hours && form.notice_period_days),
    gdpr_consent_signed: form.gdpr_consent,
    health_insurer_registered: !!(form.health_insurer_code && form.health_insurer_valid_from),
    bank_tax_filled: !!(form.bank_account && form.tax_residence),
    bozp_completed: form.bozp_completed,
    work_email_active: !!form.email_work,
  }
}

export default function NewEmployee() {
  const navigate = useNavigate()
  const { role } = useHR()
  const [step, setStep] = useState(1)
  const [form, setForm] = useState<FormData>(initialForm)
  const [submitted, setSubmitted] = useState(false)
  const [errors, setErrors] = useState<string[]>([])

  if (role !== 'hr_admin') {
    return (
      <div className="hr-page">
        <p className="hr-empty">Only HR Admin can add employees</p>
        <button className="hr-btn" onClick={() => navigate('/hr/employees')}>Back</button>
      </div>
    )
  }

  const update = (field: keyof FormData, value: string | boolean) => {
    setForm(prev => ({ ...prev, [field]: value }))
  }

  const validateStep = (): string[] => {
    const errs: string[] = []
    if (step === 1) {
      if (!form.first_name) errs.push('First name is required')
      if (!form.last_name) errs.push('Last name is required')
    }
    return errs
  }

  const nextStep = () => {
    const errs = validateStep()
    setErrors(errs)
    if (errs.length === 0 && step < steps.length) setStep(step + 1)
  }

  const prevStep = () => {
    setErrors([])
    if (step > 1) setStep(step - 1)
  }

  const handleSubmit = async () => {
    const errs = validateStep()
    setErrors(errs)
    if (errs.length > 0) return
    try {
      const hasAddr = form.street || form.city || form.zip
      await createEmployee({
        first_name: form.first_name,
        last_name: form.last_name,
        maiden_name: form.maiden_name || null,
        birth_date: form.birth_date || null,
        birth_number: form.birth_number || null,
        personal_id_type: form.personal_id_type || null,
        personal_id_number: form.personal_id_number || null,
        nationality: form.nationality || null,
        gender: form.gender || null,
        email_work: form.email_work || null,
        email_personal: form.email_personal || null,
        phone_work: form.phone_work || null,
        phone_personal: form.phone_personal || null,
        address_permanent: hasAddr ? { street: form.street, city: form.city, zip: form.zip, country: form.country } : null,
        emergency_contact_name: form.emergency_contact_name || null,
        emergency_contact_phone: form.emergency_contact_phone || null,
        hire_date: form.hire_date || null,
        department: form.department || null,
        position: form.position || null,
        employment_type: form.employment_type || null,
        work_location: form.work_location || null,
        seniority_level: form.seniority_level || null,
        bank_account: form.bank_account || null,
        tax_residence: form.tax_residence || null,
        tax_discount_children: form.tax_discount_children ? parseInt(form.tax_discount_children) : null,
        tax_discount_spouse: form.tax_discount_spouse || null,
        health_insurer_code: form.health_insurer_code || null,
        health_insurer_valid_from: form.health_insurer_valid_from || null,
      })
      setSubmitted(true)
    } catch (err) {
      setErrors([(err as Error).message])
    }
  }

  if (submitted) {
    const checklist = getChecklist(form)
    const items = [
      { label: 'Employee record filled completely', done: checklist.employee_record_complete },
      { label: 'Contract uploaded and signed by both parties', done: checklist.contract_uploaded_signed },
      { label: 'GDPR consent signed', done: checklist.gdpr_consent_signed },
      { label: 'Health insurer set and registration submitted', done: checklist.health_insurer_registered },
      { label: 'Bank account and tax attributes filled', done: checklist.bank_tax_filled },
      { label: 'OHS training completed and attendance sheet uploaded', done: checklist.bozp_completed },
      { label: 'Work email and access active', done: checklist.work_email_active },
    ]
    const completed = items.filter(i => i.done).length

    return (
      <div className="hr-page">
        <h2>Employee onboarding — {form.first_name} {form.last_name}</h2>
        <p className="hr-hint">Employee saved (mock). Onboarding checklist:</p>
        <div className="hr-onboarding-progress">
          <div className="hr-progress-bar">
            <div className="hr-progress-fill" style={{ width: `${(completed / items.length) * 100}%` }} />
          </div>
          <span className="hr-progress-text">{completed}/{items.length} completed</span>
        </div>
        <ul className="hr-checklist">
          {items.map((item, i) => (
            <li key={i} className={`hr-checklist-item ${item.done ? 'done' : ''}`}>
              <span className="hr-check">{item.done ? '\u2705' : '\u2B1C'}</span>
              <span>{item.label}</span>
            </li>
          ))}
        </ul>
        <button className="hr-btn-primary" onClick={() => navigate('/hr/employees')} style={{ marginTop: '1.5em' }}>
          Back to employee list
        </button>
      </div>
    )
  }

  return (
    <div className="hr-page">
      <div className="hr-page-header">
        <div className="hr-detail-title">
          <button className="hr-btn-back" onClick={() => navigate('/hr/employees')}>&larr;</button>
          <h2>New employee — P-01 Onboarding</h2>
        </div>
      </div>

      <div className="hr-steps">
        {steps.map(s => (
          <div key={s.num} className={`hr-step ${step === s.num ? 'active' : ''} ${step > s.num ? 'completed' : ''}`}>
            <span className="hr-step-num">{step > s.num ? '\u2713' : s.num}</span>
            <span className="hr-step-label">{s.label}</span>
          </div>
        ))}
      </div>

      {errors.length > 0 && (
        <div className="hr-errors">
          {errors.map((err, i) => <p key={i}>{err}</p>)}
        </div>
      )}

      <div className="hr-form">
        {step === 1 && (
          <>
            <h3>Step 1: Personal details & contact</h3>
            <div className="hr-form-grid">
              <label>First name *<input className="hr-input" value={form.first_name} onChange={e => update('first_name', e.target.value)} /></label>
              <label>Last name *<input className="hr-input" value={form.last_name} onChange={e => update('last_name', e.target.value)} /></label>
              <label>Maiden name<input className="hr-input" value={form.maiden_name} onChange={e => update('maiden_name', e.target.value)} /></label>
              <label>Date of birth *<input className="hr-input" type="date" value={form.birth_date} onChange={e => update('birth_date', e.target.value)} /></label>
              <label>Birth number *<input className="hr-input" value={form.birth_number} onChange={e => update('birth_number', e.target.value)} /></label>
              <label>Document type *
                <select className="hr-select" value={form.personal_id_type} onChange={e => update('personal_id_type', e.target.value)}>
                  <option value="OP">ID card</option>
                  <option value="pas">Passport</option>
                  <option value="povolení k pobytu">Residence permit</option>
                </select>
              </label>
              <label>Document number *<input className="hr-input" value={form.personal_id_number} onChange={e => update('personal_id_number', e.target.value)} /></label>
              <label>Nationality<input className="hr-input" value={form.nationality} onChange={e => update('nationality', e.target.value)} /></label>
              <label>Gender
                <select className="hr-select" value={form.gender} onChange={e => update('gender', e.target.value)}>
                  <option value="">—</option>
                  <option value="muž">Male</option>
                  <option value="žena">Female</option>
                  <option value="neuvedeno">Not specified</option>
                </select>
              </label>
              <label>Work email *<input className="hr-input" type="email" value={form.email_work} onChange={e => update('email_work', e.target.value)} /></label>
              <label>Personal email<input className="hr-input" type="email" value={form.email_personal} onChange={e => update('email_personal', e.target.value)} /></label>
              <label>Work phone *<input className="hr-input" value={form.phone_work} onChange={e => update('phone_work', e.target.value)} /></label>
              <label>Personal phone<input className="hr-input" value={form.phone_personal} onChange={e => update('phone_personal', e.target.value)} /></label>
            </div>
            <h4>Permanent address</h4>
            <div className="hr-form-grid">
              <label>Street *<input className="hr-input" value={form.street} onChange={e => update('street', e.target.value)} /></label>
              <label>City *<input className="hr-input" value={form.city} onChange={e => update('city', e.target.value)} /></label>
              <label>ZIP code *<input className="hr-input" value={form.zip} onChange={e => update('zip', e.target.value)} /></label>
              <label>Country<input className="hr-input" value={form.country} onChange={e => update('country', e.target.value)} /></label>
            </div>
            <h4>Emergency contact</h4>
            <div className="hr-form-grid">
              <label>Contact name<input className="hr-input" value={form.emergency_contact_name} onChange={e => update('emergency_contact_name', e.target.value)} /></label>
              <label>Phone<input className="hr-input" value={form.emergency_contact_phone} onChange={e => update('emergency_contact_phone', e.target.value)} /></label>
            </div>
          </>
        )}

        {step === 2 && (
          <>
            <h3>Step 2: Contract & job assignment</h3>
            <div className="hr-form-grid">
              <label>Hire date *<input className="hr-input" type="date" value={form.hire_date} onChange={e => update('hire_date', e.target.value)} /></label>
              <label>Department *<input className="hr-input" value={form.department} onChange={e => update('department', e.target.value)} /></label>
              <label>Position *<input className="hr-input" value={form.position} onChange={e => update('position', e.target.value)} /></label>
              <label>Employment type *
                <select className="hr-select" value={form.employment_type} onChange={e => update('employment_type', e.target.value)}>
                  <option value="">— Select —</option>
                  <option value="HPP">HPP — monthly salary</option>
                  <option value="DPP">DPP — hourly rate</option>
                  <option value="B2B">B2B — hourly rate + retainer</option>
                </select>
              </label>
              <label>Work location
                <select className="hr-select" value={form.work_location} onChange={e => update('work_location', e.target.value)}>
                  <option value="">—</option>
                  <option value="office">Office</option>
                  <option value="remote">Remote</option>
                  <option value="hybrid">Hybrid</option>
                </select>
              </label>
              <label>Seniority
                <select className="hr-select" value={form.seniority_level} onChange={e => update('seniority_level', e.target.value)}>
                  <option value="">—</option>
                  <option value="junior">Junior</option>
                  <option value="mid">Mid</option>
                  <option value="senior">Senior</option>
                  <option value="lead">Lead</option>
                  <option value="manager">Manager</option>
                </select>
              </label>
              <label>Contract valid from *<input className="hr-input" type="date" value={form.contract_valid_from} onChange={e => update('contract_valid_from', e.target.value)} /></label>
              <label>Contract valid to<input className="hr-input" type="date" value={form.contract_valid_to} onChange={e => update('contract_valid_to', e.target.value)} /></label>
              <label>Weekly hours *<input className="hr-input" type="number" value={form.weekly_hours} onChange={e => update('weekly_hours', e.target.value)} /></label>
              <label>Notice period (days) *<input className="hr-input" type="number" value={form.notice_period_days} onChange={e => update('notice_period_days', e.target.value)} /></label>
              <label>Probation end date<input className="hr-input" type="date" value={form.probation_end_date} onChange={e => update('probation_end_date', e.target.value)} /></label>
            </div>
          </>
        )}

        {step === 3 && (
          <>
            <h3>Step 3: Identity document</h3>
            <p className="hr-hint">Upload a copy of the employee's identity document (ID card / passport / residence permit).</p>
            <div className="hr-form-grid">
              <label className="hr-checkbox-label">
                <input type="checkbox" checked={form.id_doc_uploaded} onChange={e => update('id_doc_uploaded', e.target.checked)} />
                Document uploaded (simulation — upload in next iteration)
              </label>
            </div>
          </>
        )}

        {step === 4 && (
          <>
            <h3>Step 4: Health insurance</h3>
            <div className="hr-form-grid">
              <label>Health insurer *
                <select className="hr-select" value={form.health_insurer_code} onChange={e => update('health_insurer_code', e.target.value)}>
                  <option value="">— Select —</option>
                  <option value="111">111 — VZP</option>
                  <option value="201">201 — VoZP</option>
                  <option value="205">205 — ČPZP</option>
                  <option value="207">207 — OZP</option>
                  <option value="209">209 — ZPŠ</option>
                  <option value="211">211 — ZPMV</option>
                  <option value="213">213 — RBP</option>
                </select>
              </label>
              <label>Registration valid from *<input className="hr-input" type="date" value={form.health_insurer_valid_from} onChange={e => update('health_insurer_valid_from', e.target.value)} /></label>
            </div>
          </>
        )}

        {step === 5 && (
          <>
            <h3>Step 5: Bank account & tax attributes</h3>
            <div className="hr-form-grid">
              <label>Bank account (IBAN) *<input className="hr-input" value={form.bank_account} onChange={e => update('bank_account', e.target.value)} /></label>
              <label>Tax residence country *<input className="hr-input" value={form.tax_residence} onChange={e => update('tax_residence', e.target.value)} /></label>
              <label>Number of children (tax credit)<input className="hr-input" type="number" min="0" value={form.tax_discount_children} onChange={e => update('tax_discount_children', e.target.value)} /></label>
              <label className="hr-checkbox-label">
                <input type="checkbox" checked={form.tax_discount_spouse} onChange={e => update('tax_discount_spouse', e.target.checked)} />
                Spouse tax discount
              </label>
            </div>
          </>
        )}

        {step === 6 && (
          <>
            <h3>Step 6: OHS training & GDPR consent</h3>
            <div className="hr-form-grid">
              <label className="hr-checkbox-label">
                <input type="checkbox" checked={form.bozp_completed} onChange={e => update('bozp_completed', e.target.checked)} />
                OHS training completed and attendance sheet uploaded
              </label>
              <label className="hr-checkbox-label">
                <input type="checkbox" checked={form.gdpr_consent} onChange={e => update('gdpr_consent', e.target.checked)} />
                GDPR consent signed by employee
              </label>
            </div>
            <p className="hr-hint">Steps 6-8 (social security/health insurance registration, welcome email, IT access) will be automated in the next iteration.</p>
          </>
        )}
      </div>

      <div className="hr-form-actions">
        {step > 1 && <button className="hr-btn" onClick={prevStep}>Back</button>}
        {step < steps.length && <button className="hr-btn-primary" onClick={nextStep}>Next</button>}
        {step === steps.length && <button className="hr-btn-primary" onClick={handleSubmit}>Save employee</button>}
      </div>
    </div>
  )
}
