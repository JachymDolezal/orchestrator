import React, { useState, useEffect, useCallback } from 'react'
import {
  fetchOnboardingCandidates, fetchOnboardingTemplate, updateOnboardingTemplate,
  inviteCandidate, deleteCandidate, createEmployeeFromCandidate,
} from './hrApi'
import type { OnboardingCandidateData, OnboardingTemplateData, OnboardingSection } from './hrApi'
import { getAutomationUrl } from '../api'

const STATUS_LABELS: Record<string, { label: string; color: string }> = {
  invited: { label: 'Invited', color: 'var(--h-orange)' },
  in_progress: { label: 'In Progress', color: '#2196F3' },
  submitted: { label: 'Submitted', color: '#9C27B0' },
  approved: { label: 'Approved', color: 'var(--success)' },
  expired: { label: 'Expired', color: 'var(--text-muted)' },
}

type View = 'list' | 'detail' | 'template'

export default function OnboardingPage() {
  const [view, setView] = useState<View>('list')
  const [candidates, setCandidates] = useState<OnboardingCandidateData[]>([])
  const [template, setTemplate] = useState<OnboardingTemplateData | null>(null)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [msg, setMsg] = useState('')

  // Invite form
  const [invName, setInvName] = useState('')
  const [invEmail, setInvEmail] = useState('')
  const [invDays, setInvDays] = useState(7)
  const [inviting, setInviting] = useState(false)
  const [showContractDetails, setShowContractDetails] = useState(false)
  const [invStartDate, setInvStartDate] = useState('')
  const [invEndDate, setInvEndDate] = useState('')
  const [invRate, setInvRate] = useState('')
  const [invRateType, setInvRateType] = useState<'monthly' | 'hourly'>('monthly')
  const [invCurrency, setInvCurrency] = useState('CZK')
  const [invPosition, setInvPosition] = useState('')
  const [invSupervisor, setInvSupervisor] = useState('')

  const loadData = useCallback(async () => {
    setLoading(true)
    try {
      const [cands, tmpl] = await Promise.all([
        fetchOnboardingCandidates(),
        fetchOnboardingTemplate(),
      ])
      setCandidates(cands)
      setTemplate(tmpl)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { loadData() }, [loadData])

  const handleInvite = async () => {
    if (!invName || !invEmail) return
    setInviting(true)
    setError('')
    setMsg('')
    try {
      const rateNum = parseFloat(invRate) || undefined
      await inviteCandidate({
        name: invName,
        email: invEmail,
        expires_days: invDays,
        start_date: invStartDate || undefined,
        end_date: invEndDate || undefined,
        hourly_rate: invRateType === 'hourly' ? rateNum : undefined,
        monthly_rate: invRateType === 'monthly' ? rateNum : undefined,
        rate_currency: invCurrency,
        position: invPosition || undefined,
        supervisor: invSupervisor || undefined,
      })
      setInvName('')
      setInvEmail('')
      setInvStartDate('')
      setInvEndDate('')
      setInvRate('')
      setInvPosition('')
      setInvSupervisor('')
      setShowContractDetails(false)
      setMsg('Candidate invited')
      await loadData()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setInviting(false)
    }
  }

  const handleDelete = async (id: string) => {
    if (!confirm('Delete this candidate?')) return
    await deleteCandidate(id)
    await loadData()
  }

  const handleCreateEmployee = async (id: string) => {
    if (!confirm('Create employee from this candidate?')) return
    setError('')
    setMsg('')
    try {
      const resp = await createEmployeeFromCandidate(id)
      setMsg(`Employee created (${resp.employee_id})`)
      await loadData()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  const getPublicUrl = (token: string) => {
    const extUrl = getAutomationUrl('external-frontend-hr')
    return extUrl ? `${extUrl}/onboarding/${token}` : `/onboarding/${token}`
  }

  const selected = candidates.find(c => c.id === selectedId)

  // Template editor
  const handleToggleSection = (sectionKey: string) => {
    if (!template) return
    const sections = template.sections.map(s =>
      s.key === sectionKey ? { ...s, enabled: !s.enabled } : s
    )
    setTemplate({ ...template, sections })
  }

  const handleToggleField = (sectionKey: string, fieldKey: string) => {
    if (!template) return
    const sections = template.sections.map(s => {
      if (s.key !== sectionKey) return s
      return {
        ...s,
        fields: s.fields.map(f =>
          f.key === fieldKey ? { ...f, enabled: f.enabled === false ? true : false } : f
        ),
      }
    })
    setTemplate({ ...template, sections })
  }

  const handleSaveTemplate = async () => {
    if (!template) return
    setError('')
    setMsg('')
    try {
      await updateOnboardingTemplate(template.id, template.sections)
      setMsg('Template saved')
    } catch (e) {
      setError((e as Error).message)
    }
  }

  if (loading) return <div className="hr-page"><p className="hr-hint">Loading...</p></div>

  return (
    <div className="hr-page">
      <div className="hr-page-header">
        <h2>Onboarding</h2>
        <div style={{ display: 'flex', gap: '8px' }}>
          <button className={`hr-btn ${view === 'list' ? 'hr-btn-primary' : ''}`} onClick={() => setView('list')}>Candidates</button>
          <button className={`hr-btn ${view === 'template' ? 'hr-btn-primary' : ''}`} onClick={() => setView('template')}>Template</button>
        </div>
      </div>

      {error && <div className="hr-errors">{error}</div>}
      {msg && <div className="hr-import-success">{msg}</div>}

      {/* ── Candidate List ── */}
      {view === 'list' && (
        <>
          <div style={{ marginBottom: '16px', border: '1px solid var(--border)', borderRadius: '8px', padding: '12px' }}>
            <div className="hr-filters" style={{ marginBottom: showContractDetails ? '8px' : 0 }}>
              <input className="hr-input" placeholder="Name" value={invName} onChange={e => setInvName(e.target.value)} style={{ minWidth: '150px' }} />
              <input className="hr-input" placeholder="Email" value={invEmail} onChange={e => setInvEmail(e.target.value)} style={{ minWidth: '200px' }} />
              <select className="hr-select" value={invDays} onChange={e => setInvDays(Number(e.target.value))}>
                <option value={3}>3 days</option>
                <option value={7}>7 days</option>
                <option value={14}>14 days</option>
                <option value={30}>30 days</option>
              </select>
              <button className="hr-btn" onClick={() => setShowContractDetails(!showContractDetails)} style={{ fontSize: '12px' }}>
                {showContractDetails ? 'Hide details' : 'Contract details'}
              </button>
              <button className="hr-btn hr-btn-primary" onClick={handleInvite} disabled={inviting || !invName || !invEmail}>
                {inviting ? 'Inviting...' : 'Invite'}
              </button>
            </div>
            {showContractDetails && (
              <div className="hr-form-grid" style={{ marginTop: '8px', paddingTop: '8px', borderTop: '1px solid var(--border)' }}>
                <label>Start Date<input className="hr-input" type="date" value={invStartDate} onChange={e => setInvStartDate(e.target.value)} /></label>
                <label>End Date<input className="hr-input" type="date" value={invEndDate} onChange={e => setInvEndDate(e.target.value)} /></label>
                <label>Rate
                  <div style={{ display: 'flex', gap: '4px' }}>
                    <input className="hr-input" type="number" placeholder="Amount" value={invRate} onChange={e => setInvRate(e.target.value)} style={{ flex: 1 }} />
                    <select className="hr-select" value={invRateType} onChange={e => setInvRateType(e.target.value as 'monthly' | 'hourly')} style={{ width: '100px' }}>
                      <option value="monthly">Monthly</option>
                      <option value="hourly">Hourly</option>
                    </select>
                    <select className="hr-select" value={invCurrency} onChange={e => setInvCurrency(e.target.value)} style={{ width: '70px' }}>
                      <option value="CZK">CZK</option>
                      <option value="EUR">EUR</option>
                      <option value="USD">USD</option>
                    </select>
                  </div>
                </label>
                <label>Position<input className="hr-input" value={invPosition} onChange={e => setInvPosition(e.target.value)} placeholder="e.g. Backend Developer" /></label>
                <label>Supervisor<input className="hr-input" value={invSupervisor} onChange={e => setInvSupervisor(e.target.value)} placeholder="e.g. Jan Novák" /></label>
              </div>
            )}
          </div>

          <div className="hr-table-wrap">
            <table className="hr-table">
              <thead>
                <tr>
                  <th>Name</th>
                  <th>Email</th>
                  <th>Status</th>
                  <th>Created</th>
                  <th>Expires</th>
                  <th>Submitted</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {candidates.map(c => {
                  const st = STATUS_LABELS[c.status] || { label: c.status, color: 'var(--text)' }
                  return (
                    <tr key={c.id}>
                      <td className="hr-td-name">{c.name}</td>
                      <td>{c.email}</td>
                      <td><span style={{ color: st.color, fontWeight: 600 }}>{st.label}</span></td>
                      <td>{new Date(c.created_at).toLocaleDateString('cs-CZ')}</td>
                      <td>{new Date(c.expires_at).toLocaleDateString('cs-CZ')}</td>
                      <td>{c.submitted_at ? new Date(c.submitted_at).toLocaleDateString('cs-CZ') : '—'}</td>
                      <td style={{ display: 'flex', gap: '4px' }}>
                        {c.status === 'invited' && (
                          <button className="hr-btn" style={{ fontSize: '11px', padding: '2px 8px' }} onClick={() => {
                            navigator.clipboard.writeText(getPublicUrl(c.token))
                            setMsg('URL copied to clipboard')
                          }}>Copy URL</button>
                        )}
                        {(c.status === 'submitted' || c.status === 'in_progress') && (
                          <button className="hr-btn" style={{ fontSize: '11px', padding: '2px 8px' }} onClick={() => { setSelectedId(c.id); setView('detail') }}>View</button>
                        )}
                        {c.status === 'submitted' && (
                          <button className="hr-btn hr-btn-primary" style={{ fontSize: '11px', padding: '2px 8px' }} onClick={() => handleCreateEmployee(c.id)}>Create Employee</button>
                        )}
                        <button style={{ background: 'none', border: 'none', color: 'var(--danger)', cursor: 'pointer', fontSize: '12px' }} onClick={() => handleDelete(c.id)}>Delete</button>
                      </td>
                    </tr>
                  )
                })}
                {candidates.length === 0 && (
                  <tr><td colSpan={7} className="hr-empty">No candidates. Invite someone above.</td></tr>
                )}
              </tbody>
            </table>
          </div>
        </>
      )}

      {/* ── Candidate Detail ── */}
      {view === 'detail' && selected && (
        <>
          <button className="hr-btn-back" onClick={() => setView('list')} style={{ marginBottom: '16px' }}>&larr; Back to list</button>
          <h3>{selected.name} — {selected.email}</h3>
          <p style={{ color: 'var(--text-muted)', fontSize: '13px' }}>
            Status: <strong style={{ color: (STATUS_LABELS[selected.status] || {}).color }}>{(STATUS_LABELS[selected.status] || {}).label || selected.status}</strong>
            {selected.submitted_at && <> &middot; Submitted: {new Date(selected.submitted_at).toLocaleDateString('cs-CZ')}</>}
          </p>

          {selected.answers && template && (
            <div style={{ marginTop: '16px' }}>
              {template.sections.filter(s => s.enabled !== false).map(section => {
                const answeredFields = section.fields.filter(f => selected.answers && selected.answers[f.key])
                if (answeredFields.length === 0) return null
                return (
                  <div key={section.key} style={{ marginBottom: '20px' }}>
                    <h4 style={{ borderLeft: '3px solid var(--h-orange)', paddingLeft: '10px' }}>{section.title}</h4>
                    <div className="hr-fields-grid">
                      {answeredFields.map(f => (
                        <div key={f.key} className="hr-field">
                          <span className="hr-field-label">{f.label}</span>
                          <span className="hr-field-value">{String(selected.answers![f.key])}</span>
                        </div>
                      ))}
                    </div>
                  </div>
                )
              })}
            </div>
          )}

          {selected.status === 'submitted' && (
            <button className="hr-btn hr-btn-primary" style={{ marginTop: '16px' }} onClick={() => handleCreateEmployee(selected.id)}>Create Employee</button>
          )}
        </>
      )}

      {/* ── Template Editor ── */}
      {view === 'template' && template && (
        <>
          <div style={{ marginBottom: '12px', display: 'flex', gap: '12px', alignItems: 'center' }}>
            <button className="hr-btn hr-btn-primary" onClick={handleSaveTemplate}>Save Template</button>
            <button className="hr-btn" onClick={() => {
              const key = `section_${Date.now()}`
              setTemplate({
                ...template,
                sections: [...template.sections, { key, title: 'New Section', enabled: true, fields: [] }],
              })
            }}>+ Add Section</button>
            <span style={{ fontSize: '12px', color: 'var(--text-muted)' }}>Edit sections and fields. Required DB fields cannot be removed.</span>
          </div>

          {template.sections.map((section, si) => (
            <div key={section.key} style={{ marginBottom: '16px', border: '1px solid var(--border)', padding: '12px' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '8px' }}>
                <input
                  type="checkbox"
                  checked={section.enabled !== false}
                  onChange={() => handleToggleSection(section.key)}
                />
                <input
                  className="hr-input"
                  style={{ fontWeight: 600, fontSize: '14px', padding: '4px 8px', flex: 1 }}
                  value={section.title}
                  onChange={e => {
                    const sections = [...template.sections]
                    sections[si] = { ...sections[si], title: e.target.value }
                    setTemplate({ ...template, sections })
                  }}
                />
                {!section.fields.some(f => f.maps_to && f.required) && (
                  <button
                    style={{ background: 'none', border: 'none', color: 'var(--danger)', cursor: 'pointer', fontSize: '12px' }}
                    onClick={() => {
                      if (!confirm(`Delete section "${section.title}"?`)) return
                      setTemplate({ ...template, sections: template.sections.filter((_, i) => i !== si) })
                    }}
                  >Delete section</button>
                )}
              </div>
              {section.enabled !== false && (
                <div style={{ paddingLeft: '24px', display: 'flex', flexDirection: 'column', gap: '6px' }}>
                  {section.fields.map((f, fi) => {
                    const isDbRequired = f.maps_to && f.required
                    return (
                      <div key={f.key} style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '13px', color: f.enabled === false ? 'var(--text-muted)' : 'var(--text)' }}>
                        <input
                          type="checkbox"
                          checked={f.enabled !== false}
                          disabled={!!isDbRequired}
                          onChange={() => handleToggleField(section.key, f.key)}
                        />
                        <input
                          className="hr-input"
                          style={{ fontSize: '13px', padding: '3px 6px', flex: 1, minWidth: '200px' }}
                          value={f.label}
                          onChange={e => {
                            const sections = [...template.sections]
                            const fields = [...sections[si].fields]
                            fields[fi] = { ...fields[fi], label: e.target.value }
                            sections[si] = { ...sections[si], fields }
                            setTemplate({ ...template, sections })
                          }}
                        />
                        <select
                          className="hr-select"
                          style={{ fontSize: '11px', padding: '3px 6px' }}
                          value={f.type}
                          onChange={e => {
                            const sections = [...template.sections]
                            const fields = [...sections[si].fields]
                            fields[fi] = { ...fields[fi], type: e.target.value }
                            sections[si] = { ...sections[si], fields }
                            setTemplate({ ...template, sections })
                          }}
                        >
                          <option value="text">Text</option>
                          <option value="date">Date</option>
                          <option value="textarea">Textarea</option>
                          <option value="select">Select</option>
                          <option value="checkbox">Checkbox</option>
                        </select>
                        <label style={{ fontSize: '11px', display: 'flex', alignItems: 'center', gap: '3px', whiteSpace: 'nowrap' }}>
                          <input
                            type="checkbox"
                            checked={f.required}
                            disabled={!!isDbRequired}
                            onChange={e => {
                              const sections = [...template.sections]
                              const fields = [...sections[si].fields]
                              fields[fi] = { ...fields[fi], required: e.target.checked }
                              sections[si] = { ...sections[si], fields }
                              setTemplate({ ...template, sections })
                            }}
                          />
                          req
                        </label>
                        {f.maps_to && <span style={{ color: 'var(--text-muted)', fontSize: '10px', whiteSpace: 'nowrap' }}>→ {f.maps_to}</span>}
                        {!isDbRequired && (
                          <button
                            style={{ background: 'none', border: 'none', color: 'var(--danger)', cursor: 'pointer', fontSize: '11px', whiteSpace: 'nowrap' }}
                            onClick={() => {
                              const sections = [...template.sections]
                              const fields = sections[si].fields.filter((_, i) => i !== fi)
                              sections[si] = { ...sections[si], fields }
                              setTemplate({ ...template, sections })
                            }}
                          >x</button>
                        )}
                      </div>
                    )
                  })}
                  <button
                    className="hr-btn"
                    style={{ fontSize: '11px', padding: '3px 10px', alignSelf: 'flex-start', marginTop: '4px' }}
                    onClick={() => {
                      const key = `field_${Date.now()}`
                      const sections = [...template.sections]
                      const fields = [...sections[si].fields, { key, label: 'New field', type: 'text', required: false, maps_to: null }]
                      sections[si] = { ...sections[si], fields }
                      setTemplate({ ...template, sections })
                    }}
                  >+ Add field</button>
                </div>
              )}
            </div>
          ))}
        </>
      )}
    </div>
  )
}
