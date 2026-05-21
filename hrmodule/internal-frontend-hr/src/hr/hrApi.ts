import { backend } from '../api'
import type {
  Employee,
  Contract,
  PayrollRecord,
  SalaryChange,
  EmployeeDocument,
  CompensationItem,
  TogglSyncResult,
  TogglProjectsResult,
  CalculatePayrollsResult,
  EmployeeProjectHoursRecord,
} from './types'

interface EmployeesResponse {
  employees: Employee[]
}

interface ContractsResponse {
  contracts: Contract[]
}

interface PayrollResponse {
  payroll: PayrollRecord[]
}

interface SalaryChangesResponse {
  salary_changes: SalaryChange[]
}

interface DocumentsResponse {
  documents: EmployeeDocument[]
}

interface CompensationResponse {
  compensation: CompensationItem[]
}

function mapEmployee(raw: Record<string, unknown>): Employee {
  const e = raw as Record<string, unknown>
  const addr = e.address_permanent as Record<string, string> | null
  const mail = e.address_mailing as Record<string, string> | null
  return {
    ...e,
    address_permanent: addr ? {
      street: addr.street,
      city: addr.city,
      zip: addr.zip,
      country: addr.country,
    } : undefined,
    address_mailing: mail ? {
      street: mail.street,
      city: mail.city,
      zip: mail.zip,
      country: mail.country,
    } : undefined,
  } as Employee
}

export async function fetchEmployees(): Promise<Employee[]> {
  const data = await backend.get<EmployeesResponse>('/hr/employees')
  return data.employees.map(e => mapEmployee(e as unknown as Record<string, unknown>))
}

export async function fetchEmployee(id: string): Promise<Employee> {
  const raw = await backend.get<Record<string, unknown>>(`/hr/employees/${id}`)
  return mapEmployee(raw)
}

export async function createEmployee(data: Record<string, unknown>): Promise<Employee> {
  const raw = await backend.post<Record<string, unknown>>('/hr/employees', data)
  return mapEmployee(raw)
}

export async function fetchContracts(employeeId: string): Promise<Contract[]> {
  const data = await backend.get<ContractsResponse>(`/hr/employees/${employeeId}/contracts`)
  return data.contracts
}

export async function fetchPayroll(employeeId: string): Promise<PayrollRecord[]> {
  const data = await backend.get<PayrollResponse>(`/hr/employees/${employeeId}/payroll`)
  return data.payroll
}

export async function fetchSalaryChanges(employeeId: string): Promise<SalaryChange[]> {
  const data = await backend.get<SalaryChangesResponse>(`/hr/employees/${employeeId}/salary-changes`)
  return data.salary_changes
}

export async function fetchDocuments(employeeId: string): Promise<EmployeeDocument[]> {
  const data = await backend.get<DocumentsResponse>(`/hr/employees/${employeeId}/documents`)
  return data.documents
}

export async function deleteAllEmployees(): Promise<void> {
  await backend.delete('/hr/employees')
}

export async function deleteEmployee(employeeId: string): Promise<void> {
  await backend.delete(`/hr/employees/${employeeId}`)
}

export async function updateEmployee(employeeId: string, data: Record<string, unknown>): Promise<Employee> {
  const raw = await backend.put<Record<string, unknown>>(`/hr/employees/${employeeId}`, data)
  return mapEmployee(raw)
}

export async function createContract(employeeId: string, data: Record<string, unknown>): Promise<Contract> {
  return backend.post<Contract>(`/hr/employees/${employeeId}/contracts`, data)
}

export async function updateContract(employeeId: string, contractId: string, data: Record<string, unknown>): Promise<Contract> {
  return backend.put<Contract>(`/hr/employees/${employeeId}/contracts/${contractId}`, data)
}

export async function deleteContract(employeeId: string, contractId: string): Promise<void> {
  await backend.delete(`/hr/employees/${employeeId}/contracts/${contractId}`)
}

export async function createPayroll(employeeId: string, data: Record<string, unknown>): Promise<PayrollRecord> {
  return backend.post<PayrollRecord>(`/hr/employees/${employeeId}/payroll`, data)
}

export async function fetchCompensation(): Promise<CompensationItem[]> {
  const data = await backend.get<CompensationResponse>('/hr/compensation')
  return data.compensation
}

export async function startTogglSyncTask(year: number, month: number, yearTo?: number, monthTo?: number): Promise<{ task_id: string }> {
  const params = `year=${year}&month=${month}${yearTo != null ? `&year_to=${yearTo}&month_to=${monthTo}` : ''}`
  return backend.post<{ task_id: string }>(`/hr/toggl/sync?${params}`)
}

