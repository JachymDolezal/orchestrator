import { useState, useRef, useEffect } from 'react'
import { backend } from '../api'
import { useHR } from './HRContext'
import { fetchContractTemplates, createContractTemplate, updateContractTemplate, deleteContractTemplate, fetchTemplateVariables, fetchCompanies, createCompany, updateCompany, deleteCompany, fetchWorkflows, createWorkflow, updateWorkflow, deleteWorkflow } from './hrApi'
import type { ContractTemplate, TemplateVariable, Company, Workflow } from './types'

function CompaniesSection() {
  const [companies, setCompanies] = useState<Company[]>([])
  const [editing, setEditing] = useState<Company | null>(null)
  const [creating, setCreating] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [saved, setSaved] = useState(false)
  const emptyForm = { name: '', short_code: '', full_name: '', ico: '', address: '', contact_person: '', contact_email: '', contact_phone: '', is_active: true }
  const [form, setForm] = useState(emptyForm)

  const load = () => { fetchCompanies().then(setCompanies).catch(() => {}) }
  useEffect(load, [])

  const startCreate = () => {
    setForm(emptyForm)
    setCreating(true); setEditing(null); setError(''); setSaved(false)
  }

  const startEdit = (c: Company) => {
    setForm({ name: c.name, short_code: c.short_code || '', full_name: c.full_name, ico: c.ico || '', address: c.address || '', contact_person: c.contact_person || '', contact_email: c.contact_email || '', contact_phone: c.contact_phone || '', is_active: c.is_active })
    setEditing(c); setCreating(false); setError(''); setSaved(false)
  }

  const handleSave = async () => {
    if (!form.name || !form.full_name) { setError('Name and full name are required'); return }
    setSaving(true); setError('')
    const payload = { ...form, short_code: form.short_code || null, ico: form.ico || null, address: form.address || null, contact_person: form.contact_person || null, contact_email: form.contact_email || null, contact_phone: form.contact_phone || null }
    try {
      let saved: Company
      if (editing) {
        saved = await updateCompany(editing.id, payload)
      } else {
        saved = await createCompany(payload)
      }
      // Stay in edit mode with the saved record
      setCreating(false)
      setEditing(saved)
      setCreating(false)
      setEditing(null)
      load()
    } catch (e) { setError((e as Error).message) }
    finally { setSaving(false) }
  }

  const handleDelete = async (id: string) => {
    if (!confirm('Delete this company?')) return
    await deleteCompany(id); load()
  }

  const showForm = creating || editing

  return (
    <div className="hr-form" style={{ marginTop: '24px' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <h3>Companies (Employers)</h3>
        {!showForm && <button className="hr-btn-primary" onClick={startCreate}>+ New Company</button>}
      </div>

      {showForm && (
        <div style={{ marginTop: '12px', border: '1px solid var(--border)', borderRadius: '8px', padding: '16px' }}>
          {error && <div className="hr-errors"><p>{error}</p></div>}
          {saved && <div className="hr-import-success" style={{ marginBottom: '8px' }}>Saved.</div>}
          <div className="hr-form-grid">
            <label>Short Name *<input className="hr-input" value={form.name} onChange={e => setForm(f => ({ ...f, name: e.target.value }))} placeholder="e.g. Harmonum" /></label>
            <label>Short Code<input className="hr-input" value={form.short_code} onChange={e => setForm(f => ({ ...f, short_code: e.target.value }))} placeholder="e.g. HRM" style={{ maxWidth: '100px' }} /></label>
            <label>Full Legal Name *<input className="hr-input" value={form.full_name} onChange={e => setForm(f => ({ ...f, full_name: e.target.value }))} placeholder="e.g. Harmonum s.r.o." /></label>
            <label>IČO<input className="hr-input" value={form.ico} onChange={e => setForm(f => ({ ...f, ico: e.target.value }))} placeholder="e.g. 12345678" /></label>
            <label>Address (HQ)<input className="hr-input" value={form.address} onChange={e => setForm(f => ({ ...f, address: e.target.value }))} placeholder="e.g. Vodičkova 12, Praha 1, 11000" /></label>
            <label>Contact Person<input className="hr-input" value={form.contact_person} onChange={e => setForm(f => ({ ...f, contact_person: e.target.value }))} placeholder="e.g. Tomáš Doležal, CEO" /></label>
            <label>Contact Email<input className="hr-input" type="email" value={form.contact_email} onChange={e => setForm(f => ({ ...f, contact_email: e.target.value }))} placeholder="e.g. info@libertyaces.com" /></label>
            <label>Contact Phone<input className="hr-input" value={form.contact_phone} onChange={e => setForm(f => ({ ...f, contact_phone: e.target.value }))} placeholder="e.g. +420 777 888 999" /></label>
            <label className="hr-checkbox-label">
              <input type="checkbox" checked={form.is_active} onChange={e => setForm(f => ({ ...f, is_active: e.target.checked }))} />
              Active
            </label>
          </div>
          <div className="hr-form-actions" style={{ marginTop: '12px' }}>
            <button className="hr-btn-primary" onClick={handleSave} disabled={saving}>{saving ? 'Saving...' : 'Save'}</button>
            <button className="hr-btn" onClick={() => { setCreating(false); setEditing(null); setSaved(false) }}>Close</button>
          </div>
        </div>
      )}

      {!showForm && companies.length === 0 && (
        <p className="hr-hint" style={{ color: 'var(--text-muted)', marginTop: '8px' }}>
          No companies yet. Add your employer entities to use them in contracts and templates.
        </p>
      )}

      {!showForm && companies.map(c => (
        <div key={c.id} style={{ marginTop: '10px', border: '1px solid var(--border)', borderRadius: '8px', padding: '12px', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div>
            <strong>{c.name}</strong>
            {c.short_code && <span style={{ color: 'var(--accent)', marginLeft: '6px', fontSize: '12px', fontWeight: 600 }}>({c.short_code})</span>}
            <span style={{ color: 'var(--text-muted)', marginLeft: '8px' }}>{c.full_name}</span>
            {!c.is_active && <span style={{ color: 'var(--text-muted)', marginLeft: '8px' }}>(inactive)</span>}
            <div style={{ fontSize: '12px', color: 'var(--text-muted)', marginTop: '2px' }}>
              {[c.ico && `IČO: ${c.ico}`, c.address, c.contact_person, c.contact_email, c.contact_phone].filter(Boolean).join(' · ') || 'No details'}
            </div>
          </div>
          <div style={{ display: 'flex', gap: '6px' }}>
            <button className="hr-btn" onClick={() => startEdit(c)}>Edit</button>
            <button className="hr-btn" style={{ color: 'var(--danger)', borderColor: 'var(--danger)' }} onClick={() => handleDelete(c.id)}>Delete</button>
          </div>
        </div>
      ))}
    </div>
  )
}

function WorkflowsSection() {
  const [workflows, setWorkflows] = useState<Workflow[]>([])
  const [editing, setEditing] = useState<Workflow | null>(null)
  const [creating, setCreating] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [form, setForm] = useState({ name: '', body: '', is_active: true })
  const bodyRef = useRef<HTMLTextAreaElement>(null)

  const load = () => { fetchWorkflows().then(setWorkflows).catch(() => {}) }
  useEffect(load, [])

  const startCreate = () => {
    setForm({ name: '', body: '', is_active: true })
    setCreating(true); setEditing(null); setError('')
  }

  const startEdit = (w: Workflow) => {
    setForm({ name: w.name, body: w.body, is_active: w.is_active })
    setEditing(w); setCreating(false); setError('')
  }

  const handleSave = async () => {
    if (!form.name) { setError('Name is required'); return }
    setSaving(true); setError('')
    try {
      if (editing) await updateWorkflow(editing.id, form)
      else await createWorkflow(form)
      setCreating(false); setEditing(null); load()
    } catch (e) { setError((e as Error).message) }
    finally { setSaving(false) }
  }

  const handleDelete = async (id: string) => {
    if (!confirm('Delete this workflow?')) return
    await deleteWorkflow(id); load()
  }

  const showForm = creating || editing

  return (
    <div className="hr-form" style={{ marginTop: '24px' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <h3>Workflows (AI Assistant)</h3>
        {!showForm && <button className="hr-btn-primary" onClick={startCreate}>+ New Workflow</button>}
      </div>

      <p className="hr-hint" style={{ fontSize: '12px', color: 'var(--text-muted)', marginTop: '4px' }}>
        Workflow instructions are injected into the AI assistant's system prompt. The assistant follows these steps when performing operations.
      </p>

      {showForm && (
        <div style={{ marginTop: '12px', border: '1px solid var(--border)', borderRadius: '8px', padding: '16px' }}>
          {error && <div className="hr-errors"><p>{error}</p></div>}
          <div style={{ display: 'flex', gap: '12px', alignItems: 'center', marginBottom: '12px' }}>
            <label style={{ flex: 1 }}>Name *<input className="hr-input" value={form.name} onChange={e => setForm(f => ({ ...f, name: e.target.value }))} placeholder="e.g. Rate Change" /></label>
            <label className="hr-checkbox-label">
              <input type="checkbox" checked={form.is_active} onChange={e => setForm(f => ({ ...f, is_active: e.target.checked }))} />
              Active
            </label>
            <button className="hr-btn-primary" onClick={handleSave} disabled={saving}>{saving ? 'Saving...' : 'Save'}</button>
            <button className="hr-btn" onClick={() => { setCreating(false); setEditing(null) }}>Cancel</button>
          </div>

          <div style={{ display: 'flex', gap: '12px' }}>
            <div style={{ flex: 1, display: 'flex', flexDirection: 'column' }}>
              <span style={{ fontSize: '11px', color: 'var(--text-muted)', marginBottom: '4px', textTransform: 'uppercase', letterSpacing: '0.5px', fontWeight: 600 }}>Instructions (Markdown)</span>
              <textarea
                ref={bodyRef}
                className="hr-input"
                value={form.body}
                onChange={e => setForm(f => ({ ...f, body: e.target.value }))}
                style={{ fontFamily: 'monospace', fontSize: '12px', flex: 1, minHeight: '300px', resize: 'vertical' }}
                placeholder={'When the user asks to change the rate on a contract:\n1. Create an amendment...\n2. Set valid_to on the original...\n3. Ask if they want to generate the document...'}
              />
            </div>
            <div style={{ flex: 1, display: 'flex', flexDirection: 'column' }}>
              <span style={{ fontSize: '11px', color: 'var(--text-muted)', marginBottom: '4px', textTransform: 'uppercase', letterSpacing: '0.5px', fontWeight: 600 }}>Preview</span>
              <div style={{ flex: 1, minHeight: '300px', overflow: 'auto', padding: '12px', border: '1px solid var(--border)', borderRadius: '6px', fontSize: '13px', lineHeight: '1.6', background: 'var(--bg)' }}>
                {form.body ? form.body.split('\n').map((line, i) => {
                  const s = line.trim()
                  if (!s) return <br key={i} />
                  if (s.startsWith('# ')) return <h1 key={i} style={{ fontSize: '20px', fontWeight: 700, margin: '12px 0 4px' }}>{s.slice(2)}</h1>
                  if (s.startsWith('## ')) return <h2 key={i} style={{ fontSize: '16px', fontWeight: 700, margin: '10px 0 4px' }}>{s.slice(3)}</h2>
                  if (s.startsWith('### ')) return <h3 key={i} style={{ fontSize: '14px', fontWeight: 700, margin: '8px 0 2px' }}>{s.slice(4)}</h3>
                  if (s === '---' || s === '***') return <hr key={i} style={{ margin: '8px 0' }} />
                  if (s.startsWith('- ') || s.startsWith('* ')) return <div key={i} style={{ paddingLeft: '16px' }}>{'\u2022 '}{renderInlineBold(s.slice(2))}</div>
                  if (s.match(/^\d+\.\s/)) return <div key={i} style={{ paddingLeft: '8px' }}>{renderInlineBold(s)}</div>
                  return <p key={i} style={{ margin: '2px 0' }}>{renderInlineBold(s)}</p>
                }) : <span style={{ color: 'var(--text-muted)' }}>Write workflow instructions...</span>}
              </div>
            </div>
          </div>
        </div>
      )}

      {!showForm && workflows.length === 0 && (
        <p className="hr-hint" style={{ color: 'var(--text-muted)', marginTop: '8px' }}>
          No workflows yet. Create workflow instructions for the AI assistant.
        </p>
      )}

      {!showForm && workflows.map(w => (
        <div key={w.id} style={{ marginTop: '10px', border: '1px solid var(--border)', borderRadius: '8px', padding: '12px', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div>
            <strong>{w.name}</strong>
            {!w.is_active && <span style={{ color: 'var(--text-muted)', marginLeft: '8px' }}>(inactive)</span>}
            <div style={{ fontSize: '12px', color: 'var(--text-muted)', marginTop: '2px' }}>
              {w.body.split('\n').filter(l => l.trim()).length} lines
            </div>
          </div>
          <div style={{ display: 'flex', gap: '6px' }}>
            <button className="hr-btn" onClick={() => startEdit(w)}>Edit</button>
            <button className="hr-btn" style={{ color: 'var(--danger)', borderColor: 'var(--danger)' }} onClick={() => handleDelete(w.id)}>Delete</button>
          </div>
        </div>
      ))}
    </div>
  )
}

function renderInlineBold(text: string) {
  const parts = text.split(/(\*\*.*?\*\*)/g)
  return parts.map((p, i) =>
    p.startsWith('**') && p.endsWith('**')
      ? <strong key={i}>{p.slice(2, -2)}</strong>
      : <span key={i}>{p}</span>
  )
}

function ContractTemplatesSection() {
  const [templates, setTemplates] = useState<ContractTemplate[]>([])
  const [variables, setVariables] = useState<TemplateVariable[]>([])
  const [editing, setEditing] = useState<ContractTemplate | null>(null)
  const [creating, setCreating] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [form, setForm] = useState({ name: '', body: '', contract_type: '', rate_type: '', doc_type: 'contract', is_active: true })
  const bodyRef = useRef<HTMLTextAreaElement>(null)

  const load = () => {
    fetchContractTemplates().then(setTemplates).catch(() => {})
    fetchTemplateVariables().then(setVariables).catch(() => {})
  }
  useEffect(load, [])

  const startCreate = () => {
    setForm({ name: '', body: '', contract_type: '', rate_type: '', doc_type: 'contract', is_active: true })
    setCreating(true)
    setEditing(null)
    setError('')
  }

  const startEdit = (t: ContractTemplate) => {
    setForm({
      name: t.name,
      body: t.body,
      contract_type: t.selection_rules?.contract_type || '',
      rate_type: t.selection_rules?.rate_type || '',
      doc_type: t.selection_rules?.doc_type || 'contract',
      is_active: t.is_active,
    })
    setEditing(t)
    setCreating(false)
    setError('')
  }

  const handleSave = async () => {
    if (!form.name) { setError('Name is required'); return }
    setSaving(true)
    setError('')
    const rules: Record<string, string> = {}
    if (form.contract_type) rules.contract_type = form.contract_type
    if (form.rate_type) rules.rate_type = form.rate_type
    if (form.doc_type) rules.doc_type = form.doc_type
    const payload = { name: form.name, body: form.body, selection_rules: rules, is_active: form.is_active }
    try {
      if (editing) {
        await updateContractTemplate(editing.id, payload)
      } else {
        await createContractTemplate(payload)
      }
      setCreating(false)
      setEditing(null)
      load()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setSaving(false)
    }
  }

  const handleDelete = async (id: string) => {
    if (!confirm('Delete this template?')) return
    await deleteContractTemplate(id)
    load()
  }

  const insertVar = (placeholder: string) => {
    const el = bodyRef.current
    if (!el) return
    const start = el.selectionStart ?? form.body.length
    const end = el.selectionEnd ?? form.body.length
    const scrollTop = el.scrollTop
    const pageScrollY = window.scrollY
    const next = form.body.slice(0, start) + placeholder + form.body.slice(end)
    setForm(f => ({ ...f, body: next }))
    // Double rAF to wait for React re-render, then restore both textarea scroll and page scroll
    requestAnimationFrame(() => {
      requestAnimationFrame(() => {
        el.focus({ preventScroll: true })
        el.scrollTop = scrollTop
        el.setSelectionRange(start + placeholder.length, start + placeholder.length)
        window.scrollTo(0, pageScrollY)
      })
    })
  }

  const showForm = creating || editing

  return (
    <div className="hr-form" style={{ marginTop: '24px' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <h3>Contract Templates</h3>
        {!showForm && (
          <button className="hr-btn-primary" onClick={startCreate}>+ New Template</button>
        )}
      </div>

      {showForm && (
        <div style={{ marginTop: '12px', border: '1px solid var(--border)', borderRadius: '8px', padding: '16px' }}>
          {error && <div className="hr-errors"><p>{error}</p></div>}
          <div className="hr-form-grid">
            <label>Name *<input className="hr-input" value={form.name} onChange={e => setForm(f => ({ ...f, name: e.target.value }))} placeholder="e.g. B2B Fixed Rate" /></label>
            <label>Contract Type
              <select className="hr-select" value={form.contract_type} onChange={e => setForm(f => ({ ...f, contract_type: e.target.value }))}>
                <option value="">Any</option>
                <option value="HPP">HPP</option>
                <option value="DPP">DPP</option>
                <option value="B2B">B2B</option>
              </select>
            </label>
            <label>Rate Type
              <select className="hr-select" value={form.rate_type} onChange={e => setForm(f => ({ ...f, rate_type: e.target.value }))}>
                <option value="">Any</option>
                <option value="monthly">Monthly (fix)</option>
                <option value="hourly">Hourly (man-day)</option>
              </select>
            </label>
            <label>Document Type
              <select className="hr-select" value={form.doc_type} onChange={e => setForm(f => ({ ...f, doc_type: e.target.value }))}>
                <option value="contract">Contract</option>
                <option value="amendment">Amendment</option>
                <option value="termination">Termination</option>
              </select>
            </label>
            <label className="hr-checkbox-label">
              <input type="checkbox" checked={form.is_active} onChange={e => setForm(f => ({ ...f, is_active: e.target.checked }))} />
              Active
            </label>
          </div>

          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '6px', marginTop: '12px' }}>
            <button className="hr-btn-primary" onClick={handleSave} disabled={saving}>{saving ? 'Saving...' : 'Save'}</button>
            <button className="hr-btn" onClick={() => { setCreating(false); setEditing(null) }}>Cancel</button>
          </div>

          {/* Split: editor left + preview right, with sticky variable bar */}
          <div style={{ marginTop: '8px', position: 'relative' }}>
            {/* Sticky variable chips bar */}
            <div style={{
              position: 'sticky', top: 0, zIndex: 10,
              background: 'var(--bg)', borderBottom: '1px solid var(--border)',
              padding: '8px 0', marginBottom: '8px',
              display: 'flex', flexWrap: 'wrap', gap: '4px', alignItems: 'center',
            }}>
              <span style={{ fontSize: '11px', color: 'var(--text-muted)', lineHeight: '24px', marginRight: '4px', fontWeight: 600 }}>Variables:</span>
              {variables.map(v => (
                <button
                  key={v.key}
                  type="button"
                  onClick={() => insertVar(v.placeholder)}
                  title={v.label}
                  style={{
                    fontSize: '11px', padding: '2px 8px', borderRadius: '12px', cursor: 'pointer',
                    border: '1px solid var(--accent)', background: 'transparent', color: 'var(--accent)',
                    fontFamily: 'monospace', lineHeight: '18px', whiteSpace: 'nowrap',
                  }}
                >
                  {v.placeholder}
                </button>
              ))}
            </div>

            <div style={{ display: 'flex', gap: '12px' }}>
              <div style={{ flex: 1, display: 'flex', flexDirection: 'column' }}>
                <span style={{ fontSize: '11px', color: 'var(--text-muted)', marginBottom: '4px', textTransform: 'uppercase', letterSpacing: '0.5px', fontWeight: 600 }}>Editor</span>
                <textarea
                  ref={bodyRef}
                  className="hr-input"
                  value={form.body}
                  onChange={e => setForm(f => ({ ...f, body: e.target.value }))}
                  style={{ fontFamily: 'monospace', fontSize: '12px', flex: 1, minHeight: '450px', resize: 'vertical' }}
                  placeholder={'# Smlouva o spolupráci\n\nObjednatel: **{{ZAMESTNAVATEL_NAZEV}}**\nIČO: {{ZAMESTNAVATEL_ICO}}\nSídlo: {{ZAMESTNAVATEL_SIDLO}}\n\nZhotovitel: **{{JMENO}} {{PRIJMENI}}**, IČO: {{ICO}}\n\n...'}
                />
              </div>
              <div style={{ flex: 1, display: 'flex', flexDirection: 'column' }}>
                <span style={{ fontSize: '11px', color: 'var(--text-muted)', marginBottom: '4px', textTransform: 'uppercase', letterSpacing: '0.5px', fontWeight: 600 }}>Preview</span>
                <div style={{ flex: 1, minHeight: '450px', overflow: 'auto', padding: '12px', border: '1px solid var(--border)', borderRadius: '6px', fontSize: '13px', lineHeight: '1.6', background: 'var(--bg)' }}>
                  {form.body ? form.body.split('\n').map((line, i) => {
                    const s = line.trim()
                    if (!s) return <br key={i} />
                    if (s.startsWith('# ')) return <h1 key={i} style={{ fontSize: '20px', fontWeight: 700, margin: '12px 0 4px' }}>{s.slice(2)}</h1>
                    if (s.startsWith('## ')) return <h2 key={i} style={{ fontSize: '16px', fontWeight: 700, margin: '10px 0 4px' }}>{s.slice(3)}</h2>
                    if (s.startsWith('### ')) return <h3 key={i} style={{ fontSize: '14px', fontWeight: 700, margin: '8px 0 2px' }}>{s.slice(4)}</h3>
                    if (s === '---' || s === '***') return <hr key={i} style={{ margin: '8px 0' }} />
                    if (s.startsWith('- ') || s.startsWith('* ')) return <div key={i} style={{ paddingLeft: '16px' }}>{'\u2022 '}{renderInlineBold(s.slice(2))}</div>
                    return <p key={i} style={{ margin: '2px 0' }}>{renderInlineBold(s)}</p>
                  }) : <span style={{ color: 'var(--text-muted)' }}>Start typing to see preview...</span>}
                </div>
              </div>
            </div>
          </div>

        </div>
      )}

      {!showForm && templates.length === 0 && (
        <p className="hr-hint" style={{ color: 'var(--text-muted)', marginTop: '8px' }}>
          No templates yet. Create one to enable contract document generation.
        </p>
      )}

      {!showForm && templates.map(t => (
        <div key={t.id} style={{ marginTop: '10px', border: '1px solid var(--border)', borderRadius: '8px', padding: '12px', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div>
            <strong>{t.name}</strong>
            {!t.is_active && <span style={{ color: 'var(--text-muted)', marginLeft: '8px' }}>(inactive)</span>}
            <div style={{ fontSize: '12px', color: 'var(--text-muted)', marginTop: '2px' }}>
              {t.selection_rules?.doc_type === 'amendment' ? 'Amendment' : 'Contract'}
              {' · '}
              {t.selection_rules?.contract_type || 'Any type'}
              {t.selection_rules?.rate_type ? ` / ${t.selection_rules.rate_type}` : ''}
              {' · '}
              {(t.body.match(/\{\{\w+\}\}/g) || []).length} variables
            </div>
          </div>
          <div style={{ display: 'flex', gap: '6px' }}>
            <button className="hr-btn" onClick={() => startEdit(t)}>Edit</button>
            <button className="hr-btn" style={{ color: 'var(--danger)', borderColor: 'var(--danger)' }} onClick={() => handleDelete(t.id)}>Delete</button>
          </div>
        </div>
      ))}
    </div>
  )
}

export default function Settings() {
  const { aiEnabled, setAiEnabled } = useHR()
  const [status, setStatus] = useState('')
  const [error, setError] = useState('')
  const fileRef = useRef<HTMLInputElement>(null)

  const handleExport = async () => {
    setStatus('Exporting...')
    setError('')
    try {
      if (!backend.baseUrl) throw new Error('Backend URL not configured')
      const token = await (await import('../api')).getAccessToken()
      const headers: Record<string, string> = {}
      if (token) headers['Authorization'] = `Bearer ${token}`

      const resp = await fetch(`${backend.baseUrl}/db/export`, { headers })
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`)
      const blob = await resp.blob()
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      const now = new Date()
      const ts = `${now.getFullYear()}${String(now.getMonth()+1).padStart(2,'0')}${String(now.getDate()).padStart(2,'0')}-${String(now.getHours()).padStart(2,'0')}${String(now.getMinutes()).padStart(2,'0')}${String(now.getSeconds()).padStart(2,'0')}`
      a.download = `workforce-hub-export-${ts}.zip`
      a.click()
      URL.revokeObjectURL(url)
      setStatus('Export downloaded (ZIP with data + documents).')
    } catch (err) {
      setError((err as Error).message)
      setStatus('')
    }
  }

  const handleImport = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) return
    if (!confirm('This will replace ALL existing data (including documents). Continue?')) {
      if (fileRef.current) fileRef.current.value = ''
      return
    }

    setStatus('Importing...')
    setError('')
    try {
      const data = await backend.uploadFile<{ imported: Record<string, number> }>('/db/import', file)
      const counts = Object.entries(data.imported)
        .map(([k, v]) => `${v} ${k}`)
        .join(', ')
      setStatus(`Imported: ${counts}`)
    } catch (err) {
      setError((err as Error).message)
      setStatus('')
    } finally {
      if (fileRef.current) fileRef.current.value = ''
    }
  }

  return (
    <div className="hr-page">
      <div className="hr-page-header">
        <h2>Settings</h2>
      </div>

      <div className="hr-form">
        <h3>Database Management</h3>

        <div style={{ display: 'flex', gap: '12px', flexWrap: 'wrap', marginBottom: '16px' }}>
          <button className="hr-btn-primary" onClick={handleExport}>
            Export as ZIP
          </button>
          <label className="hr-btn" style={{ cursor: 'pointer' }}>
            <input
              ref={fileRef}
              type="file"
              accept=".zip,.json"
              onChange={handleImport}
              style={{ display: 'none' }}
            />
            Import from ZIP / JSON
          </label>
        </div>

        <p className="hr-hint" style={{ fontSize: '12px', color: 'var(--text-muted)' }}>
          Export creates a ZIP archive containing data.json + all PDF documents from MinIO.
          Import accepts both ZIP (with documents) and legacy JSON (without documents).
        </p>

        {status && <p className="hr-hint" style={{ color: 'var(--success)' }}>{status}</p>}
        {error && <div className="hr-errors"><p>{error}</p></div>}
      </div>

      <div className="hr-form" style={{ marginTop: '24px' }}>
        <h3>AI Assistant</h3>
        <label style={{ display: 'flex', alignItems: 'center', gap: '10px', fontSize: '14px', cursor: 'pointer' }}>
          <input
            type="checkbox"
            checked={aiEnabled}
            onChange={e => setAiEnabled(e.target.checked)}
          />
          Enable AI Assistant
        </label>
        <p className="hr-hint" style={{ fontSize: '12px', color: 'var(--text-muted)', marginTop: '8px' }}>
          When enabled, AI Assistant appears in the sidebar. Uses Anthropic API (requires ANTHROPIC_API_KEY in secrets).
          Experimental feature — conversations are logged for analysis.
        </p>
      </div>

      <div className="hr-form" style={{ marginTop: '24px' }}>
        <h3>Demo Data</h3>
        <div style={{ display: 'flex', gap: '12px', flexWrap: 'wrap', marginBottom: '16px' }}>
          <button
            className="hr-btn hr-btn-primary"
            onClick={async () => {
              setStatus('Generating anonymized export...')
              setError('')
              try {
                const token = await (await import('../api')).getAccessToken()
                const headers: Record<string, string> = {}
                if (token) headers['Authorization'] = `Bearer ${token}`
                const resp = await fetch(`${backend.baseUrl}/hr/anonymize`, { method: 'POST', headers })
                if (!resp.ok) throw new Error(`HTTP ${resp.status}`)
                const blob = await resp.blob()
                const url = URL.createObjectURL(blob)
                const a = document.createElement('a')
                a.href = url
                const now = new Date()
                const ts = `${now.getFullYear()}${String(now.getMonth()+1).padStart(2,'0')}${String(now.getDate()).padStart(2,'0')}`
                a.download = `workforce-hub-demo-${ts}.zip`
                a.click()
                URL.revokeObjectURL(url)
                setStatus('Anonymized demo dataset downloaded. Original DB is untouched.')
              } catch (err) {
                setError((err as Error).message)
                setStatus('')
              }
            }}
          >
            Anonymize & Export ZIP
          </button>
        </div>
        <p className="hr-hint" style={{ fontSize: '12px', color: 'var(--text-muted)' }}>
          Creates an anonymized copy of the database as ZIP (fake names, addresses, adjusted rates).
          Original database is NOT modified. Download the ZIP and use it as demo dataset.
        </p>
      </div>

      <CompaniesSection />
      <ContractTemplatesSection />
      <WorkflowsSection />
    </div>
  )
}
