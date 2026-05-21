import { useState, useEffect, useCallback } from 'react'
import { fetchProjectMapping, saveProjectMapping } from './hrApi'
import type { ProjectMappingItem } from './hrApi'

export default function ProjectMappingPage() {
  const [mappings, setMappings] = useState<ProjectMappingItem[]>([])
  const [revenueLabels, setRevenueLabels] = useState<string[]>([])
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [saveMsg, setSaveMsg] = useState('')
  const [dirty, setDirty] = useState(false)

  const loadData = useCallback(() => {
    setLoading(true)
    setError('')
    fetchProjectMapping()
      .then(data => {
        setMappings(data.mappings)
        setRevenueLabels(data.revenue_labels)
        setDirty(false)
      })
      .catch(e => setError(e.message))
      .finally(() => setLoading(false))
  }, [])

  useEffect(() => { loadData() }, [loadData])

  const handleChange = (togglProject: string, value: string) => {
    setMappings(prev => prev.map(m =>
      m.toggl_project === togglProject
        ? { ...m, revenue_label: value || null }
        : m
    ))
    setDirty(true)
    setSaveMsg('')
  }

  const handleSave = async () => {
    setSaving(true)
    setError('')
    setSaveMsg('')
    try {
      const resp = await saveProjectMapping(mappings)
      setSaveMsg(`Saved ${resp.saved} mappings`)
      setDirty(false)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setSaving(false)
    }
  }

  if (loading) return <div className="hr-page"><p className="hr-hint">Loading...</p></div>
  if (error && mappings.length === 0) return <div className="hr-page"><p className="hr-errors"><span>{error}</span></p></div>

  const none = mappings.filter(m => !m.revenue_label).length
  const internal = mappings.filter(m => m.revenue_label === '__internal__').length
  const product = mappings.filter(m => m.revenue_label === '__product__').length
  const matched = mappings.filter(m => m.revenue_label && !m.revenue_label.startsWith('__')).length

  return (
    <div className="hr-page">
      <div className="hr-page-header">
        <h2>Project Mapping</h2>
        <div style={{ display: 'flex', gap: '12px', alignItems: 'center' }}>
          <span style={{ fontSize: '13px', color: 'var(--text-muted)' }}>
            {matched} mapped &middot; {internal} internal &middot; {product} product &middot; {none} none
          </span>
          <button
            className="hr-btn hr-btn-primary"
            onClick={handleSave}
            disabled={saving || !dirty}
          >
            {saving ? 'Saving...' : 'Save'}
          </button>
        </div>
      </div>

      {error && <div className="hr-errors">{error}</div>}
      {saveMsg && <div className="hr-import-success">{saveMsg}</div>}

      <div className="hr-table-wrap">
        <table className="hr-table">
          <thead>
            <tr>
              <th>Toggl Project</th>
              <th>Revenue Item</th>
            </tr>
          </thead>
          <tbody>
            {mappings.map(m => (
              <tr key={m.toggl_project}>
                <td className="hr-td-name">{m.toggl_project}</td>
                <td>
                  <select
                    className="hr-select"
                    value={m.revenue_label || ''}
                    onChange={e => handleChange(m.toggl_project, e.target.value)}
                    style={{ minWidth: '200px' }}
                  >
                    <option value="">— (none)</option>
                    <option value="__internal__">— (internal)</option>
                    <option value="__product__">— (product)</option>
                    {revenueLabels.map(r => (
                      <option key={r} value={r}>{r}</option>
                    ))}
                  </select>
                </td>
              </tr>
            ))}
            {mappings.length === 0 && (
              <tr>
                <td colSpan={2} className="hr-empty">No projects found. Run Projects sync first.</td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}