export async function getTogglSyncResult(taskId: string): Promise<TogglSyncResult> {
  return backend.get<TogglSyncResult>(`/hr/toggl/sync-result/${taskId}`)
}

export async function startTogglProjectsTask(year: number, month: number, yearTo?: number, monthTo?: number, save?: boolean): Promise<{ task_id: string }> {
  const params = `year=${year}&month=${month}${yearTo != null ? `&year_to=${yearTo}&month_to=${monthTo}` : ''}${save ? '&save=true' : ''}`
  return backend.post<{ task_id: string }>(`/hr/toggl/projects?${params}`)
}

export interface TaskLog { level: string; message: string; ts: string }
export interface TaskStatus { status: string; logs: TaskLog[]; log_count: number }

export async function getTogglTaskStatus(taskId: string, after: number = 0): Promise<TaskStatus> {
  return backend.get<TaskStatus>(`/hr/toggl/task/${taskId}?after=${after}`)
}

export async function downloadCsv(path: string, filename: string): Promise<void> {
  const token = await import('../api').then(m => m.getAccessToken())
  const headers: Record<string, string> = {}
  if (token) headers['Authorization'] = `Bearer ${token}`
  const resp = await fetch(`${backend.baseUrl}${path}`, { headers })
  if (!resp.ok) throw new Error(`HTTP ${resp.status}`)
  const blob = await resp.blob()
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  a.click()
  URL.revokeObjectURL(url)
}

export interface CsvImportResult { imported: number; year_from?: number; month_from?: number; year_to?: number; month_to?: number }

export async function importProjectsCsv(file: File): Promise<CsvImportResult> {
  return backend.uploadFile<CsvImportResult>('/hr/toggl/import-projects-csv', file)
}



export async function importTimesheetsCsv(file: File): Promise<CsvImportResult> {
  return backend.uploadFile<CsvImportResult>('/hr/toggl/import-timesheets-csv', file)
}

export async function fetchProjectHours(employeeId: string): Promise<EmployeeProjectHoursRecord[]> {
  const data = await backend.get<{ project_hours: EmployeeProjectHoursRecord[] }>(`/hr/employees/${employeeId}/project-hours`)
  return data.project_hours
}

export interface PersonOption {
  employee_id: string
  name: string
}

export interface ResourceAllocationData {
  weeks: string[]
  series: { project: string; values: number[] }[]
  people?: PersonOption[]
}

export async function fetchResourceAllocation(employeeIds?: string[]): Promise<ResourceAllocationData> {
  const params = employeeIds !== undefined ? `?employee_ids=${employeeIds.join(',')}` : ''
  return backend.get<ResourceAllocationData>(`/hr/resource-allocation${params}`)
}

export async function fetchProjectCosts(employeeIds?: string[]): Promise<ResourceAllocationData> {
  const params = employeeIds !== undefined ? `?employee_ids=${employeeIds.join(',')}` : ''
  return backend.get<ResourceAllocationData>(`/hr/project-costs${params}`)
}

export interface ProjectRevenueRow {
  project: string
  months: Record<string, number>
  total: number
}

export interface ProjectRevenueData {
  months: string[]
  rows: ProjectRevenueRow[]
  col_totals: Record<string, number>
  grand_total: number
}

export async function importProjectRevenue(file: File): Promise<{ imported: number }> {
  return backend.uploadFile<{ imported: number }>('/hr/project-revenue/import-csv', file)
}

export interface ProjectMappingItem {
  toggl_project: string
  revenue_label: string | null
}

export interface ProjectMappingData {
  mappings: ProjectMappingItem[]
  revenue_labels: string[]
}

export async function fetchProjectMapping(): Promise<ProjectMappingData> {
  return backend.get<ProjectMappingData>('/hr/project-mapping')
}

export async function saveProjectMapping(mappings: ProjectMappingItem[]): Promise<{ saved: number }> {
  return backend.put<{ saved: number }>('/hr/project-mapping', mappings)
}

export interface ProfitabilityCustomer {
  label: string
  revenue: Record<string, number>
  cost: Record<string, number>
  profit: Record<string, number>
  margin: Record<string, number | null>
  total_revenue: number
  total_cost: number
  total_profit: number
  total_margin: number | null
}

export interface ProfitabilityData {
  months: string[]
  customers: ProfitabilityCustomer[]
  internal_cost: Record<string, number>
  product_cost: Record<string, number>
  totals_revenue: Record<string, number>
  totals_cost: Record<string, number>
}

export async function fetchProfitability(): Promise<ProfitabilityData> {
  return backend.get<ProfitabilityData>('/hr/project-profitability')
}

