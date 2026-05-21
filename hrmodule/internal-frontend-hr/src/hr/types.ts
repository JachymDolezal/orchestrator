export interface Address {
  street: string
  city: string
  zip: string
  country: string
}

export type PersonalIdType = 'OP' | 'pas' | 'povolení k pobytu'
export type Gender = 'muž' | 'žena' | 'neuvedeno'
export type EmployeeStatus = 'Probation' | 'Employed' | 'Suspended' | 'Dismissed' | 'Resigned'
export type ContractType = 'HPP' | 'DPP' | 'DPČ' | 'B2B' | 'INTERNSHIP'
export type WorkLocation = 'office' | 'remote' | 'hybrid'
export type SeniorityLevel = 'junior' | 'mid' | 'senior' | 'lead' | 'manager'
export type HealthInsurerCode = '111' | '201' | '205' | '207' | '209' | '211' | '213'
export type BonusType = 'výkonnostní' | 'roční' | 'projektový' | 'jiný'
export type SalaryChangeReason = 'roční navýšení' | 'povýšení' | 'změna úvazku' | 'mimořádné'
export type SalaryCurrency = 'CZK' | 'EUR' | 'USD'
export type DocType =
  | 'smlouva'
  | 'dodatek'
  | 'vyplatni_paska'
  | 'potvrzeni_prijmu'
  | 'bozp_souhlas'
  | 'gdpr_souhlas'
  | 'zaporny_list'
  | 'doklad_totoznosti'
  | 'jine'

export interface Employee {
  employee_id: string
  first_name: string
  last_name: string
  maiden_name?: string
  birth_date?: string
  birth_number?: string
  personal_id_type?: PersonalIdType
  personal_id_number?: string
  nationality?: string
  gender?: Gender
  photo?: string

  email_work?: string
  email_personal?: string
  phone_work?: string
  phone_personal?: string
  address_permanent?: Address
  address_mailing?: Address
  emergency_contact_name?: string
  emergency_contact_phone?: string

  hire_date?: string
  end_date?: string
  status: EmployeeStatus
  department?: string
  position?: string
  manager_id?: string
  employment_type?: string
  contract_types?: ContractType[]
  work_location?: WorkLocation
  seniority_level?: SeniorityLevel

  bank_account?: string
  tax_residence?: string
  tax_discount_children?: number
  tax_discount_spouse?: boolean
  student_loan?: boolean
  pension_pillar_3?: boolean
  pension_employer_pct?: number
  health_insurer_code?: HealthInsurerCode
  health_insurer_valid_from?: string
  title?: string
  birth_place?: string
  work_addr_street?: string
  work_addr_city?: string
  work_addr_zip?: string
  ico?: string
  epc?: string
  iban?: string
  swift?: string
  discord_name?: string
}

export interface ContractTemplate {
  id: string
  name: string
  body: string
  selection_rules: { contract_type?: string; rate_type?: string }
  is_active: boolean
  created_at: string
  updated_at: string
}

export interface TemplateVariable {
  key: string
  placeholder: string
  source: string
  field: string
  label: string
}

export interface Company {
  id: string
  name: string
  short_code?: string
  full_name: string
  ico?: string
  address?: string
  contact_person?: string
  contact_email?: string
  contact_phone?: string
  is_active: boolean
  created_at: string
}

export interface Workflow {
  id: string
  name: string
  body: string
  is_active: boolean
  created_at: string
  updated_at: string
}

export interface Amendment {
  amendment_id: string
  valid_from: string
  description: string
  document_file?: string
}

export interface Contract {
  contract_id: string
  employee_id: string
  employer?: string
  contract_type?: ContractType
  valid_from?: string
  valid_to?: string
  weekly_hours: number
  notice_period_days: number
  probation_end_date?: string
  non_compete_months?: number
  remote_allowed?: boolean
  hourly_rate?: number
  monthly_rate?: number
  rate_currency?: string
  signed_date?: string
  document_file?: string
  gdpr_consent: boolean
  amendments: Amendment[]
}

export interface PayrollRecord {
  payroll_id: string
  employee_id: string
  period_year: number
  period_month: number
  gross_salary: number
  salary_currency: SalaryCurrency
  bonus?: number
  bonus_type?: BonusType
  overtime_pay?: number
  tax_deducted: number
  social_insurance_employee: number
  social_insurance_employer: number
  health_insurance_employee: number
  health_insurance_employer: number
  net_salary: number
  payment_date: string
  hours?: number
  hourly_rate?: number
  company?: string
  contract_type?: string
  payslip_file?: string
}

export interface SalaryChange {
  change_id: string
  employee_id: string
  change_date: string
  old_gross: number
  new_gross: number
  reason: SalaryChangeReason
  approved_by: string
  note?: string
}

export interface EmployeeDocument {
  document_id: string
  employee_id: string
  contract_id?: string
  doc_type: DocType
  file: string
  uploaded_at: string
  expiry_date?: string
  signed_by_employee?: boolean
  signed_by_hr?: boolean
  note?: string
}

export interface CompensationItem {
  employee_id: string
  contract_id: string
  first_name: string
  last_name: string
  department?: string
  position?: string
  contract_type?: ContractType
  employer?: string
  hourly_rate?: number
  monthly_rate?: number
  rate_currency?: string
}

export interface TogglWorkspace {
  id: number
  name: string
}

export interface TogglMember {
  user_id: number
  name: string | null
  email: string | null
}

export interface TogglCompanyHours {
  company: string
  dpp: boolean
  total_seconds: number
  total_hours: number
  entries_count: number
}

export interface TogglTimeEntrySummary {
  user_id: number
  name: string | null
  email: string | null
  total_seconds: number
  total_hours: number
  entries_count: number
  by_company: TogglCompanyHours[]
}

export interface TogglSyncResult {
  workspace_name: string
  period_start: string
  period_end: string
  members: TogglTimeEntrySummary[]
  total_hours: number
  quota_remaining: number | null
  quota_resets_in: number | null
}

export interface TogglProjectHours {
  project_name: string
  total_seconds: number
  total_hours: number
}

export interface TogglProjectMember {
  user_id: number
  name: string | null
  email: string | null
  total_seconds: number
  total_hours: number
  by_project: TogglProjectHours[]
}

export interface TogglProjectsResult {
  workspace_name: string
  period_start: string
  period_end: string
  members: TogglProjectMember[]
  projects: string[]
  total_hours: number
  saved_count: number
  quota_remaining: number | null
  quota_resets_in: number | null
}

export interface EmployeeProjectHoursRecord {
  period_year: number
  period_month: number
  project_name: string
  total_hours: number
}

export interface PayrollLine {
  employee_id: string
  employee_name: string
  contract_type: string
  employer: string
  company: string
  hourly_rate: number | null
  hours: number
  amount: number | null
  currency: string
}

export interface CalculatePayrollsResult {
  workspace_name: string
  period_year: number
  period_month: number
  lines: PayrollLine[]
  saved_count: number
  quota_remaining: number | null
  quota_resets_in: number | null
}

export type HRRole = 'hr_admin' | 'employee'

export interface OnboardingChecklist {
  employee_record_complete: boolean
  contract_uploaded_signed: boolean
  gdpr_consent_signed: boolean
  health_insurer_registered: boolean
  bank_tax_filled: boolean
  bozp_completed: boolean
  work_email_active: boolean
}