export interface ContractTimelineItem {
  contract_id: string
  employee_id: string
  employee_name: string
  employer: string
  contract_type: string
  valid_from: string | null
  valid_to: string | null
  hourly_rate: number | null
  monthly_rate: number | null
  rate_currency: string
}

export interface ContractTimelineData {
  contracts: ContractTimelineItem[]
  people: string[]
}

export async function fetchContractTimeline(): Promise<ContractTimelineData> {
  return backend.get<ContractTimelineData>('/hr/contract-timeline')
}

export interface DashboardKPIs {
  people: { active_employees: number; active_contracts: number; b2b_count: number; dpp_count: number; avg_rate: number }
  projects: { total_hours: number; active_projects: number }
  financials: { revenue: number; cost: number; profit: number; margin: number | null }
  ytd: { revenue: number; cost: number; profit: number; margin: number | null; hours: number; year: number }
  rev_cost_chart: { months: string[]; revenue: number[]; cost: number[] }
  project_mix: { project: string; hours: number }[]
  top_profit: { label: string; revenue: number; cost: number; profit: number }[]
  team_util: { name: string; hours: number }[]
}

export async function fetchDashboardKPIs(): Promise<DashboardKPIs> {
  return backend.get<DashboardKPIs>('/hr/dashboard-kpis')
}

export async function uploadDocument(employeeId: string, file: File, docType: string, contractId?: string, note?: string): Promise<EmployeeDocument> {
  const formData = new FormData()
  formData.append('file', file)
  // Add query params to URL
  const params = `doc_type=${encodeURIComponent(docType)}${contractId ? `&contract_id=${contractId}` : ''}${note ? `&note=${encodeURIComponent(note)}` : ''}`
  return backend.uploadFile<EmployeeDocument>(`/hr/employees/${employeeId}/documents/upload?${params}`, file)
}

export function getDocumentPreviewUrl(documentId: string): string {
  return `${backend.baseUrl}/hr/documents/${documentId}/preview`
}

export async function deleteDocument(documentId: string): Promise<void> {
  await backend.delete(`/hr/documents/${documentId}`)
}

// Contract templates, companies, workflows
import type { ContractTemplate, TemplateVariable, Company, Workflow } from './types'

export async function fetchCompanies(): Promise<Company[]> {
  return backend.get<Company[]>('/hr/companies')
}

export async function createCompany(data: Partial<Company>): Promise<Company> {
  return backend.post<Company>('/hr/companies', data)
}

export async function updateCompany(id: string, data: Partial<Company>): Promise<Company> {
  return backend.put<Company>(`/hr/companies/${id}`, data)
}

export async function deleteCompany(id: string): Promise<void> {
  await backend.delete(`/hr/companies/${id}`)
}

// Workflows
export async function fetchWorkflows(): Promise<Workflow[]> {
  return backend.get<Workflow[]>('/hr/workflows')
}

export async function createWorkflow(data: Partial<Workflow>): Promise<Workflow> {
  return backend.post<Workflow>('/hr/workflows', data)
}

export async function updateWorkflow(id: string, data: Partial<Workflow>): Promise<Workflow> {
  return backend.put<Workflow>(`/hr/workflows/${id}`, data)
}

export async function deleteWorkflow(id: string): Promise<void> {
  await backend.delete(`/hr/workflows/${id}`)
}

export async function fetchContractTemplates(): Promise<ContractTemplate[]> {
  return backend.get<ContractTemplate[]>('/hr/contract-templates')
}

export async function createContractTemplate(data: Partial<ContractTemplate>): Promise<ContractTemplate> {
  return backend.post<ContractTemplate>('/hr/contract-templates', data)
}

export async function updateContractTemplate(id: string, data: Partial<ContractTemplate>): Promise<ContractTemplate> {
  return backend.put<ContractTemplate>(`/hr/contract-templates/${id}`, data)
}

export async function deleteContractTemplate(id: string): Promise<void> {
  await backend.delete(`/hr/contract-templates/${id}`)
}

export async function fetchTemplateVariables(): Promise<TemplateVariable[]> {
  return backend.get<TemplateVariable[]>('/hr/contract-templates/variables')
}

export interface GenerateDocumentResponse {
  template_id: string
  template_name: string
  preview_markdown: string
  variables: Record<string, string>
}

export async function generateContractDocument(employeeId: string, contractId: string, templateId?: string, docType: string = 'contract'): Promise<GenerateDocumentResponse> {
  return backend.post<GenerateDocumentResponse>(
    `/hr/employees/${employeeId}/contracts/${contractId}/generate-document`,
    { template_id: templateId || null, doc_type: docType },
  )
}

export async function saveContractDocumentPdf(employeeId: string, contractId: string, markdown: string, templateName: string, docType: string = 'contract'): Promise<{ document_id: string; file: string }> {
  return backend.post(`/hr/employees/${employeeId}/contracts/${contractId}/save-document-pdf`, {
    markdown,
    template_name: templateName,
    doc_type: docType,
  })
}

// Employee forms
export interface EmployeeForm {
  candidate_id: string
  template_name: string
  status: string
  submitted_at: string | null
  created_at: string
}

export async function fetchEmployeeForms(employeeId: string): Promise<EmployeeForm[]> {
  return backend.get<EmployeeForm[]>(`/hr/employees/${employeeId}/forms`)
}

export function getFormPdfUrl(employeeId: string, candidateId: string): string {
  return `${backend.baseUrl}/hr/employees/${employeeId}/forms/${candidateId}/pdf`
}

// Onboarding
export interface OnboardingTemplateData {
  id: string
  name: string
  sections: OnboardingSection[]
  is_active: boolean
}

export interface OnboardingSection {
  key: string
  title: string
  enabled: boolean
  fields: OnboardingField[]
}

export interface OnboardingField {
  key: string
  label: string
  type: string
  required: boolean
  maps_to: string | null
  options?: { value: string; label: string }[]
  enabled?: boolean
}

export interface OnboardingCandidateData {
  id: string
  template_id: string
  name: string
  email: string
  token: string
  status: string
  expires_at: string
  answers: Record<string, unknown> | null
  employee_id: string | null
  created_at: string
  submitted_at: string | null
}

export async function fetchOnboardingTemplate(): Promise<OnboardingTemplateData> {
  return backend.get<OnboardingTemplateData>('/hr/onboarding/template')
}

export async function updateOnboardingTemplate(id: string, sections: OnboardingSection[]): Promise<OnboardingTemplateData> {
  return backend.put<OnboardingTemplateData>(`/hr/onboarding/template/${id}`, { sections })
}

export async function fetchOnboardingCandidates(): Promise<OnboardingCandidateData[]> {
  return backend.get<OnboardingCandidateData[]>('/hr/onboarding/candidates')
}

export interface InviteData {
  name: string
  email: string
  expires_days?: number
  start_date?: string
  end_date?: string
  hourly_rate?: number
  monthly_rate?: number
  rate_currency?: string
  position?: string
  supervisor?: string
}

export async function inviteCandidate(data: InviteData): Promise<OnboardingCandidateData> {
  return backend.post<OnboardingCandidateData>('/hr/onboarding/candidates/invite', data)
}

export async function fetchCandidate(id: string): Promise<OnboardingCandidateData> {
  return backend.get<OnboardingCandidateData>(`/hr/onboarding/candidates/${id}`)
}

export async function deleteCandidate(id: string): Promise<void> {
  await backend.delete(`/hr/onboarding/candidates/${id}`)
}

export async function createEmployeeFromCandidate(id: string): Promise<{ employee_id: string }> {
  return backend.post<{ employee_id: string }>(`/hr/onboarding/candidates/${id}/create-employee`)
}

export async function fetchProjectRevenue(): Promise<ProjectRevenueData> {
  return backend.get<ProjectRevenueData>('/hr/project-revenue')
}

export interface TeamAllocationData {
  weeks: string[]
  people: string[]
  projects: string[]
  bubbles: { person: string; week: string; project: string; hours: number }[]
}

export async function fetchTeamAllocation(): Promise<TeamAllocationData> {
  return backend.get<TeamAllocationData>('/hr/team-allocation')
}

export interface TeamPayrollsData {
  months: string[]
  rows: { employee: string; months: Record<string, number> }[]
}

export async function fetchTeamPayrolls(): Promise<TeamPayrollsData> {
  return backend.get<TeamPayrollsData>('/hr/team-payrolls')
}

export async function calculatePayrolls(year: number, month: number, yearTo?: number, monthTo?: number): Promise<CalculatePayrollsResult> {
  const params = `year=${year}&month=${month}${yearTo != null ? `&year_to=${yearTo}&month_to=${monthTo}` : ''}`
  return backend.post<CalculatePayrollsResult>(`/hr/toggl/calculate-payrolls?${params}`)
}

export async function savePayrolls(year: number, month: number, yearTo?: number, monthTo?: number): Promise<CalculatePayrollsResult> {
  const params = `year=${year}&month=${month}${yearTo != null ? `&year_to=${yearTo}&month_to=${monthTo}` : ''}&save=true`
  return backend.post<CalculatePayrollsResult>(`/hr/toggl/calculate-payrolls?${params}`)
}
